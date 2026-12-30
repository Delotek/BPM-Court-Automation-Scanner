"""Lexis Advance browser lifecycle: launch/attach the isolated Chrome on port 9222.

Uses :class:`bpm_court_autoscan.browser_session.CDPBrowserSession` (Browser
Automation Standard) rather than ``launch_persistent_context``/``launch()``.
``CDPBrowserSession`` otherwise auto-picks an ephemeral port; this subclass
overrides the launch step to pin the fixed port 9222 and to refuse to silently
switch (see ``lexis_profile.ensure_port_available``).

Safety rules enforced here:
  * No credentials are handled, saved, logged, or exposed. This module never
    fills the sign-in form and never reads cookie values.
  * No CAPTCHA bypass / auth circumvention: if a challenge appears, the caller
    is expected to stop and hand off to a human sign-in.
  * No attachment to the user's personal profile: a dedicated profile dir is used.
"""

from __future__ import annotations

import subprocess
import time
from pathlib import Path
from typing import Any, Callable

from playwright.sync_api import Page

from bpm_court_autoscan import manual_collect_dir
from bpm_court_autoscan.browser_session import (
    _CDP_SESSIONS,
    _CLEAN_LAUNCH_FLAGS,
    _terminate_process,
    CDPBrowserSession,
    clear_persisted_cdp_port,
    wait_for_cdp_endpoint,
    write_persisted_cdp_port,
)
from bpm_court_autoscan.include_exclude_process.lexis_profile import (
    DEFAULT_LEXIS_PORT,
    ensure_port_available,
    lexischrome_executable,
)
from bpm_court_autoscan.include_exclude_process.lexis_status import (
    ADVANCE_HOST,
    PASSWORD_FIELD_SELECTOR,
    READY_SEARCH_SELECTOR,
    SIGNIN_HOST,
    LexisState,
    classify_lexis_state,
)

# How long to wait for the DevTools endpoint after launch.
LAUNCH_TIMEOUT_S = 20.0

# URL opened in the isolated Lexis window on launch / tab reuse.
LEXIS_START_URL = "https://advance.lexis.com"

# A page counts as "on Lexis" when the host is advance or the sign-in host.
_LEXIS_HOSTS = (ADVANCE_HOST, SIGNIN_HOST)

# URL patterns treated as an empty / new-tab page we can navigate instead of
# opening a duplicate tab.
_BLANK_URL_PATTERNS = ("about:blank", "chrome://newtab/", "chrome://new-tab-page/", "")


def _is_lexis_url(url: str) -> bool:
    lowered = (url or "").lower()
    return any(host in lowered for host in _LEXIS_HOSTS)


def _is_blank_url(url: str) -> bool:
    lowered = (url or "").lower()
    return lowered in _BLANK_URL_PATTERNS


class FixedPortCDPBrowserSession(CDPBrowserSession):
    """``CDPBrowserSession`` that launches on a fixed port instead of an ephemeral one."""

    def __init__(
        self,
        *,
        port: int = DEFAULT_LEXIS_PORT,
        profile_dir: Path | str | None = None,
        channel: str = "chrome",
        executable_path: str | None = None,
        on_log: Callable[[str], None] | None = None,
    ) -> None:
        # Validate the port BEFORE doing anything else.
        ensure_port_available(port)
        super().__init__(
            channel=channel,
            profile_dir=profile_dir,
            executable_path=executable_path,
            on_log=on_log,
        )
        self._fixed_port = port

    def _launch_and_attach(self) -> None:
        """Attach priority: fixed-port Lexis Chrome -> launch if needed.

        Mirrors ``CDPBrowserSession._launch_and_attach`` but pins the port and
        skips ``free_tcp_port()`` so the GUI's 9222 is honored. Before launching
        a new window we check whether Chrome already answers on port 9222 and,
        if so, attach to and reuse that exact window instead of opening a
        duplicate.
        """
        assert self.pw is not None
        assert self.profile_dir is not None
        port = self._fixed_port
        executable: str | None = lexischrome_executable()

        # Reuse an already-running Lexis Chrome on this port instead of
        # launching a duplicate window.
        from bpm_court_autoscan.include_exclude_process.lexis_profile import (
            _is_chrome_on_port,
        )

        if _is_chrome_on_port(port):
            self.process = None  # not our process; do not terminate on cleanup
            self.port = port
            executable = None  # nothing we launched; avoid referencing a process exe
        else:
            # Not already running: launch fresh, pinned to Google Chrome.
            profile_dir = self.profile_dir
            profile_key = str(profile_dir)
            executable = lexischrome_executable()
            # Re-check in case the port was taken since __init__.
            ensure_port_available(port)
            self.process = subprocess.Popen(  # noqa: S603 - fixed argv, no shell
                [
                    executable,
                    f"--remote-debugging-port={port}",
                    f"--user-data-dir={profile_dir}",
                    *_CLEAN_LAUNCH_FLAGS,
                ]
            )
            self.port = port
            _CDP_SESSIONS[profile_key] = {"process": self.process, "port": port}
            write_persisted_cdp_port(profile_dir, port)

        try:
            wait_for_cdp_endpoint(port, timeout_s=LAUNCH_TIMEOUT_S)
            self.browser = self.pw.chromium.connect_over_cdp(f"http://127.0.0.1:{port}")
        except Exception as exc:
            if self.process is not None:
                _terminate_process(self.process)
            self.process = None
            self.port = None
            _CDP_SESSIONS.pop(str(self.profile_dir), None) if self.profile_dir else None
            clear_persisted_cdp_port(self.profile_dir) if self.profile_dir else None
            self.shutdown_client()
            raise RuntimeError(
                f"Could not attach to the Lexis browser on port {port} ({executable}). "
                f"Details: {exc}"
            ) from exc

        self.context = self.browser.contexts[0] if self.browser.contexts else None
        if self.context is None:
            if self.process is not None:
                _terminate_process(self.process)
            clear_persisted_cdp_port(self.profile_dir) if self.profile_dir else None
            self.port = None
            self.shutdown_client()
            raise RuntimeError("The Lexis browser exposes no default context.")

        self._browser_cdp = self.browser.new_browser_cdp_session()
        self._browser_cdp.send(
            "Browser.setDownloadBehavior",
            {
                "behavior": "allow",
                # Manual Collect Download root, not New York — keep the NY
                # folder lazy until a brief PDF is actually saved there.
                "downloadPath": str(manual_collect_dir()),
                "eventsEnabled": True,
            },
        )
        self._log_browser_info(str(self.profile_dir))

    def select_or_open_lexis_page(self) -> Page:
        """Return the page that should show Lexis, without opening a duplicate tab.

        Reuse rules (decision: no duplicate empty tab):
          1. Reuse an existing tab already on a Lexis domain (focus/navigate it).
          2. Else reuse an existing blank / new-tab page and navigate it to Lexis.
          3. Only as a last resort call ``context.new_page()``.

        This avoids the second empty ``about:blank`` tab that ``context.new_page()``
        would otherwise add alongside the Lexis tab.
        """
        assert self.context is not None
        pages = [p for p in self.context.pages if not p.is_closed()]

        # 1. Reuse an existing Lexis tab.
        for page in pages:
            try:
                if _is_lexis_url(page.url):
                    try:
                        page.bring_to_front()
                    except Exception:  # noqa: BLE001 - best effort
                        pass
                    return page
            except Exception:  # noqa: BLE001 - page may be mid-navigation
                continue

        # 2. Reuse an existing blank / new-tab page.
        for page in pages:
            try:
                if _is_blank_url(page.url):
                    page.goto(LEXIS_START_URL, wait_until="domcontentloaded", timeout=30_000)
                    return page
            except Exception:  # noqa: BLE001 - page may be mid-navigation
                continue

        # 3. Last resort: open a new page.
        page = self.context.new_page()
        page.goto(LEXIS_START_URL, wait_until="domcontentloaded", timeout=30_000)
        return page


def collect_lexis_snapshot(page: Page) -> dict[str, Any]:
    """Read a non-secret snapshot of the current page for state classification.

    Returns only URL, presence of the password field, presence of the verified
    signed-in sentinel (#searchTerms), and challenge/expiry text. It never reads
    cookie values, input values, or tokens.
    """
    try:
        url = page.url
    except Exception:  # noqa: BLE001 - closed page
        url = ""
    try:
        has_password = bool(page.locator(PASSWORD_FIELD_SELECTOR).count())
    except Exception:  # noqa: BLE001
        has_password = False

    # Verified live 2026-12-25 (user-completed manual sign-in): the Lexis+ home
    # page exposes exactly one #searchTerms search box. Its presence is the
    # signed-in sentinel for READY (see lexis_status.READY_SEARCH_SELECTOR).
    has_ready_indicator = False
    try:
        box = page.locator(READY_SEARCH_SELECTOR)
        if box.count() == 1:
            has_ready_indicator = box.first.is_visible()
    except Exception:  # noqa: BLE001 - page may be mid-navigation
        has_ready_indicator = False

    challenge_text = ""
    try:
        challenge_text = (page.locator("body").inner_text(timeout=2000) or "")[:4000]
    except Exception:  # noqa: BLE001 - body may not be ready
        challenge_text = ""

    return {
        "url": url,
        "has_password_field": has_password,
        "has_ready_indicator": has_ready_indicator,
        "challenge_text": challenge_text,
    }


def classify_snapshot(snapshot: dict[str, Any]) -> LexisState:
    """Classify a :func:`collect_lexis_snapshot` into a :class:`LexisState`."""
    return classify_lexis_state(
        url=snapshot.get("url", ""),
        has_password_field=bool(snapshot.get("has_password_field")),
        has_ready_indicator=bool(snapshot.get("has_ready_indicator")),
        challenge_text=snapshot.get("challenge_text", ""),
    )


def wait_for_lexis_ready(
    page: Page,
    *,
    timeout_s: float | None = None,
    poll_s: float = 1.0,
    is_stopped: Callable[[], bool] | None = None,
    on_state: Callable[[LexisState], None] | None = None,
) -> LexisState:
    """Poll a page until READY, browser closed, stopped, or optional timeout.

    When ``timeout_s`` is ``None`` (default), waits indefinitely so manual
    sign-in, SSO, or 2FA can take as long as needed. Returns
    ``LexisState.NOT_CONNECTED`` immediately if the user closes the browser or
    cancels via ``is_stopped``.
    """
    deadline = None if timeout_s is None else time.monotonic() + max(0.0, timeout_s)
    last = LexisState.NOT_CONNECTED
    last_reported: LexisState | None = None

    while True:
        if is_stopped is not None and is_stopped():
            return last
        try:
            if page is None or page.is_closed():
                return LexisState.NOT_CONNECTED
            last = classify_snapshot(collect_lexis_snapshot(page))
            if last != last_reported:
                last_reported = last
                if on_state is not None:
                    on_state(last)
            if last is LexisState.READY:
                return last
        except Exception as exc:  # noqa: BLE001 - transient nav/DOM; retry unless closed
            if type(exc).__name__ == "TargetClosedError" or page is None or page.is_closed():
                return LexisState.NOT_CONNECTED
            last = LexisState.BLOCKED
        if deadline is not None and time.monotonic() >= deadline:
            return last
        time.sleep(poll_s)


# Verified live locators from Stage 1/2 recon (2026-12-25). Do not invent others.
LEXIS_FILTER_STARTIN_LABEL = 'label.prefilter-label[for="contenttype-select-hlct:1:5"]'
LEXIS_FILTER_STARTIN_TEXT = "Briefs, Pleadings and Motions"
LEXIS_FILTER_JURISDICTION_CB = "input#jurisdiction-select-jur\\:1\\:40"
LEXIS_FILTER_NARROW_CHIP_TEXT = "Narrow by: Kentucky"
LEXIS_FILTER_REMEMBER_CB = "#remember-my-filters-checkbox"
LEXIS_SEARCH_INPUT = "#searchTerms"
LEXIS_SEARCH_BUTTON = "button.searchbutton"
LEXIS_RESULT_COUNT_HEADER_RE = r"Briefs, Pleadings and Motions\s*\((\d+)\)"
LEXIS_RESULT_TITLE_LINK = "a#title_sr{idx}"  # idx = 0-based row
LEXIS_OSI_ANCHOR = 'a[data-name="OriginalSourceImage"]'


def block_heavy_resources(page) -> None:
    """Abort images/fonts/media/analytics only.

    Stylesheets and scripts are left unblocked so Angular rendering and
    click handlers on ``a#title_sr{N}`` and the Document/OSI view work.
    """
    try:
        def _handler(route):
            rtype = route.request.resource_type
            url = route.request.url
            if rtype in ("image", "font", "media"):
                route.abort()
                return
            if "analytics" in url or "tracker" in url or "telemetry" in url:
                route.abort()
                return
            route.continue_()
        page.route("**/*", _handler)
    except Exception:  # noqa: BLE001
        pass


def scrape_result_rows(page, count: int) -> list[dict]:
    """Single-call DOM scrape of all result rows (title, href per sr{N})."""
    try:
        rows = page.evaluate(
            """(n) => {
                const out = [];
                for (let i = 0; i < n; i++) {
                    const a = document.querySelector(`a#title_sr${i}`);
                    if (!a) { out.push({idx:i, title:'', href:null}); continue; }
                    out.push({idx:i, title:(a.innerText||'').trim(), href:a.getAttribute('href')});
                }
                return out;
            }""",
            count,
        )
        return rows or []
    except Exception:  # noqa: BLE001
        return []


class FilterGateError(Exception):
    """Raised when the 3-step filter gate fails — search must not proceed."""


def apply_lexis_filters(page, jurisdiction: str = "Kentucky") -> None:
    """Apply & verify the 3-step filter setup with dynamic jurisdiction.

    Fast & Reliable Browser Automation Priority:
      1. Check state first (zero clicks): if starting-in, the jurisdiction chip,
         and remember-filters are all already active, skip all dropdown clicks
         and print [FILTERS VERIFIED].
      2. JS-first fallback: if the target state checkbox is already mounted but
         not checked, trigger it via el.click() + change event before opening
         dropdowns; only open the within dropdown when the checkbox isn't mounted
         or the chip never appears.
      3. Instant paste over slow typing: (handled in lexis_search)

    Args:
        page: Playwright Page object.
        jurisdiction: Target state name (e.g., "Kentucky"). Case-insensitive;
                    will be matched by chip text and checkbox ID.
    Raises:
        FilterGateError: If any of the 3 filter assertions fails.
    """
    import re as _re
    import time as _t

    _norm = lambda s: (s or "").strip().lower()
    _jur_norm = _norm(jurisdiction)
    chip_re = _re.compile(rf"Narrow\s+by:\s*{_re.escape(_jur_norm)}", _re.I)

    def _chip_visible() -> bool:
        try:
            if page.get_by_text(chip_re).first.is_visible():
                return True
        except Exception:  # noqa: BLE001
            pass
        try:
            body = page.locator("body").inner_text(timeout=2000) or ""
            return bool(chip_re.search(body))
        except Exception:  # noqa: BLE001
            pass
        return False

    # ---- Zero-click fast path: verify all 3 filters already active ----
    startin_ok = False
    try:
        lbl = page.locator(LEXIS_FILTER_STARTIN_LABEL)
        if lbl.count() > 0 and LEXIS_FILTER_STARTIN_TEXT in (lbl.first.inner_text() or ""):
            startin_ok = True
    except Exception:  # noqa: BLE001
        startin_ok = False

    remember_ok = False
    try:
        rm = page.locator(LEXIS_FILTER_REMEMBER_CB)
        if rm.count() > 0 and rm.first.is_checked():
            remember_ok = True
    except Exception:  # noqa: BLE001
        remember_ok = False

    if startin_ok and _chip_visible() and remember_ok:
        print(
            f"[FILTERS VERIFIED] starting_in='{LEXIS_FILTER_STARTIN_TEXT}' | "
            f"within='Narrow by: {jurisdiction}' | remember=True"
        )
        return

    # ---- Step 1: Starting In ----
    lbl = page.locator(LEXIS_FILTER_STARTIN_LABEL)
    if lbl.count() == 0:
        # Not on the home page (e.g. already on search results). Navigate home first.
        try:
            page.goto(LEXIS_START_URL + "/usresearchhome/", wait_until="domcontentloaded", timeout=30000)
            page.wait_for_selector(LEXIS_FILTER_STARTIN_LABEL, state="attached", timeout=10000)
        except Exception as exc:  # noqa: BLE001 — transient nav
            print(f"  Step 1 home navigation error: {exc}")
        lbl = page.locator(LEXIS_FILTER_STARTIN_LABEL)
        if lbl.count() == 0:
            raise FilterGateError("Step 1 FAILED: starting-in label not found on page")
    current_text = lbl.first.inner_text() or ""
    if LEXIS_FILTER_STARTIN_TEXT not in current_text:
        if lbl.count() > 0:
            lbl.first.click()
            _t.sleep(0.5)
        current_text = lbl.first.inner_text() or ""
    if LEXIS_FILTER_STARTIN_TEXT not in current_text:
        raise FilterGateError(
            f"Step 1 FAILED: starting in = '{current_text}', expected '{LEXIS_FILTER_STARTIN_TEXT}'"
        )
    print(f"  Step 1 OK: starting in = '{LEXIS_FILTER_STARTIN_TEXT}'")

    # Let Angular finish re-rendering after Step 1 before querying the
    # `within` dropdown (avoids detached-DOM race on the container).
    _t.sleep(0.4)

    # Re-check the chip right after Step 1 settles — Remember My Filters may
    # have restored it slightly late, letting us skip the dropdown click entirely.
    if _chip_visible():
        chip_visible = True
        print(f"  Step 2 OK: within = 'Narrow by: {jurisdiction}' (chip already active after Step 1)")
        # Skip the rest of Step 2's dropdown work; fall through to remember + gate.
        checkbox_el = None
        _skip_dropdown = True
    else:
        _skip_dropdown = False
        checkbox_el = None

    if not _skip_dropdown:
        # ---- Step 2: Within (Jurisdiction) ----
        # JS-first: if the target state checkbox is already mounted, check it via
        # el.click() + change event before opening dropdowns.
        # Exact verified selector for Kentucky.
        if _jur_norm == "kentucky":
            cb = page.locator(LEXIS_FILTER_JURISDICTION_CB)
            if cb.count() > 0:
                checkbox_el = cb.first

        # Fallback generalization: scan all jurisdiction checkboxes for a matching label.
        if checkbox_el is None:
            all_cb = page.locator('input[id^="jurisdiction-select-jur"]')
            for idx in range(all_cb.count()):
                cand = all_cb.nth(idx)
                cb_id = cand.get_attribute("id") or ""
                try:
                    l = page.locator(f'label[for="{cb_id}"]')
                    label_text = (l.first.inner_text() or "") if l.count() > 0 else ""
                except Exception:
                    label_text = ""
                if _norm(label_text) and _jur_norm in _norm(label_text):
                    checkbox_el = cand
                    break

    if (not _skip_dropdown) and checkbox_el is None:
        # Not mounted yet: open the within dropdown so States & Territories list is visible.
        # 3-attempt retry loop: re-resolve a fresh locator each attempt, short timeout.
        clicked = False
        for attempt in range(1, 4):
            try:
                dropdown = page.locator("text=All Jurisdictions")
                if dropdown.count() > 0:
                    dropdown.first.click(timeout=5000)
                    _t.sleep(1.5)
                    clicked = True
                    break
            except Exception as exc:  # noqa: BLE001 — detached/stale DOM, retry
                print(f"  Step 2 dropdown click attempt {attempt} error: {exc}")
                _t.sleep(0.3)
        if not clicked:
            print("  Step 2: within dropdown click failed after 3 attempts")
        # Re-scan after opening the dropdown (with fallback polling).
        deadline = _t.monotonic() + 15.0
        while _t.monotonic() < deadline and checkbox_el is None:
            if _jur_norm == "kentucky":
                cb = page.locator(LEXIS_FILTER_JURISDICTION_CB)
                if cb.count() > 0:
                    checkbox_el = cb.first
                    break
            all_cb = page.locator('input[id^="jurisdiction-select-jur"]')
            for idx in range(all_cb.count()):
                cand = all_cb.nth(idx)
                cb_id = cand.get_attribute("id") or ""
                try:
                    l = page.locator(f'label[for="{cb_id}"]')
                    label_text = (l.first.inner_text() or "") if l.count() > 0 else ""
                except Exception:
                    label_text = ""
                if _norm(label_text) and _jur_norm in _norm(label_text):
                    checkbox_el = cand
                    break
            if checkbox_el is None:
                _t.sleep(0.5)

    if (not _skip_dropdown) and checkbox_el is None:
        all_cb_count = page.locator('input[id^="jurisdiction-select-jur"]').count()
        print(f"  Step 2 debug: jurisdiction checkboxes count after poll: {all_cb_count}")
        raise FilterGateError(
            f"Step 2 FAILED: jurisdiction '{jurisdiction}' — "
            f"no matching jurisdiction checkbox found in the States & Territories list."
        )

    # JS-first check: trigger via el.click() + change event if not already checked.
    if (not _skip_dropdown) and checkbox_el is not None and not checkbox_el.is_checked():
        try:
            checkbox_el.evaluate(
                "(el) => { el.click(); el.dispatchEvent(new Event('change', { bubbles: true })); }"
            )
        except Exception:  # noqa: BLE001 — fall back to label click / direct check
            try:
                cb_id = checkbox_el.get_attribute("id") or ""
                if cb_id:
                    page.locator(f'label[for="{cb_id}"]').first.click()
                else:
                    checkbox_el.check()
            except Exception:
                checkbox_el.check()
        _t.sleep(0.5)

    if _skip_dropdown:
        chip_visible = True
    else:
        # Verify the Narrow by: <State> chip is visible (case-insensitive substring).
        chip_visible = _chip_visible()
        if not chip_visible:
            # Fallback: check body text for the chip (case-insensitive substring).
            try:
                body = page.locator("body").inner_text(timeout=2000) or ""
                if chip_re.search(body):
                    chip_visible = True
            except Exception as exc:  # noqa: BLE001
                print(f"  Step 2 chip body check error: {exc}")

        if not chip_visible:
            raise FilterGateError(
                f"Step 2 FAILED: jurisdiction '{jurisdiction}' — "
                f"checkbox checked but 'Narrow by: {jurisdiction}' chip not visible"
            )
        print(f"  Step 2 OK: within = 'Narrow by: {jurisdiction}' (checkbox checked, chip visible)")

    # ---- Step 3: Remember Filters ----
    rm = page.locator(LEXIS_FILTER_REMEMBER_CB)
    if rm.count() > 0 and not rm.first.is_checked():
        rm.first.check()
        _t.sleep(0.5)
    final_rm_check = rm.first.is_checked()
    if not final_rm_check:
        raise FilterGateError("Step 3 FAILED: remember filters checkbox not checked after attempt")
    print(f"  Step 3 OK: remember = True (checkbox checked)")

    # Hard gate assertion line.
    print(
        f"[FILTERS VERIFIED] starting_in='{LEXIS_FILTER_STARTIN_TEXT}' | "
        f"within='Narrow by: {jurisdiction}' | remember=True"
    )


def lexis_search(page, query: str) -> int:
    """Type query into #searchTerms using insert_text priority. Returns result count.

    Sequence (Fast & Reliable Browser Automation Priority):
      click -> Control+a -> Backspace -> page.keyboard.insert_text(query) ->
      Escape (dismiss "Legal Phrases") -> wait 300ms -> Enter
      Falls back to press_sequentially(query, delay=0) if insert_text is rejected.
    """
    import re as _re
    import time as _t
    inp = page.locator(LEXIS_SEARCH_INPUT).first
    inp.click()
    page.keyboard.press("Control+a")
    page.keyboard.press("Backspace")
    try:
        page.keyboard.insert_text(query)
    except Exception:  # noqa: BLE001 — app rejects insert_text; fall back to slow typing
        inp.press_sequentially(query, delay=0)
    page.keyboard.press("Escape")
    # Short settle for Angular to render the search box value, then Enter.
    page.wait_for_timeout(150)
    page.keyboard.press("Enter")
    # Condition-based wait for the results count header (no fixed poll sleep).
    deadline = _t.monotonic() + 20.0
    count = 0
    while _t.monotonic() < deadline:
        try:
            body = page.locator("body").inner_text(timeout=1000)
            m = _re.search(LEXIS_RESULT_COUNT_HEADER_RE, body)
            if m:
                count = int(m.group(1))
                break
            if "no results" in body.lower() or "0 results" in body.lower():
                count = 0
                break
        except Exception:
            pass
        page.wait_for_timeout(100)
    return count


__all__ = [
    "FixedPortCDPBrowserSession",
    "LAUNCH_TIMEOUT_S",
    "LEXIS_START_URL",
    "collect_lexis_snapshot",
    "classify_snapshot",
    "wait_for_lexis_ready",
    "_is_lexis_url",
    "_is_blank_url",
    "apply_lexis_filters",
    "lexis_search",
    "LEXIS_FILTER_STARTIN_LABEL",
    "LEXIS_FILTER_JURISDICTION_CB",
    "LEXIS_FILTER_REMEMBER_CB",
    "LEXIS_SEARCH_INPUT",
    "LEXIS_RESULT_TITLE_LINK",
    "LEXIS_OSI_ANCHOR",
]