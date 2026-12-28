"""Montgomery County (pro.mcohio.org) brief download logic.

Human-in-the-loop CAPTCHA flow: pro.mcohio.org serves a reCAPTCHA challenge.
This module NEVER bypasses or solves CAPTCHAs. When a challenge appears, it
pauses, asks the user to solve it in the real (headed) Google Chrome window,
and polls every 1.0s for up to 180 seconds for it to clear.

The browser is launched through ``CDPBrowserSession`` with ``channel="chrome"``
(the user's actual installed Google Chrome, never Playwright's bundled
Chromium) and ``headless=False`` so the user can see and solve the CAPTCHA.
A persistent profile keeps the solved session alive across cases.

Existing PDFs are never overwritten — a file that already exists is skipped
and reported in ``skipped``.
"""

from __future__ import annotations

import time
from pathlib import Path
from typing import Any, Callable, Dict, List

from bpm_court_autoscan import default_output_dir
from bpm_court_autoscan.browser_session import CDPBrowserSession

MONTGOMERY_URL = "https://pro.mcohio.org/"

# TODO(verify): selectors below come from live MCP exploration of
# pro.mcohio.org (General Search tab, Case Number textbox, Search button,
# Main Index CA rows, Docket tab, BRIEF entries with DOWNLOAD buttons).
# Re-verify against the live site before trusting a full production run.
SEARCH_INPUT = "input[placeholder*='Case Number' i], input[name*='casenumber' i]"
SEARCH_BUTTON = "button:has-text('Search'), input[type='submit'][value*='Search' i]"


def _is_captcha_present(page: Any) -> bool:
    """Return True if a CAPTCHA challenge is visible on the page.

    Checks every frame for a reCAPTCHA/hCaptcha source (including
    ``iframe[title*='challenge']``) and the main document text for
    "verify you are human" / "unusual traffic".
    """
    try:
        for frame in page.frames:
            url = (frame.url or "").lower()
            if "recaptcha" in url or "hcaptcha" in url or "captcha" in url:
                return True
    except Exception:  # noqa: BLE001 - frame list can raise mid-navigation
        pass
    try:
        # iframe[title*='challenge'] check via DOM query.
        has_challenge_frame = page.evaluate(
            """() => !!document.querySelector(
                "iframe[src*='recaptcha'], iframe[title*='challenge' i]"
            )"""
        )
        if has_challenge_frame:
            return True
        body_text = page.evaluate(
            "() => document.body ? document.body.innerText : ''"
        ).lower()
    except Exception:  # noqa: BLE001
        return False
    return "verify you are human" in body_text or "unusual traffic" in body_text


def _wait_for_captcha_clear(
    page: Any,
    on_log: Callable[[str], None],
    should_stop: Callable[[], bool] | None,
    timeout_s: int = 180,
) -> bool:
    """Poll every 1.0s until the CAPTCHA clears. Returns True if cleared.

    Never attempts to solve the CAPTCHA — it logs the exact action needed in
    Google Chrome and waits for the user. Returns False on timeout or stop.
    """
    start = time.time()
    announced = False
    while time.time() - start < timeout_s:
        if should_stop is not None and should_stop():
            on_log("CAPTCHA wait stopped by user request")
            return False
        if _is_captcha_present(page):
            if not announced:
                on_log(
                    "CAPTCHA detected on pro.mcohio.org — please solve it "
                    "in Google Chrome..."
                )
                announced = True
            time.sleep(1.0)
        else:
            if announced:
                on_log("CAPTCHA cleared — continuing.")
            return True
    on_log("CAPTCHA wait timed out")
    return False


def _ensure_disclaimer_accepted(page: Any, on_log: Callable[[str], None]) -> None:
    """Click the site disclaimer 'I Agree' button if the modal is showing."""
    try:
        agree = page.locator("button:has-text('I Agree'), a:has-text('I Agree')").first
        if agree.count() > 0 and agree.is_visible():
            agree.click()
            on_log("Accepted pro.mcohio.org disclaimer.")
            page.wait_for_load_state("domcontentloaded")
    except Exception:  # noqa: BLE001 - no disclaimer present is the norm
        pass


def _search_case(
    page: Any,
    search_query: str,
    on_log: Callable[[str], None],
    should_stop: Callable[[], bool] | None,
) -> bool:
    """Run a General Search for ``search_query``. True if results loaded."""
    page.goto(MONTGOMERY_URL, timeout=60000, wait_until="domcontentloaded")
    _ensure_disclaimer_accepted(page, on_log)

    # General Search tab, if present.
    try:
        tab = page.locator("text=General Search").first
        if tab.count() > 0 and tab.is_visible():
            tab.click()
    except Exception:  # noqa: BLE001
        pass

    search_input = page.locator(SEARCH_INPUT).first
    search_input.wait_for(state="visible", timeout=30000)
    search_input.fill(search_query)

    search_button = page.locator(SEARCH_BUTTON).first
    search_button.click()

    # Give results (or the CAPTCHA) time to appear, then handle CAPTCHA.
    page.wait_for_timeout(2000)
    if _is_captcha_present(page):
        if not _wait_for_captcha_clear(page, on_log, should_stop):
            return False
    page.wait_for_load_state("domcontentloaded")
    return True


def _open_first_ca_row(page: Any, case_num: str) -> bool:
    """Click the first matching CA row in the Main Index. True on success."""
    try:
        row = page.locator(f"tr:has-text('{case_num}')").first
        if row.count() == 0:
            return False
        row.click()
        page.wait_for_timeout(1500)
        return True
    except Exception:  # noqa: BLE001
        return False


def _open_docket_tab(page: Any) -> bool:
    try:
        tab = page.locator("text=Docket").first
        if tab.count() == 0 or not tab.is_visible():
            return False
        tab.click()
        page.wait_for_timeout(1500)
        return True
    except Exception:  # noqa: BLE001
        return False


def _collect_brief_downloads(page: Any) -> List[Dict[str, Any]]:
    """Find BRIEF entries with a DOWNLOAD button on the Docket tab.

    Returns [{"kind": "Appellant"|"Appellee"|"Brief", "button": Locator}]
    with locators resolved fresh from the page.
    """
    entries: List[Dict[str, Any]] = []
    try:
        rows = page.locator("tr, li, div.docket-entry").all()
    except Exception:  # noqa: BLE001
        return entries
    for row in rows:
        try:
            text = (row.inner_text(timeout=1000) or "").lower()
        except Exception:  # noqa: BLE001
            continue
        if "brief" not in text:
            continue
        try:
            dl = row.locator(
                "a:has-text('DOWNLOAD'), button:has-text('DOWNLOAD'), "
                "input[type='button'][value*='DOWNLOAD' i]"
            ).first
            if dl.count() == 0:
                continue
        except Exception:  # noqa: BLE001
            continue
        if "appellee" in text:
            kind = "Appellee"
        elif "appellant" in text:
            kind = "Appellant"
        else:
            kind = "Brief"
        entries.append({"kind": kind, "locator": dl})
    return entries


def download_montgomery_briefs(
    cases: List[Dict[str, Any]],
    output_dir: str,
    headless: bool = False,
    on_progress: Callable[[int, int, str], None] | None = None,
    on_log: Callable[[str], None] | None = None,
    should_stop: Callable[[], bool] | None = None,
) -> Dict[str, List]:
    """Download Montgomery County briefs via real headed Google Chrome.

    Each ``cases`` entry carries ``county``, ``case_no``, ``case_caption``,
    ``case_format`` keys. Non-Montgomery rows are skipped. Briefs are saved
    as ``OHCoa_{case_num}_AppellantBrief.pdf`` /
    ``OHCoa_{case_num}_AppelleeBrief.pdf``; existing files are never
    overwritten (reported in ``skipped``).

    Returns ``{"downloaded": [...], "skipped": [...], "failed": [...]}``.
    """
    log = on_log or (lambda msg: None)
    progress = on_progress or (lambda idx, total, msg: None)
    stop = should_stop or (lambda: False)

    out = Path(output_dir)
    out.mkdir(parents=True, exist_ok=True)

    downloaded: List[Dict[str, str]] = []
    skipped: List[Dict[str, str]] = []
    failed: List[Dict[str, str]] = []

    montgomery = [
        c for c in cases if "montgomery" in str(c.get("county", "")).lower()
    ]
    total = len(montgomery)
    if total == 0:
        log("No Montgomery County rows to download.")
        return {"downloaded": downloaded, "skipped": skipped, "failed": failed}

    session = CDPBrowserSession(
        channel="chrome",
        profile_dir=Path(default_output_dir()) / "Ohio" / "montgomery_chrome_profile",
        headless=False,  # Real headed Chrome so the user can solve CAPTCHAs.
        on_log=log,
    )
    try:
        context = session.open()
        page = context.pages[0] if context.pages else context.new_page()

        for idx, case in enumerate(montgomery):
            if stop():
                log("Download stopped by user request")
                break

            case_no = str(case.get("case_no", "")).strip()
            case_format = str(case.get("case_format", "")).strip()
            caption = str(case.get("case_caption", "")).strip()

            # Search query: case_format, fallback CA{digits}.
            search_query = case_format
            if not search_query:
                digits = "".join(ch for ch in case_no if ch.isdigit())
                if not digits:
                    log(f"Case {case_no or '(no number)'}: invalid case number — skipped")
                    skipped.append({"case_no": case_no, "reason": "invalid case number"})
                    progress(idx + 1, total, f"Skipped {case_no} (invalid number)")
                    continue
                search_query = f"CA{int(digits)}"

            case_num = case_format or search_query
            progress(idx + 1, total, f"Searching {search_query}")

            try:
                if not _search_case(page, search_query, log, stop):
                    failed.append({"case_no": case_no, "reason": "CAPTCHA not cleared"})
                    progress(idx + 1, total, f"Failed {search_query} (CAPTCHA)")
                    continue

                if "no records found" in (
                    page.locator("body").inner_text().lower()
                ):
                    log(f"No records found for {search_query}")
                    failed.append({"case_no": case_no, "reason": "no records found"})
                    progress(idx + 1, total, f"Failed {search_query} (no records)")
                    continue

                if not _open_first_ca_row(page, case_num):
                    log(f"No Main Index row for {case_num}")
                    failed.append({"case_no": case_no, "reason": "no matching row"})
                    progress(idx + 1, total, f"Failed {search_query} (no row)")
                    continue

                if not _open_docket_tab(page):
                    failed.append({"case_no": case_no, "reason": "no Docket tab"})
                    progress(idx + 1, total, f"Failed {search_query} (no docket)")
                    continue

                briefs = _collect_brief_downloads(page)
                if not briefs:
                    log(f"No BRIEF entries with DOWNLOAD on {case_num} docket")
                    skipped.append({"case_no": case_no, "reason": "no brief entries"})
                    progress(idx + 1, total, f"Skipped {case_num} (no briefs)")
                    continue

                for entry in briefs:
                    if stop():
                        break
                    kind = entry["kind"]
                    filename = f"OHCoa_{case_num}_{kind}Brief.pdf"
                    dest = out / filename
                    if dest.exists():
                        log(f"Skipping {filename} — already exists (never overwrite)")
                        skipped.append({"case_no": case_no, "file": filename,
                                        "reason": "already exists"})
                        continue
                    try:
                        with page.expect_download(timeout=60000) as dl_info:
                            entry["locator"].click()
                        download = dl_info.value
                        # Never rename the brief — but the site's suggested
                        # name is opaque here, so the required naming
                        # convention applies; the server filename is logged.
                        suggested = download.suggested_filename
                        if suggested and suggested != filename:
                            log(f"Server suggested name: {suggested} "
                                f"(saved as {filename} per naming convention)")
                        download.save_as(str(dest))
                        downloaded.append({"case_no": case_no, "file": filename,
                                           "caption": caption})
                        log(f"Downloaded {filename}")
                    except Exception as exc:  # noqa: BLE001
                        # Fallback: some dockets open the PDF in a viewer tab.
                        saved = _save_from_viewer_page(context, page, dest, log)
                        if saved:
                            downloaded.append({"case_no": case_no, "file": filename,
                                               "caption": caption})
                            log(f"Downloaded {filename} (viewer fallback)")
                        else:
                            failed.append({"case_no": case_no, "file": filename,
                                           "reason": str(exc)[:200]})
                            log(f"Failed {filename}: {exc}")
            except Exception as exc:  # noqa: BLE001
                failed.append({"case_no": case_no, "reason": str(exc)[:200]})
                log(f"Failed {search_query}: {exc}")
                progress(idx + 1, total, f"Failed {search_query}")

        session.disconnect()
    finally:
        # The browser stays open for the user's session; never terminate here.
        pass

    progress(total, total, f"Done — {len(downloaded)} downloaded, "
                           f"{len(skipped)} skipped, {len(failed)} failed")
    return {"downloaded": downloaded, "skipped": skipped, "failed": failed}


def _save_from_viewer_page(
    context: Any, page: Any, dest: Path, log: Callable[[str], None]
) -> bool:
    """Fallback when clicking DOWNLOAD opened the PDF in a viewer tab.

    If a new tab opened with a PDF content type, save its bytes directly.
    Never overwrites an existing file.
    """
    if dest.exists():
        return False
    try:
        for candidate in list(context.pages):
            if candidate is page:
                continue
            url = candidate.url or ""
            if url.startswith(("http://", "https://")):
                resp = candidate.request.get(url)  # type: ignore[attr-defined]
                ct = resp.headers.get("content-type", "")
                if "pdf" in ct.lower():
                    dest.write_bytes(resp.body())
                    candidate.close()
                    return True
    except Exception as exc:  # noqa: BLE001
        log(f"Viewer fallback failed: {exc}")
    return False