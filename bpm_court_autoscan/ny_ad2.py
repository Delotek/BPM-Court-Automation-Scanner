"""Playwright adapter for New York — Appellate Division, 2nd Department (NYSCEF)."""

from __future__ import annotations

import base64
import binascii
import json
import logging
import os
import re
import time
import urllib.request
from dataclasses import dataclass
from datetime import date
from pathlib import Path
from typing import Any, Callable
from urllib.parse import urljoin, urlsplit

from playwright.sync_api import (  # pyright: ignore[reportMissingImports]
    Browser,
    BrowserContext,
    Error as PlaywrightError,
    Page,
    TimeoutError as PlaywrightTimeoutError,
    sync_playwright,
)

from bpm_court_autoscan.browser_session import CDPBrowserSession, is_profile_busy
from bpm_court_autoscan import default_output_dir, ny_ad2_chrome_profile_dir, ny_download_dir

from bpm_court_autoscan.motion_list import (
    KIND_DECISION,
    KIND_MOTION_LIST,
    HandDown,
    MonthOption,
    format_display_date,
    format_month_label,
    parse_date_from_text,
    parse_decision_date,
    parse_month_label,
    parse_motion_list_date,
)
from bpm_court_autoscan.rules import is_brief_title, is_deleted_title
from bpm_court_autoscan.state import atomic_write_bytes
from bpm_court_autoscan.store import (
    SelectorNotVerified,
    check_verified_selectors,
    resolve_log_dir,
)
from bpm_court_autoscan.store import sanitize_filename as store_sanitize_filename

logger = logging.getLogger(__name__)


#: How often the verification watchdog logs the browser's current
#: URL/page-title state while a manual verification wait is active.
_VERIFICATION_LOG_INTERVAL_SECONDS = 5.0

_HANDDOWN_EVENT_RE = re.compile(
    r"\{title:'(?P<title>[^']+)'[^}]*?url:'(?P<href>[^']+)'"
    r"[^}]*?start:\s*'(?P<date>\d{4}-\d{2}-\d{2})'[^}]*\}",
    re.DOTALL,
)


@dataclass
class InlinePdf:
    """PDF bytes fetched directly from the server for a document link.

    NYSCEF ViewDocument links are plain anchors that serve the PDF with
    Content-Type application/pdf and Content-Disposition inline. The bytes are
    fetched with in-page fetch() on the open case page (the Chrome renderer's
    own TLS stack, cookies, and Referer — context.request.get() is rejected
    with HTTP 403), verified to start with the %PDF magic. The filename comes
    from the server's Content-Disposition (never renamed).
    """

    data: bytes
    suggested_filename: str


def normalize_ny_docket(docket: str) -> str:
    """Normalize consolidated NY dockets before searching NYSCEF.

    NYSCEF expects the base docket number, not the consolidated suffix.
    Examples:
        "2024-03815+1" -> "2024-03815"
        "2025-12345" -> "2025-12345"
    """
    # Remove any consolidated suffix (e.g., "+1", "+2", etc.)
    # NYSCEF dockets can have suffixes like "+1" for consolidated cases
    if "+" in docket:
        docket = docket.split("+")[0].strip()
    return docket


# ============================================================================
# NY Document Classification Constants (BPM Job Aid Rules)
# ============================================================================

NY_TARGET_DOCUMENTS = [
    # Reply briefs ordered FIRST (before generic briefs)
    "REPLY BRIEF",
    "REPLY BRIEF FOR",

    # Appellant briefs (multiple NYSCEF phrasings)
    "BRIEF FOR PLAINTIFF-APPELLANT",
    "BRIEF FOR DEFENDANT-APPELLANT",
    "BRIEF FOR APPELLANT",
    "APPELLANT'S BRIEF",
    "APPELLANT BRIEF",
    "PLAINTIFF-APPELLANT'S BRIEF",
    "DEFENDANT-APPELLANT'S BRIEF",

    # Appellee/Respondent briefs (multiple NYSCEF phrasings)
    "BRIEF FOR PLAINTIFF-RESPONDENT",
    "BRIEF FOR DEFENDANT-RESPONDENT",
    "BRIEF FOR APPELLEE",
    "BRIEF FOR RESPONDENT",
    "APPELLEE'S BRIEF",
    "APPELLEE BRIEF",
    "RESPONDENT'S BRIEF",
    "PLAINTIFF-RESPONDENT'S BRIEF",
    "DEFENDANT-RESPONDENT'S BRIEF",

    # Petitioner briefs
    "BRIEF FOR PETITIONER",
    "PETITIONER'S BRIEF",
    "PETITIONER BRIEF",

    # Generic brief patterns (word boundary matching)
    "BRIEF",

    # Other target brief types
    "AMICUS BRIEF",
    "AMICUS CURIAE BRIEF",
    "CROSS-APPELLANT BRIEF",
    "CROSS-APPEAL BRIEF",
    "SUPPLEMENTAL BRIEF",
    "ANDERS BRIEF",
    "INTERVENOR BRIEF",
    "LETTER BRIEF",

    # Motions and applications
    "MOTION FOR RECONSIDERATION",
    "MOTION FOR REHEARING",
    "MOTION FOR REVIEW",
    "APPLICATION FOR RECONSIDERATION",
    "APPLICATION FOR REHEARING",
    "APPLICATION FOR REVIEW",

    # Petitions
    "PETITION FOR HABEAS CORPUS",
    "PETITION FOR CERTIORARI",
    "PETITION FOR MANDAMUS",
    "PETITION FOR REHEARING",
    "PETITION FOR REVIEW",
]

# NYSCEF generic brief starts (for matching patterns like "BRIEF FOR...")
NY_GENERIC_BRIEF_STARTS = [
    "BRIEF FOR",
    "BRIEF OF",
    "BRIEF ON",
]

# Negative exclusions (BPM Job Aid rules - documents to SKIP)
NY_NEGATIVE_EXCLUSIONS = [
    # Core exclusions
    "RECORD ON APPEAL",
    "NOTICE OF APPEAL",
    "INFORMATIONAL STATEMENT",
    "AFFIDAVIT OF SERVICE",
    "AFFIRMATION OF SERVICE",
    "PROOF OF SERVICE",
    "CONFIRMATION NOTICE",
    "STIPULATION",
    "NOTE OF ISSUE",

    # Generic document types to exclude
    "ORDER",
    "DECISION",
    "JUDGMENT",
    "OPINION",
    "ENTRY",
    "NOTICE",
    "CERTIFICATE",
    "DECLARATION",
    "APPENDIX",
    "EXHIBIT",
    "TRANSCRIPT",
    "REPORT",
    "REQUEST",
    "CORRESPONDENCE",
    "ENVELOPE",
    "DOCKET STATEMENT",
    "SUMMARY OF DOCKET",
    "BRIEFING SCHEDULE",
    "TRANSMITTAL",

    # Specific motion exclusions
    "MOTION TO DISMISS",
    "MOTION TO WITHDRAW",
    "MOTION TO STRIKE",
    "MOTION FOR EXTENSION",
    "EXTENSION OF TIME",
    "EXT TO FILE",
    "FOR EXT",
    "AMENDED MOTION",
    "LEAVE TO FILE",
    "LEAVE TO APPEAL",
    "TO AMEND",
    "TO EXCEED PAGE",
    "TO CONSOLIDATE",
    "TO STAY",

    # Other exclusions
    "COMPLAINT",
    "MEMORANDUM IN OPPOSITION",
    "RESPONSE TO",
    "OPPOSITION TO",
    "OBJECTION TO",
    "CONTRA",
    "STRICKEN",
    "SEALED",
    "WITHDRAWN",
    "REJECTED",
    "DUPLICATE",
    "ORAL ARGUMENT",
]


def ny_find_exclusion(text: str) -> str | None:
    """
    Check if document text matches any NY negative exclusion.

    Returns the matched exclusion pattern if found, None otherwise.
    Uses word boundary matching to avoid false positives.
    """
    text_upper = text.upper()

    for exclusion in NY_NEGATIVE_EXCLUSIONS:
        # Use word boundary regex to match exact words/phrases
        # Escape special regex characters in the exclusion
        escaped = re.escape(exclusion)
        # Match with word boundaries on both sides
        pattern = r'\b' + escaped + r'\b'
        if re.search(pattern, text_upper):
            return exclusion

    # Special case: exclude any "LETTER" that is not a "LETTER BRIEF"
    if "LETTER" in text_upper and "LETTER BRIEF" not in text_upper:
        return "LETTER (not LETTER BRIEF)"

    return None


def ny_classify_document(text: str) -> str | None:
    """
    Classify a NYSCEF document row text and determine if it should be downloaded.

    Returns:
        - The matched target document type if it should be downloaded
        - None if the document should be skipped (excluded or not a target)

    Classification logic:
    1. First check for negative exclusions (skip these)
    2. Then check for target documents (download these)
    3. Reply briefs are checked before generic briefs
    """
    text_upper = text.upper().strip()

    # Step 1: Check for negative exclusions first
    exclusion = ny_find_exclusion(text_upper)
    if exclusion is not None:
        logger.debug(f"NY document excluded by pattern '{exclusion}': {text}")
        return None

    # Step 2: Check for target documents (reply briefs first, then others)
    for target in NY_TARGET_DOCUMENTS:
        # Use word boundary regex for matching
        escaped = re.escape(target)
        pattern = r'\b' + escaped + r'\b'
        if re.search(pattern, text_upper):
            logger.debug(f"NY document matched target '{target}': {text}")
            return target

    # Step 3: Check for generic brief patterns (BRIEF FOR, BRIEF OF, BRIEF ON)
    for brief_start in NY_GENERIC_BRIEF_STARTS:
        if brief_start in text_upper:
            # Check if it's followed by a party name (not an excluded term)
            # This catches patterns like "BRIEF FOR PLAINTIFF" that aren't in our explicit list
            logger.debug(f"NY document matched generic brief pattern '{brief_start}': {text}")
            return f"{brief_start}..."

    # Not a target document
    logger.debug(f"NY document not classified as target: {text}")
    return None


class HumanVerificationRequired(RuntimeError):
    """Raised when a user must complete a site's verification before continuing."""

    def __init__(self, message: str | None = None) -> None:
        super().__init__(
            message
            or "NYSCEF requires hCaptcha verification. Complete it in the visible browser."
        )


class SelectorErrorStop(RuntimeError):
    """Raised when a deterministic locator/selectors error (a Playwright
    strict-mode violation or two consecutive identical selector errors)
    requires stopping the scan cleanly. The caller saves state and logs a
    clear message before breaking out of the docket loop."""


def get_court_credentials(service_name: str, username: str) -> str | None:
    """Secure credential hook for future courts via Windows Credential Manager (keyring).

    NY AD2 requires no login. Future adapters (e.g., Kentucky/Ohio) can store and read
    credentials here rather than in code or YAML config.
    """
    import keyring

    return keyring.get_password(service_name, username)


class CourtAdapter:
    """Base interface for court collection adapters."""

    def open(self) -> None:  # pragma: no cover - interface
        raise NotImplementedError

    def close(self) -> None:  # pragma: no cover - interface
        raise NotImplementedError

    def __enter__(self) -> CourtAdapter:
        self.open()
        return self

    def __exit__(self, exc_type: Any, exc: Any, tb: Any) -> None:
        self.close()

    def fetch_available_months(self) -> list[MonthOption]:  # pragma: no cover
        raise NotImplementedError

    def list_handdown_documents(self, month: MonthOption) -> list[HandDown]:  # pragma: no cover
        raise NotImplementedError

    def download_source_pdf(
        self, handdown: HandDown, dest_path: Path, rescan: bool = False
    ) -> Path:  # pragma: no cover
        raise NotImplementedError

    def search(self, docket: str) -> bool:  # pragma: no cover
        raise NotImplementedError

    def case_caption(self) -> str:  # pragma: no cover
        raise NotImplementedError

    def brief_documents(self) -> list[tuple[str, Any]]:  # pragma: no cover
        raise NotImplementedError

    def download(self, locator: Any, title: str = "") -> Any:  # pragma: no cover
        raise NotImplementedError

    def take_screenshot(self, dest_path: Path) -> Path | None:  # pragma: no cover
        return None


class NYAD2Adapter(CourtAdapter):
    """Playwright adapter for NY Appellate Division, 2nd Department and NYSCEF."""

    def __init__(
        self,
        config: dict[str, Any],
        headless: bool = False,
        on_human_verification: Callable[[str, Callable[[], bool]], bool] | None = None,
        on_log: Callable[[str], None] | None = None,
        on_verification_started: Callable[[str], None] | None = None,
        on_verification_cleared: Callable[[str], None] | None = None,
    ) -> None:
        self.config = config
        self.headless = headless
        self.on_human_verification = on_human_verification
        self.on_log = on_log
        self.on_verification_started = on_verification_started
        self.on_verification_cleared = on_verification_cleared
        self._pw: Any = None
        self._cdp_session: CDPBrowserSession | None = None
        self._browser: Browser | None = None
        self._context: BrowserContext | None = None
        self._page: Page | None = None
        self._cdp_mode = False
        self._process: Any = None
        self._cdp_port: int | None = None
        self._effective_channel = "chrome"
        self._current_docket: str = ""
        self._owns_page = False

    def open(self) -> None:
        """Open (or reuse) the visible NYSCEF browser session.

        The window intentionally stays open after a scan finishes or stops;
        the next ``open()`` reuses the same live page. Google Chrome is
        launched as a plain Windows process (``subprocess.Popen``) with only
        ``--remote-debugging-port``, ``--user-data-dir`` (the persistent
        ``chrome_profile`` under the data root), ``--no-first-run``, and
        ``--no-default-browser-check`` — no automation flags, no custom user
        agent — so its fingerprint matches a normally opened Chrome and
        Cloudflare does not challenge it. Because the profile persists across
        runs, Cloudflare clearance cookies (``cf_clearance``) and the NYSCEF
        session survive app restarts. Playwright then attaches over CDP
        (``connect_over_cdp``) and ``close()`` only detaches, leaving the
        user's Chrome window running. If ``browser.cdp_url`` is configured,
        the adapter attaches to that already-running Chrome instead of
        launching one.

        Page-reuse priority (first non-closed page that matches, in order):
        1. existing court page on nycourts.gov / iapps.courts.state.ny.us
        2. existing blank / New Tab page (about:blank, chrome://newtab/, chrome://new-tab-page/, empty URL)
        3. any other non-closed existing page
        4. ``context.new_page()`` as last resort when ``context.pages`` is genuinely empty after startup poll
        The chosen page is stored in ``self._page``. Pre-existing user tabs
        are NEVER closed by this method.
        """
        if self._page is not None and not self._page.is_closed():
            return
        browser_cfg = self.config.get("browser", {})
        # Default to Google Chrome: the connect flow attaches to the user's
        # existing Chrome when one listens on the fixed CDP port, and launches
        # Chrome (never Edge) when it must start a browser itself.
        channel = str(browser_cfg.get("channel", "chrome") or "chrome").strip()
        if channel.lower() not in {"chrome", "msedge"}:
            raise ValueError(f"Unsupported browser channel: {channel!r}")
        timeouts = self.config.get("timeouts_ms", {})
        nav_timeout = int(timeouts.get("navigation", 30000))
        action_timeout = int(timeouts.get("action", 15000))
        cdp_url = browser_cfg.get("cdp_url")

        if cdp_url:
            self._cdp_session = CDPBrowserSession(
                channel=channel.lower(), on_log=self.on_log
            )
            try:
                self._cdp_session.pw = sync_playwright().start()
                self._cdp_session.browser = self._cdp_session.pw.chromium.connect_over_cdp(
                    str(cdp_url)
                )
            except Exception:
                self._cdp_session.shutdown_client()
                raise
            contexts = self._cdp_session.browser.contexts
            if not contexts:
                self._cdp_session.shutdown_client()
                raise RuntimeError(
                    f"CDP endpoint {cdp_url!r} exposes no browser context. "
                    "Start Chrome with --remote-debugging-port and open a window."
                )
            self._cdp_session.context = contexts[0]
            self._cdp_session._log_browser_info(str(cdp_url))
            self._cdp_mode = True
            self._browser = self._cdp_session.browser
            self._context = self._cdp_session.context
        else:
            self._cdp_session = CDPBrowserSession(
                channel=channel.lower(),
                profile_dir=ny_ad2_chrome_profile_dir(),
                executable_path=browser_cfg.get("executable_path"),
                on_log=self.on_log,
            )
            self._context = self._cdp_session.open()
            self._cdp_mode = True
            self._browser = self._cdp_session.browser
            self._process = self._cdp_session.process
            self._cdp_port = self._cdp_session.port
        self._effective_channel = self._cdp_session.effective_channel

        assert self._context is not None
        # Wait for Chrome's initial tab to register before deciding page fate
        from bpm_court_autoscan.browser_session import _wait_for_initial_tab
        _wait_for_initial_tab(self._context)

        pages = [p for p in self._context.pages if not p.is_closed()]
        other_active = (
            self._cdp_session.profile_dir is not None
            and is_profile_busy(self._cdp_session.profile_dir)
        )

        # ---- Page-reuse priority (no tab-dumping) ----
        # 1) existing court page on nycourts.gov / iapps.courts.state.ny.us
        court_page = None
        for p in pages:
            try:
                url = p.url.lower()
                if ("nycourts.gov" in url or "iapps.courts.state.ny.us" in url) and not p.is_closed():
                    court_page = p
                    break
            except Exception:
                continue

        # 2) existing blank / New Tab page
        blank_page = None
        if court_page is None:
            for p in pages:
                try:
                    url = p.url.lower()
                    if url in {"about:blank", "chrome://newtab/", "chrome://new-tab-page/", ""} and not p.is_closed():
                        blank_page = p
                        break
                except Exception:
                    continue

        # 3) any other non-closed existing page
        other_page = None
        if court_page is None and blank_page is None:
            for p in pages:
                try:
                    if not p.is_closed():
                        other_page = p
                        break
                except Exception:
                    continue

        # Select: prefer court page, then blank, then any other, then new_page()
        if court_page is not None:
            chosen = court_page
        elif blank_page is not None:
            chosen = blank_page
        elif other_page is not None:
            chosen = other_page
        elif other_active:
            # Another operation is actively using pages[0]; open a dedicated tab
            chosen = self._context.new_page()
            self._owns_page = True
        else:
            chosen = self._context.new_page()
            self._owns_page = False
        # ------------------------------------------------

        self._page = chosen
        # NO longer close pre-existing user tabs — they are reused or left alone
        self._page.set_default_navigation_timeout(nav_timeout)
        self._page.set_default_timeout(action_timeout)

    def _terminate_process(self) -> None:
        """Abort path only (failed launch): kill the browser we launched."""
        if self._cdp_session is not None:
            self._cdp_session.terminate()
            self._process = None
            self._cdp_port = None

    def terminate_browser(self) -> None:
        """Kill the browser this adapter launched (Disconnect / app close teardown).

        Unlike close(), this terminates the Chrome process and clears the
        persisted CDP port / session registry so the next action starts a
        fresh browser instead of re-attaching to a dead port.
        """
        if self._cdp_session is not None:
            self._cdp_session.terminate()
        self._process = None
        self._cdp_port = None

    def close(self) -> None:
        """Tear the adapter down.

        In CDP mode only the Playwright client is disconnected; the attached
        Chrome process and its windows are left running. If this adapter opened
        a dedicated tab to avoid racing with a concurrent operation, that tab
        is closed first.
        """
        if self._owns_page and self._page is not None:
            try:
                if not self._page.is_closed():
                    self._page.close()
            except Exception as exc:
                logger.debug("Failed to close dedicated page: %s", exc)
        self._owns_page = False
        if self._cdp_session is not None:
            self._cdp_session.disconnect()
        else:  # pragma: no cover - pre-session open failure
            for obj, method in ((self._context, "close"), (self._browser, "close")):
                if obj is None:
                    continue
                try:
                    getattr(obj, method)()
                except Exception as exc:
                    logger.debug("Failed to %s: %s", method, exc)
        self._page = None
        self._context = None
        self._browser = None
        self._pw = None
        self._cdp_mode = False

    def _disconnect_cdp_clean(self) -> None:
        """Disconnect Playwright CDP session without killing the browser process.

        This is used during Cloudflare verification waits: we detach Playwright
        so it stops polling the page (which can cause Turnstile to loop), but the
        visible Chrome window on port 9222 stays running for manual verification.
        Uses ``detach_client()`` (stops the Playwright driver only) rather than
        ``disconnect()`` — the latter calls ``browser.close()`` before
        ``pw.stop()``, and that half-closed connection is what made the next
        ``connect_over_cdp`` fail with "browser was closed while connecting".
        """
        if self._cdp_session is not None:
            self._cdp_session.detach_client()
        self._page = None
        self._context = None
        self._browser = None
        self._pw = None
        self._cdp_mode = False

    def _reattach_cdp(self) -> Page:
        """Re-attach to the running Chrome browser via CDP after manual verification.

        Connects to the existing browser on port 9222 and restores the page
        reference so the normal flow can continue. Creates a fresh Playwright
        instance when the CDP session has been disconnected (e.g., by
        _disconnect_cdp_clean during manual verification wait).

        Returns the new active page object selected by URL (preferring the
        handdowns.shtml tab if present).
        """
        if self._cdp_session is None:
            raise RuntimeError("CDP session not initialized; cannot re-attach.")

        port = self._cdp_session.port
        if port is None:
            raise RuntimeError("CDP port unknown; cannot re-attach.")
        cdp_endpoint = f"http://127.0.0.1:{port}"

        # After _disconnect_cdp_clean(), the CDP session's Playwright instance is None.
        # We must create a fresh sync_playwright() instance to reconnect.
        if self._cdp_session.pw is None:
            pw = sync_playwright().start()
            try:
                browser = pw.chromium.connect_over_cdp(cdp_endpoint)
                self._cdp_session.pw = pw
                self._cdp_session.browser = browser
                self._cdp_session.context = None  # Will be set below
                self._browser = browser
                self._pw = pw
                self._cdp_mode = True
            except Exception as exc:
                raise RuntimeError(
                    f"Failed to re-attach to Chrome over CDP after {cdp_endpoint}: {exc}"
                ) from exc
        else:
            # Reuse existing connection - just refresh the context and page
            self._browser = self._cdp_session.browser
            self._pw = self._cdp_session.pw
            self._cdp_mode = True

        # Select the page whose URL contains nycourts.gov/courts/ad2/handdowns.shtml
        # (or fall back to the first available page).
        contexts = self._cdp_session.browser.contexts
        if not contexts:
            raise RuntimeError("No browser context available after re-attach.")

        self._cdp_session.context = contexts[0]

        pages = [p for p in contexts[0].pages if not p.is_closed()]
        if not pages:
            raise RuntimeError("No pages available after CDP re-attach.")

        handdowns_page = None
        for p in pages:
            try:
                if "nycourts.gov/courts/ad2/handdowns.shtml" in p.url.casefold():
                    handdowns_page = p
                    break
            except Exception:
                continue

        self._page = handdowns_page if handdowns_page is not None else pages[0]
        self._page.set_default_navigation_timeout(
            int(self.config.get("timeouts_ms", {}).get("navigation", 30000))
        )
        self._page.set_default_timeout(
            int(self.config.get("timeouts_ms", {}).get("action", 15000))
        )
        return self._page

        contexts = self._cdp_session.browser.contexts
        if not contexts:
            raise RuntimeError("No browser context available after re-attach.")

        self._cdp_session.context = contexts[0]
        self._cdp_session._log_browser_info(f"http://127.0.0.1:{port}")

        self._browser = self._cdp_session.browser
        self._context = self._cdp_session.context
        self._pw = self._cdp_session.pw
        self._cdp_mode = True

        # Select the page whose URL contains nycourts.gov/courts/ad2/handdowns.shtml
        # (or fall back to the first available page).
        pages = [p for p in self._context.pages if not p.is_closed()]
        if not pages:
            raise RuntimeError("No pages available after CDP re-attach.")

        handdowns_page = None
        for p in pages:
            try:
                if "nycourts.gov/courts/ad2/handdowns.shtml" in p.url.casefold():
                    handdowns_page = p
                    break
            except Exception:
                continue

        self._page = handdowns_page if handdowns_page is not None else pages[0]
        self._page.set_default_navigation_timeout(
            int(self.config.get("timeouts_ms", {}).get("navigation", 30000))
        )
        self._page.set_default_timeout(
            int(self.config.get("timeouts_ms", {}).get("action", 15000))
        )
        return self._page

    def _require_page(self) -> Page:
        if self._page is None or self._page.is_closed():
            if self._page is not None:
                # Disconnect the dead Playwright client before restarting sync
                # Playwright on this thread (avoids "Sync API inside asyncio loop").
                self.close()
            self._page = None
            self.open()
        assert self._page is not None
        return self._page

    def navigate_new_tab(self, url: str) -> None:
        """Open ``url`` in a dedicated tab of the existing CDP session.

        Used by ``Open Court Sites`` so the handdowns and NYSCEF pages open in
        the same persistent Chrome profile (and its Cloudflare clearance
        cookies) instead of launching the system default browser.

        Guard: if ``context.pages`` already has entries, a dedicated tab is
        not opened to avoid creating a second tab from the same profile; the
        caller should reuse the existing page instead.
        """
        self._require_page()
        assert self._context is not None
        # Pick the first non-closed page; if none are closed, open a new tab.
        open_pages = [p for p in self._context.pages if not p.is_closed()]
        if open_pages:
            page = open_pages[0]
        else:
            page = self._context.new_page()
        page.goto(url, wait_until="domcontentloaded")

    def _handdowns_selector(self, key: str) -> str | None:
        selectors = self.config.get("selectors", {}).get("handdowns", {})
        if not isinstance(selectors, dict):
            return None
        selector = selectors.get(key)
        if not selector or str(selector).strip().upper() == "UNVERIFIED":
            return None
        return str(selector)

    @staticmethod
    def _is_cloudflare_challenge(page: Page) -> bool:
        try:
            if "just a moment" in page.title().casefold():
                return True
            error_el = page.locator("#challenge-error-text")
            return error_el.count() > 0 and error_el.first.is_visible()
        except PlaywrightError as exc:
            message = str(exc).lower()
            if any(
                expected in message
                for expected in (
                    "execution context was destroyed",
                    "frame was detached",
                    "most likely because of a navigation",
                )
            ):
                return True
            raise

    def _is_cloudflare_challenge_response(self, response: Any, page: Page) -> bool:
        if response.headers.get("cf-mitigated", "").casefold() == "challenge":
            return True
        if response.status < 400:
            return "just a moment" in page.title().casefold()
        return self._is_cloudflare_challenge(page)

    @staticmethod
    def _same_handdowns_url(candidate: str, url: str) -> bool:
        candidate_parts = urlsplit(candidate)
        url_parts = urlsplit(url)
        return (
            candidate_parts.scheme == url_parts.scheme
            and candidate_parts.netloc == url_parts.netloc
            and candidate_parts.path == url_parts.path
        )

    def _open_handdowns_page(self, page: Page, url: str) -> Page:
        successful_response = False
        # Save reference to the original page for proper cleanup in finally block
        original_page = page

        def observe_response(response: Any) -> None:
            nonlocal successful_response
            if (
                self._same_handdowns_url(response.url, url)
                and response.status < 400
            ):
                successful_response = True

        page.on("response", observe_response)
        nav_timeout = int(
            self.config.get("timeouts_ms", {}).get("navigation", 30000)
        )
        try:
            response = page.goto(url, wait_until="domcontentloaded", timeout=nav_timeout)
            if response is None:
                return original_page

            if self._is_cloudflare_challenge_response(response, page):
                callback = self.on_human_verification
                if callback is None:
                    raise RuntimeError(
                        "The handdowns site is showing a Cloudflare security check. "
                        "Open it in the visible app browser, complete the check, then retry."
                    )

                # ----- Manual verification flow (no CDP polling) -----
                # 1. Disconnect Playwright CDP cleanly so the browser stays alive
                #    on port 9222 but is no longer driven by this adapter.
                self._disconnect_cdp_clean()

                # 2. Poll /json/list to wait for the user to complete the challenge
                #    in the visible Chrome window.  The tab's URL/title will
                #    transition from "Just a moment…" to the handdowns page.
                port = self._cdp_session.port  # type: ignore[attr-defined]
                try:
                    data = urllib.request.urlopen(
                        f"http://127.0.0.1:{port}/json/list", timeout=5.0
                    ).read()
                    tabs = json.loads(data.decode("utf-8"))
                except Exception:
                    tabs = []

                # Log tab state while waiting
                on_log = self.on_log
                while True:
                    try:
                        data = urllib.request.urlopen(
                            f"http://127.0.0.1:{port}/json/list", timeout=5.0
                        ).read()
                        tabs = json.loads(data.decode("utf-8"))
                    except Exception:
                        tabs = []
                    if tabs:
                        tab = tabs[0]  # the primary/only tab
                        title = tab.get("title", "")
                        url_val = tab.get("url", "")
                        if on_log is not None:
                            on_log(
                                f"Waiting for manual Cloudflare verification — "
                                f"tab title: {title!r}, url: {url_val}"
                            )
                        # Stop waiting when the challenge is gone and we're back
                        # on the handdowns page.
                        if (
                            "just a moment" not in title.casefold()
                            and "challenges.cloudflare.com" not in url_val.casefold()
                            and "nycourts.gov" in url_val.casefold()
                        ):
                            break
                    time.sleep(3)
                # -------------------------------------------------------

                # 3. Re-attach CDP to the now-cleared tab and get the NEW page object
                page = self._reattach_cdp()

                # 4. Verify the handdowns content is visible
                try:
                    page.wait_for_load_state("domcontentloaded")
                except PlaywrightError:
                    pass  # the clearance reload is already under way
                if not self._post_clearance_settled(page):
                    raise RuntimeError(
                        "Cloudflare is still showing its verification challenge. "
                        "Complete it in the visible browser before retrying."
                    )
                return page

            if response.status < 400:
                return original_page

            raise RuntimeError(
                f"Handdowns page returned HTTP {response.status}; "
                "available months and documents could not be read."
            )
        finally:
            # Remove listener from the ORIGINAL page, not the potentially reassigned page variable
            if original_page is not None:
                try:
                    original_page.remove_listener("response", observe_response)
                except Exception:
                    pass  # Page may already be closed/stopped

    def _handdown_calendar_events(
        self, page: Page, base_url: str
    ) -> list[tuple[str, str, date]]:
        events: list[tuple[str, str, date]] = []
        for match in _HANDDOWN_EVENT_RE.finditer(page.content()):
            try:
                event_date = date.fromisoformat(match.group("date"))
            except ValueError:
                continue
            events.append(
                (
                    match.group("title").strip(),
                    urljoin(base_url, match.group("href")),
                    event_date,
                )
            )
        return events

    def _nyscef_selectors(self) -> dict[str, str]:
        check_verified_selectors(
            self.config,
            "nyscef",
            required_keys=("case_search_input", "case_search_submit"),
        )
        return dict(self.config["selectors"]["nyscef"])

    def _nyscef_selector(self, key: str) -> str | None:
        selectors = self.config.get("selectors", {}).get("nyscef", {})
        if not isinstance(selectors, dict):
            return None
        selector = selectors.get(key)
        if not selector or str(selector).strip().upper() == "UNVERIFIED":
            return None
        return str(selector)

    def _has_visible_case_search_form(self, page: Page) -> bool:
        """Check if the Case Search form is visible and ready for input."""
        try:
            input_selector = self._nyscef_selector("case_search_input")
            if input_selector is None:
                return False
            inputs = page.locator(input_selector)
            if inputs.count() > 0 and inputs.first.is_visible():
                # Verify no challenge iframe is visible
                challenge_selectors = [
                    "iframe[src*='challenges.cloudflare.com']",
                    "iframe[title*='hcaptcha']",
                    "iframe[title*='recaptcha']",
                ]
                for selector in challenge_selectors:
                    iframes = page.locator(selector)
                    if iframes.count() > 0:
                        for i in range(iframes.count()):
                            frame = iframes.nth(i)
                            if frame.is_visible():
                                # Check bounding rect to ensure it's actually visible (not hidden)
                                box = frame.bounding_box()
                                if box and box.get("width", 0) >= 50 and box.get("height", 0) >= 50:
                                    return False
                return True
            return False
        except PlaywrightError:
            return False

    @staticmethod
    def _detect_verification_kind(page: Page) -> str | None:
        """Return 'hcaptcha', 'cloudflare', or None if no visible challenge is active."""
        try:
            title = (page.title() or "").lower()
            if "captcha" in title:
                return "hcaptcha"
            if "just a moment" in title:
                return "cloudflare"
            error_el = page.locator("#challenge-error-text")
            if error_el.count() > 0 and error_el.first.is_visible():
                return "cloudflare"
        except PlaywrightError:
            return None

        checks = (
            ("hcaptcha", "iframe[src*='hcaptcha']"),
            ("hcaptcha", "iframe[title*='hCaptcha']"),
            ("cloudflare", "iframe[src*='challenges.cloudflare.com']"),
        )
        for kind, selector in checks:
            challenges = page.locator(selector)
            try:
                count = challenges.count()
            except PlaywrightError:
                continue
            for index in range(count):
                challenge = challenges.nth(index)
                try:
                    if not challenge.is_visible():
                        continue
                    if (challenge.get_attribute("aria-hidden") or "").lower() == "true":
                        continue
                    box = challenge.bounding_box()
                    if box is None:
                        continue
                    if float(box.get("width", 0)) >= 40 and float(box.get("height", 0)) >= 40:
                        return kind
                except PlaywrightError:
                    continue
        return None

    @classmethod
    def _has_visible_captcha(cls, page: Page) -> bool:
        """True when an active, visible hCaptcha or Cloudflare challenge is on screen.

        Catches both the checkbox widget (~300x74) and the full puzzle modal
        (~300x400+), while ignoring 0x0 or hidden passive embeds.
        """
        return cls._detect_verification_kind(page) is not None

    def _verification_watchdog(
        self, page: Page, base_check: Callable[[], bool]
    ) -> Callable[[], bool]:
        """Wrap a verification completion check with throttled progress logging.

        While a manual-verification wait is active the worker polls the check
        every 0.25 s. This wrapper logs the browser's current URL and page
        title about every :data:`_VERIFICATION_LOG_INTERVAL_SECONDS` seconds so
        the log shows exactly what state the visible browser is in while
        waiting, instead of the connect appearing to hang silently.
        """
        state = {"last_log": 0.0}

        def check() -> bool:
            now = time.monotonic()
            if now - state["last_log"] >= _VERIFICATION_LOG_INTERVAL_SECONDS:
                state["last_log"] = now
                if self.on_log is not None:
                    try:
                        url = page.url
                        title = page.title()
                    except PlaywrightError:
                        url, title = "<page busy navigating>", ""
                    except Exception:  # noqa: BLE001 - logging must never break the wait
                        url, title = "<unknown>", ""
                    self.on_log(
                        f"Waiting for manual verification — browser page: {url} "
                        f"(title: {title!r})"
                    )
            return base_check()

        return check

    def _post_clearance_settled(self, page: Page, timeout_s: float = 10.0) -> bool:
        """Poll a bounded window for the post-clearance navigation to settle.

        The instant a Cloudflare challenge clears, the tab is usually still
        reloading: a single title/locator read can see "Just a moment..."
        (or a destroyed execution context) and misjudge a successful
        clearance as a failure — which is what made Connect die right after
        the user completed the check. Returns True once no challenge is
        visible within ``timeout_s``.
        """
        deadline = time.monotonic() + timeout_s
        while True:
            try:
                if not self._is_cloudflare_challenge(page):
                    return True
            except PlaywrightError:
                pass  # transient mid-reload; retry until the deadline
            if time.monotonic() >= deadline:
                return False
            try:
                page.wait_for_timeout(500)
            except PlaywrightError:
                time.sleep(0.5)

    def fetch_available_months(self) -> list[MonthOption]:
        """Discover available months from links and options on the handdowns page."""
        check_verified_selectors(
            self.config, "handdowns", required_keys=("month_links",)
        )
        page = self._require_page()
        handdowns_url = self.config["urls"]["handdowns"]
        page = self._open_handdowns_page(page, handdowns_url)
        calendar_events = self._handdown_calendar_events(page, handdowns_url)
        if calendar_events:
            months = {
                (event_date.year, event_date.month)
                for title, _, event_date in calendar_events
                if "motion" in title.lower() or "decision" in title.lower()
            }
            if months:
                return [
                    MonthOption(
                        label=format_month_label(year, month),
                        year=year,
                        month=month,
                        url=handdowns_url,
                    )
                    for year, month in sorted(months, reverse=True)
                ]

        selector = self._handdowns_selector("month_links")
        elements = page.locator(selector).all()
        seen: dict[tuple[int, int], MonthOption] = {}
        for elem in elements:
            raw_text = " ".join((elem.inner_text() or "").split())
            href = elem.get_attribute("href") or ""
            value = elem.get_attribute("value") or ""
            try:
                year, month = parse_month_label(raw_text)
            except ValueError:
                continue

            target_url = urljoin(handdowns_url, href) if href else handdowns_url
            form_data = {"month_value": value} if value and not href else None
            key = (year, month)
            if key not in seen:
                seen[key] = MonthOption(
                    label=format_month_label(year, month),
                    year=year,
                    month=month,
                    url=target_url,
                    form_data=form_data,
                )

        return sorted(seen.values(), key=lambda m: (m.year, m.month), reverse=True)

    def open_handdowns_month(self, month: MonthOption) -> Page:
        """Open a visible browser window with the handdowns calendar on the requested month."""
        check_verified_selectors(
            self.config, "handdowns", required_keys=("calendar_heading",)
        )
        page = self._require_page()
        handdowns_url = self.config["urls"]["handdowns"]
        page = self._open_handdowns_page(page, handdowns_url)
        page.wait_for_selector(self._handdowns_selector("calendar_heading"))
        page.evaluate(
            """({year, month}) => {
                if (!window.jQuery || !window.jQuery.fn.fullCalendar) {
                    throw new Error("The handdowns calendar did not initialize.");
                }
                window.jQuery("#Handdown").fullCalendar(
                    "gotoDate",
                    new Date(year, month - 1, 1)
                );
            }""",
            {"year": month.year, "month": month.month},
        )
        expected_label = format_month_label(month.year, month.month).title()
        calendar_heading = self._handdowns_selector("calendar_heading")
        page.wait_for_function(
            """([selector, expected]) => {
                const heading = document.querySelector(selector);
                return heading && heading.textContent.trim() === expected;
            }""",
            arg=[calendar_heading, expected_label],
        )
        return page

    def list_handdown_documents(self, month: MonthOption) -> list[HandDown]:
        """Discover the month's motion lists and decisions, newest first."""
        page = self._require_page()
        base_url = month.url or self.config["urls"]["handdowns"]
        page = self._open_handdowns_page(page, base_url)

        calendar_events = self._handdown_calendar_events(page, base_url)
        if calendar_events:
            docs: list[HandDown] = []
            seen_urls: set[str] = set()
            for title, full_url, event_date in calendar_events:
                if (event_date.year, event_date.month) != (month.year, month.month):
                    continue
                title_lower = title.lower()
                if "motion" in title_lower:
                    kind = KIND_MOTION_LIST
                elif "decision" in title_lower:
                    kind = KIND_DECISION
                else:
                    continue
                if full_url in seen_urls:
                    continue
                seen_urls.add(full_url)
                filename = Path(full_url.split("?")[0]).name or "handdown.pdf"
                docs.append(
                    HandDown(
                        kind=kind,
                        date=format_display_date(event_date),
                        date_iso=event_date.isoformat(),
                        filename=filename,
                        url=full_url,
                    )
                )
            docs.sort(key=lambda d: (d.date_iso, d.filename), reverse=True)
            return docs

        # Fallback: static link selectors — require verification
        check_verified_selectors(
            self.config,
            "handdowns",
            required_keys=("motion_list_links", "decision_links"),
        )
        docs: list[HandDown] = []
        seen_urls: set[str] = set()
        motion_selector = self._handdowns_selector("motion_list_links")
        decision_selector = self._handdowns_selector("decision_links")
        motion_elements = page.locator(motion_selector).all()
        decision_elements = page.locator(decision_selector).all()

        # 1. Motion lists
        for elem in motion_elements:
            href = (elem.get_attribute("href") or "").strip()
            if not href:
                continue
            link_text = (elem.inner_text() or "").strip()
            full_url = urljoin(base_url, href)
            if full_url in seen_urls:
                continue
            seen_urls.add(full_url)
            filename = Path(full_url.split("?")[0]).name or "motion_list.pdf"
            try:
                parsed_date = parse_motion_list_date(filename)
            except ValueError:
                parsed_date = parse_date_from_text(link_text)
            docs.append(
                HandDown(
                    kind=KIND_MOTION_LIST,
                    date=format_display_date(parsed_date),
                    date_iso=parsed_date.isoformat(),
                    filename=filename,
                    url=full_url,
                )
            )

        # 2. Decisions
        for elem in decision_elements:
            href = (elem.get_attribute("href") or "").strip()
            if not href:
                continue
            link_text = (elem.inner_text() or "").strip()
            full_url = urljoin(base_url, href)
            if full_url in seen_urls:
                continue
            seen_urls.add(full_url)
            filename = Path(full_url.split("?")[0]).name or "decision.pdf"
            parsed_date = parse_decision_date(link_text, full_url)
            docs.append(
                HandDown(
                    kind=KIND_DECISION,
                    date=format_display_date(parsed_date),
                    date_iso=parsed_date.isoformat(),
                    filename=filename,
                    url=full_url,
                )
            )

        docs.sort(key=lambda d: (d.date_iso, d.filename), reverse=True)
        return docs

    def list_all_months_documents(self) -> dict[str, list[HandDown]]:
        """List motion lists and decisions for every month in one page load.

        Opens the handdowns page once, parses all calendar events, and groups
        them by (year, month). Returns a mapping of YYYY-MM month keys to
        document lists (newest first), using the same kind/filename/dedupe
        rules as list_handdown_documents.
        """
        page = self._require_page()
        base_url = self.config["urls"]["handdowns"]
        page = self._open_handdowns_page(page, base_url)

        calendar_events = self._handdown_calendar_events(page, base_url)
        grouped: dict[tuple[int, int], list[HandDown]] = {}
        seen_urls: set[str] = set()
        for title, full_url, event_date in calendar_events:
            title_lower = title.lower()
            if "motion" in title_lower:
                kind = KIND_MOTION_LIST
            elif "decision" in title_lower:
                kind = KIND_DECISION
            else:
                continue
            if full_url in seen_urls:
                continue
            seen_urls.add(full_url)
            filename = Path(full_url.split("?")[0]).name or "handdown.pdf"
            grouped.setdefault((event_date.year, event_date.month), []).append(
                HandDown(
                    kind=kind,
                    date=format_display_date(event_date),
                    date_iso=event_date.isoformat(),
                    filename=filename,
                    url=full_url,
                )
            )

        return {
            f"{year:04d}-{month:02d}": sorted(
                docs, key=lambda d: (d.date_iso, d.filename), reverse=True
            )
            for (year, month), docs in sorted(grouped.items(), reverse=True)
        }

    def download_source_pdf(
        self, handdown: HandDown, dest_path: Path, rescan: bool = False
    ) -> Path:
        """Download a motion list or decision PDF to the caller-supplied path
        (output_dir/<listing stem>/<original filename>)."""
        page = self._require_page()
        dest_path.parent.mkdir(parents=True, exist_ok=True)

        def _existing_file_is_pdf() -> bool:
            try:
                with dest_path.open("rb") as handle:
                    return handle.read(5) == b"%PDF-"
            except OSError:
                return False

        if dest_path.exists() and not rescan and _existing_file_is_pdf():
            try:
                head = page.context.request.head(handdown.url)
                content_length = head.headers.get("content-length")
                if content_length and int(content_length) == dest_path.stat().st_size:
                    return dest_path
            except Exception:
                if dest_path.stat().st_size > 0:
                    return dest_path

        handdowns_url = self.config["urls"]["handdowns"]
        if page.url != handdowns_url:
            page = self._open_handdowns_page(page, handdowns_url)

        fetch_result = self._fetch_pdf(page, handdown.url)
        if not isinstance(fetch_result, dict):
            raise RuntimeError(
                f"Could not read the browser response for {handdown.filename}."
            )
        status = fetch_result.get("status")
        if not isinstance(status, int):
            raise RuntimeError(
                f"Could not read the HTTP status for {handdown.filename}."
            )

        if not 200 <= status < 300:
            if self._is_cloudflare_fetch_result(fetch_result):
                # Surface the Cloudflare challenge in the same visible tab so the
                # user can complete it manually, then re-fetch with the cleared
                # persistent-profile session. Single navigation — no retry loop.
                if not self._surface_cloudflare_and_refetch(
                    page, handdown.url, handdown.filename
                ):
                    raise HumanVerificationRequired(
                        f"[VERIFICATION REQUIRED] Cloudflare is blocking download of "
                        f"{handdown.filename}. Complete the check in the visible "
                        f"browser tab, then retry the scan."
                    )
                fetch_result = self._fetch_pdf(page, handdown.url)
                if not isinstance(fetch_result, dict):
                    raise RuntimeError(
                        f"Could not read the browser response for {handdown.filename}."
                    )
                status = fetch_result.get("status")
                if not isinstance(status, int) or not 200 <= status < 300:
                    raise RuntimeError(
                        f"Failed to download {handdown.filename}: HTTP {status} "
                        f"(request_url={handdown.url}, page_url={page.url})."
                    )
            else:
                content_type = fetch_result.get("content_type", "unknown")
                server = fetch_result.get("server", "")
                cf_ray = fetch_result.get("cf_ray", "")
                body_snippet = self._fetch_body_snippet(fetch_result)
                raise RuntimeError(
                    f"Failed to download {handdown.filename}: HTTP {status} "
                    f"(request_url={handdown.url}, page_url={page.url}, "
                    f"content-type={content_type}, server={server!r}, "
                    f"cf-ray={cf_ray!r}, body={body_snippet!r})."
                )

        encoded_content = fetch_result.get("body")
        if not isinstance(encoded_content, str):
            raise RuntimeError(
                f"Could not read the PDF data for {handdown.filename}."
            )
        try:
            content = base64.b64decode(encoded_content, validate=True)
        except (binascii.Error, ValueError) as exc:
            raise RuntimeError(
                f"Could not decode the PDF data for {handdown.filename}."
            ) from exc
        if b"%PDF-" not in content[:1024]:
            content_type = fetch_result.get("content_type", "unknown")
            raise RuntimeError(
                f"Expected a PDF for {handdown.filename}, but received "
                f"content-type {content_type}."
            )
        atomic_write_bytes(dest_path, content)
        return dest_path

    def _fetch_pdf(self, page: Page, url: str) -> Any:
        """In-page fetch of a PDF, returning the browser's response dict.

        This is the normal download path (kept as page.evaluate(fetch(...))).
        cf-mitigated is captured so Cloudflare challenges can be detected.
        """
        return page.evaluate(
            """async url => {
                const response = await fetch(url, {credentials: "include"});
                const bytes = new Uint8Array(await response.arrayBuffer());
                let binary = "";
                for (let offset = 0; offset < bytes.length; offset += 0x8000) {
                    binary += String.fromCharCode(
                        ...bytes.subarray(offset, offset + 0x8000)
                    );
                }
                return {
                    status: response.status,
                    content_type: response.headers.get("content-type") || "unknown",
                    server: response.headers.get("server") || "",
                    cf_mitigated: response.headers.get("cf-mitigated") || "",
                    cf_ray: response.headers.get("cf-ray") || "",
                    body: btoa(binary)
                };
            }""",
            url,
        )

    def _fetch_body_snippet(self, fetch_result: Any) -> str:
        """Best-effort decode of the fetch body for error messages."""
        if not isinstance(fetch_result, dict):
            return "<no fetch result>"
        encoded_body = fetch_result.get("body")
        if not isinstance(encoded_body, str):
            return "<no body>"
        try:
            body_bytes = base64.b64decode(encoded_body, validate=True)
            return body_bytes[:500].decode("utf-8", "replace")
        except Exception:
            return "<could not decode body>"

    def _is_cloudflare_fetch_result(self, fetch_result: Any) -> bool:
        """Return True when an in-page fetch result indicates a Cloudflare challenge."""
        if not isinstance(fetch_result, dict):
            return False
        server = str(fetch_result.get("server", "")).casefold()
        cf_mitigated = str(fetch_result.get("cf_mitigated", "")).casefold()
        body_snippet = self._fetch_body_snippet(fetch_result).casefold()
        if "cloudflare" in server:
            return True
        if cf_mitigated == "challenge":
            return True
        for marker in ("just a moment", "challenges.cloudflare.com", "cf-challenge"):
            if marker in body_snippet:
                return True
        return False

    def _surface_cloudflare_and_refetch(
        self, page: Page, request_url: str, filename: str
    ) -> bool:
        """Surface a Cloudflare challenge in the visible tab and wait for manual clearance.

        Navigates to ``request_url`` once (no retry loop) on the same visible
        tab, then runs the human-verification pause flow. Returns True when the
        challenge cleared; False when verification was not completed (e.g. CLI
        mode with no callback, or the user did not clear it).
        """
        callback = self.on_human_verification
        if callback is None:
            return False

        page.goto(request_url, wait_until="domcontentloaded")

        def is_cleared() -> bool:
            try:
                return not self._is_cloudflare_challenge(page)
            except Exception:
                return False

        if not callback(
            f"source PDF download ({filename})",
            self._verification_watchdog(page, is_cleared),
        ):
            return False

        try:
            page.wait_for_load_state("domcontentloaded")
        except Exception:
            pass
        return self._post_clearance_settled(page)

    def _select_search_county(self, page: Page) -> None:
        """Pick the configured County filter on CaseSearch before submitting.

        Job Aid step: under Narrow Your Results, select County
        'Appellate Division - 2nd Dept' (option value 96, verified live
        2026-12-17). Skipped gracefully when the selector is absent or
        UNVERIFIED so a config without county keys behaves as before.
        """
        dropdown_selector = self._nyscef_selector("county_dropdown")
        if dropdown_selector is None:
            return
        dropdowns = page.locator(dropdown_selector)
        if not dropdowns.count():
            return
        dropdown = dropdowns.first
        option_value = str(
            self.config.get("selectors", {}).get("nyscef", {}).get(
                "county_option_value", ""
            )
        ).strip()
        if option_value:
            try:
                dropdown.select_option(value=option_value)
                return
            except PlaywrightError:
                pass
        try:
            dropdown.select_option(label="Appellate Division - 2nd Dept")
        except PlaywrightError:
            # The county filter is a narrowing aid, not a hard requirement;
            # never block the search over it.
            pass

    @staticmethod
    def _normalize_docket_text(value: str) -> str:
        """Collapse docket text so '2020-09425' and '202009425' compare equal."""
        return re.sub(r"[\s\-]+", "", (value or "").strip().lower())

    def _matching_nyscef_result(self, page: Page, docket: str) -> Any | None:
        check_verified_selectors(
            self.config, "nyscef", required_keys=("result_link",)
        )
        selector = self._nyscef_selector("result_link")
        results = page.locator(selector)
        if not results.count():
            return None
        target = self._normalize_docket_text(docket)
        if not target:
            return None
        for candidate in results.all():
            text = self._normalize_docket_text(candidate.inner_text() or "")
            if target in text:
                return candidate
        return None

    def _manual_verification_complete(
        self, page: Page, docket: str
    ) -> bool:
        try:
            if self._has_visible_captcha(page):
                return False
            title = (page.title() or "").lower()
            if "captcha" in title:
                return False
            url = (page.url or "").lower()
            # If we are already on the CaseSearchResults page, verification passed
            # even when there are no matching cases (only Modify Search | New Search).
            if "casesearchresults" in url or "case search results" in title:
                return True
            result_selector = self._nyscef_selector("result_link")
            if (
                result_selector is not None
                and self._matching_nyscef_result(page, docket) is not None
            ):
                return True
            input_selector = self._nyscef_selector("case_search_input")
            if input_selector is not None:
                inputs = page.locator(input_selector)
                if inputs.count() and inputs.first.is_visible():
                    return True
            body_text = (page.locator("body").inner_text() or "").lower()
            if any(
                marker in body_text
                for marker in (
                    "modify search",
                    "no cases found",
                    "no results found",
                )
            ):
                return True
            return False
        except PlaywrightError as exc:
            message = str(exc).lower()
            if any(
                expected in message
                for expected in (
                    "execution context was destroyed",
                    "frame was detached",
                    "most likely because of a navigation",
                )
            ):
                return False
            raise

    @staticmethod
    def _goto_case_search_page(page: Page, search_url: str) -> None:
        last_exc: PlaywrightError | None = None
        for attempt in range(3):
            try:
                page.goto(search_url, wait_until="domcontentloaded")
                return
            except PlaywrightError as exc:
                last_exc = exc
                if "err_aborted" not in str(exc).lower():
                    raise
                if attempt < 2:
                    page.wait_for_timeout(500 * (attempt + 1))
        assert last_exc is not None
        raise last_exc

    def _wait_for_search_results_markers(self, page: Page) -> str:
        """Classify the post-submit page: 'match' when the results table has
        rows, 'no_cases' on a clear empty state, else 'pending'.

        TODO(verify): empty-state wording is expected to be 'No cases found'
        per the 2026-12-17 recon pages; confirm on a live no-hit search.
        """
        result_selector = self._nyscef_selector("result_link")
        if not result_selector:
            raise SelectorNotVerified("nyscef", ["result_link"])
        try:
            results = page.locator(result_selector)
            if results.count():
                return "match"
            body_text = (page.locator("body").inner_text() or "").lower()
        except PlaywrightError as exc:
            if self._is_navigation_context_error(exc):
                return "pending"
            raise
        if (
            "no cases found" in body_text
            or "no results found" in body_text
            or "modify search" in body_text
        ):
            return "no_cases"
        return "pending"

    def _wait_for_document_list(self, page: Page) -> bool:
        """Wait until the Document List page is actually shown after clicking a
        result: the verified document table has rows, a 'Return to Search Results'
        link is present, or a known-empty state ("No documents", "Sealed", "Restricted")
        is detected.

        Gives the table a generous wait with one reload attempt before failing —
        NYSCEF sometimes needs extra time to render the document list after case
        search results load. Also checks for Cloudflare/hCaptcha challenges that
        may appear after clicking a case link, and detects genuinely empty/restricted
        / sealed cases instead of timing out as an error.

        Returns True when a document list (with or without documents) is confirmed,
        or when an empty/sealed/restricted state is identified.
        Returns False only when a genuine load failure occurs.
        """
        # ---- Multi-fallback selector: try documented_link first, then body patterns ----
        navigation_timeout = int(
            self.config.get("timeouts_ms", {}).get("navigation", 30000)
        )
        deadline = time.monotonic() + navigation_timeout / 1000
        reload_attempted = False

        # Body-text keywords that signal an empty / restricted / sealed state
        empty_keywords = {"no documents", "sealed", "restricted", "no brief available"}

        while time.monotonic() < deadline:
            # --- FIX 2a: Check for Cloudflare/hCaptcha challenges that may appear
            # --- after clicking a case link. If detected, stop waiting and let
            # --- the caller re-enter the verification wait loop.
            if self._has_visible_captcha(page):
                return False

            # --- FIX 2b: Try the documented_link selector first (if configured) ----
            document_selector = self._nyscef_selector("document_link")
            tried_selector = False
            if document_selector:
                try:
                    docs = page.locator(document_selector)
                    if docs.count() > 0:
                        # At least one document link found — document list is loaded
                        return True
                except PlaywrightError:
                    pass
                tried_selector = True

            # --- FIX 2c: Fallback — check body text for known patterns ----
            try:
                body_text = (page.locator("body").inner_text() or "").lower()
            except PlaywrightError:
                body_text = ""

            # Check for empty/restricted/sealed states
            for kw in empty_keywords:
                if kw in body_text:
                    # Genuine empty state — not an error, just no briefs to download
                    logger.info(
                        "Case %s has no downloadable documents (keyword: %s)",
                        self._current_docket or "?",
                        kw,
                    )
                    return True

            # Check for "Return to Search Results" link (confirms document page loaded)
            if "return to search results" in body_text:
                return True

            # Check for document table rows containing #, Document, Filed By, Status
            doc_row_keywords = ["#", "document", "filed by", "status"]
            doc_row_count = 0
            # Try generic row selectors as fallback when documented_link isn't available
            for sel in ["table tr", "tr"]:
                try:
                    rows = page.locator(sel).all()
                    if rows:
                        for row in rows:
                            try:
                                row_text = (row.inner_text() or "").lower()
                                if any(kw in row_text for kw in doc_row_keywords):
                                    doc_row_count += 1
                            except PlaywrightError:
                                continue
                        if doc_row_count > 0:
                            return True
                except PlaywrightError:
                    continue

            # --- FIX 2d: One reload attempt if list still hasn't appeared past halfway ----
            if not reload_attempted and time.monotonic() > deadline / 2:
                try:
                    page.reload(wait_until="domcontentloaded")
                    page.wait_for_timeout(1000)
                    reload_attempted = True
                    # After reload, restart the loop — re-check captchas and selectors
                    continue
                except PlaywrightError:
                    pass
            page.wait_for_timeout(250)

        # Final attempt after timeout — one more check with longer pause
        page.wait_for_timeout(500)
        # Re-check with the documented_link selector one last time
        document_selector = self._nyscef_selector("document_link")
        if document_selector:
            try:
                docs = page.locator(document_selector)
                if docs.count() > 0:
                    return True
            except PlaywrightError:
                pass
        # Final body-text check for empty/sealed states
        try:
            body_text = (page.locator("body").inner_text() or "").lower()
        except PlaywrightError:
            body_text = ""
        for kw in empty_keywords:
            if kw in body_text:
                logger.info(
                    "Case %s final check: no downloadable documents (keyword: %s)",
                    self._current_docket or "?",
                    kw,
                )
                return True
        # Check for "Return to Search Results" one more time
        if "return to search results" in body_text:
            return True

        return False

    @staticmethod
    def _is_navigation_context_error(exc: PlaywrightError) -> bool:
        message = str(exc).lower()
        return any(
            expected in message
            for expected in (
                "execution context was destroyed",
                "frame was detached",
                "most likely because of a navigation",
            )
        )

    def _wait_for_search_input(self, page: Page, docket: str, selector: str) -> bool:
        navigation_timeout = int(self.config.get("timeouts_ms", {}).get("navigation", 30000))
        deadline = time.monotonic() + navigation_timeout / 1000
        verification_attempted = False
        while time.monotonic() < deadline:
            kind = self._detect_verification_kind(page)
            if kind is not None:
                # Emit verification_required signal so GUI updates to "Waiting for captcha"
                if self.on_verification_started is not None:
                    self.on_verification_started("hCaptcha" if kind == "hcaptcha" else "Cloudflare verification")

                verification_attempted = True
                logger.info("Waiting for %s verification on %s...", kind, docket)

                # ----- Manual verification flow (no CDP polling) -----
                # 1. Disconnect Playwright CDP cleanly so the browser stays alive
                #    on the CDP port but is no longer driven by this adapter.
                self._disconnect_cdp_clean()

                # 2. Poll /json/list to wait for the user to complete the challenge
                port = self._cdp_session.port
                while True:
                    try:
                        data = urllib.request.urlopen(
                            f"http://127.0.0.1:{port}/json/list", timeout=5.0
                        ).read()
                        tabs = json.loads(data.decode("utf-8"))
                    except Exception:
                        tabs = []

                    if tabs:
                        # Find the CaseSearch tab (or use the first tab)
                        tab = tabs[0]
                        for t in tabs:
                            if "nyscef" in t.get("url", "").lower() and "casesearch" in t.get("url", "").lower():
                                tab = t
                                break

                        title = tab.get("title", "")
                        url_val = tab.get("url", "")
                        if self.on_log is not None:
                            # Detect challenge type for proper labeling
                            is_cloudflare = (
                                "challenges.cloudflare.com" in url_val.casefold()
                                or "just a moment" in title.casefold()
                            )
                            is_hcaptcha = "captcha" in title.casefold()
                            # Only log as waiting if there's actually a challenge;
                            # if we're already on CaseSearch (title='Case Search'),
                            # skip the log to avoid misleading "Waiting for hCaptcha"
                            if is_cloudflare or is_hcaptcha:
                                kind_label = "Cloudflare verification" if is_cloudflare else "hCaptcha"
                                self.on_log(
                                    f"Waiting for {kind_label} — "
                                    f"tab title: {title!r}, url: {url_val}"
                                )

                        # Stop waiting when the challenge is gone
                        is_cloudflare = (
                            "challenges.cloudflare.com" in url_val.casefold()
                            or "just a moment" in title.casefold()
                        )
                        is_hcaptcha = "captcha" in title.casefold()
                        if not is_cloudflare and not is_hcaptcha and "nyscef" in url_val.casefold():
                            break
                    time.sleep(3)
                # -------------------------------------------------------

                # Emit verification_cleared signal so GUI updates back to "Scanning"
                if self.on_verification_cleared is not None:
                    self.on_verification_cleared("hCaptcha" if kind == "hcaptcha" else "Cloudflare verification")

                # 3. Re-attach CDP to the now-cleared tab and get the NEW page object
                logger.info("Verification completed — reattaching for fresh page object...")
                page = self._reattach_cdp()

                # Wait 3 seconds and verify the Case Search form is visible before continuing
                time.sleep(3.0)
                if not self._has_visible_case_search_form(page):
                    logger.warning("Case Search form not visible after verification; waiting longer...")
                    page.wait_for_timeout(2000)

                continue

            inputs = page.locator(selector)
            if inputs.count() and inputs.first.is_visible():
                return verification_attempted
            page.wait_for_timeout(300)
        raise RuntimeError("NYSCEF case-search form did not become available.")

    def search(self, docket: str) -> bool:
        """Search NYSCEF, pausing for one manual challenge and stopping on recurrence."""
        # Normalize consolidated dockets before searching NYSCEF
        docket = normalize_ny_docket(docket)
        self._current_docket = docket
        selectors = self._nyscef_selectors()
        page = self._require_page()
        search_url = self.config["urls"]["case_search"]
        self._goto_case_search_page(page, search_url)

        # Fail-fast guard: two consecutive identical locator/selectors errors
        # (e.g. a Playwright strict-mode violation on an ambiguous submit button)
        # stop the scan cleanly instead of retrying the same broken selector.
        selector_error_streak = 0

        def _selector_error_stop(exc: PlaywrightError, context: str) -> None:
            nonlocal selector_error_streak
            message = str(exc).lower()
            if "strict mode violation" not in message:
                raise
            selector_error_streak += 1
            logger.warning(
                "%s: selectors error in %s (%s) — consecutive streak %d/2",
                docket, context, exc, selector_error_streak,
            )
            if selector_error_streak >= 2:
                raise SelectorErrorStop(
                    f"Stopped scan on {docket}: {selector_error_streak} consecutive "
                    f"identical selector errors in {context}; last error: {exc}. "
                    f"Check config/ny_ad2.yaml selectors."
                )

        verification_attempted = self._wait_for_search_input(
            page, docket, selectors["case_search_input"]
        )
        # After verification, _wait_for_search_input() reattaches and gets a fresh page.
        # Re-read self._page so we don't use a stale page object from the old instance.
        page = self._require_page()
        page.locator(selectors["case_search_input"]).fill(docket)
        self._select_search_county(page)
        submit_selector = selectors["case_search_submit"]
        # Wait for the results page navigation after clicking Search.
        # Cap the blind wait: if an inline hCaptcha/Cloudflare challenge or
        # slow/JS-handled submit does not commit a navigation within 10s, fall
        # through into the polling loop below so captcha detection and result
        # polling run instead of timing out after 30s.
        nav_timeout = int(
            self.config.get("timeouts_ms", {}).get("navigation", 30000)
        )
        submit_nav_timeout = min(nav_timeout, 4000)
        try:
            with page.expect_navigation(
                wait_until="domcontentloaded", timeout=submit_nav_timeout
            ):
                try:
                    page.locator(submit_selector).click(no_wait_after=True)
                except PlaywrightError as exc:
                    _selector_error_stop(exc, "CaseSearch submit")
        except PlaywrightTimeoutError:
            logger.debug(
                "CaseSearch submit for %s did not navigate within %dms; "
                "polling page state directly.",
                docket,
                submit_nav_timeout,
            )
        post_submit_verification = False
        # NYSCEF serves an hCaptcha interstitial (and, without it, the results
        # page) some seconds after submit; domcontentloaded fires before either
        # exists. Poll instead of judging the first empty snapshot NOT_FOUND.
        grace_ms = int(
            self.config.get("timeouts_ms", {}).get("search_result_grace_ms", 3000)
        )
        deadline = time.monotonic() + grace_ms / 1000

        while True:
            result = self._matching_nyscef_result(page, docket)
            if result is not None:
                # --- FIX 1: Wait for real navigation after clicking the case link ---
                # Get the link's href before clicking, so we can retry or navigate
                # directly if the click doesn't trigger a navigation event.
                link_href = None
                try:
                    link_href = result.get_attribute("href")
                except PlaywrightError:
                    pass

                result.click()
                # Wait for navigation away from CaseSearchResults; give it a
                # generous cap so slow NYSCEF responses don't immediately timeout.
                try:
                    page.wait_for_load_state(
                        "domcontentloaded", timeout=15000
                    )
                except PlaywrightTimeoutError:
                    # Slow load — don't fail immediately; try navigating directly
                    # to the saved href if we captured one.
                    if link_href and "nyscef" in link_href.casefold():
                        try:
                            page.goto(link_href, wait_until="domcontentloaded", timeout=20000)
                        except PlaywrightError:
                            pass  # fall through to document list wait below

                # --- FIX 3: Retry once on transient failure before marking as ERROR ----
                if not self._wait_for_document_list(page):
                    # First attempt failed — log a retry message and reload the page once
                    logger.info(
                        "Document list failed to load for %s — retrying once with reload",
                        self._current_docket or "?",
                    )
                    try:
                        page.reload(wait_until="domcontentloaded")
                        page.wait_for_timeout(1500)  # Give it time to render after reload
                    except PlaywrightError:
                        pass  # Reload failed — fall through to the error below

                    # Second attempt
                    if not self._wait_for_document_list(page):
                        raise PlaywrightError(
                            "NYSCEF Document List did not load after opening the case."
                        )
                return True

            kind = self._detect_verification_kind(page)
            if kind is None:
                state = self._wait_for_search_results_markers(page)
                if state == "match":
                    # Rows exist but the exact docket match is still pending;
                    # fall through to the match check on the next loop pass.
                    if time.monotonic() < deadline:
                        page.wait_for_timeout(250)
                        continue
                    return False
                if state == "no_cases":
                    match_result = self._matching_nyscef_result(page, docket)
                    if match_result is None:
                        logger.info("No matching case found for %s — moving to next docket", docket)
                        return False
                    if time.monotonic() >= deadline:
                        return False
                    page.wait_for_timeout(150)
                    continue
                if time.monotonic() < deadline:
                    page.wait_for_timeout(250)
                    continue
                if post_submit_verification:
                    raise HumanVerificationRequired(
                        "NYSCEF cleared hCaptcha but no case result was confirmed; "
                        "stopping without resubmitting the docket."
                    )
                return False
            if verification_attempted:
                logger.info("hCaptcha re-appeared on %s — re-entering verification wait", docket)
                # Instead of aborting, loop back to re-verify. The GUI will emit
                # verification_required with a "captcha" label; the human solves it,
                # then the docket is retried cleanly.
                self._disconnect_cdp_clean()
                # Poll /json/list until the challenge clears and we're on CaseSearch
                port = self._cdp_session.port
                while True:
                    try:
                        data = urllib.request.urlopen(
                            f"http://127.0.0.1:{port}/json/list", timeout=5.0
                        ).read()
                        tabs = json.loads(data.decode("utf-8"))
                    except Exception:
                        tabs = []
                    if tabs:
                        tab = tabs[0]
                        for t in tabs:
                            if "nyscef" in t.get("url", "").lower() and "casesearch" in t.get("url", "").lower():
                                tab = t
                                break
                        title = tab.get("title", "")
                        url_val = tab.get("url", "")
                        # Stop waiting when challenge is gone AND we're on a CaseSearch page
                        if (
                            "just a moment" not in title.casefold()
                            and "challenges.cloudflare.com" not in url_val.casefold()
                            and "nyscef" in url_val.casefold()
                        ):
                            break
                    time.sleep(3)
                # -------------------------------------------------------
                page = self._reattach_cdp()
                time.sleep(3.0)
                if not self._has_visible_case_search_form(page):
                    logger.warning("Case Search form not visible after re-verification; waiting longer...")
                    page.wait_for_timeout(2000)
                verification_attempted = False
                post_submit_verification = False
                # Fall through to the match loop below; do NOT raise
                continue

            if post_submit_verification and time.monotonic() >= deadline:
                raise HumanVerificationRequired(
                    "NYSCEF cleared hCaptcha but no case result was confirmed; "
                    "stopping without resubmitting the docket."
                )
            if not post_submit_verification and time.monotonic() >= deadline:
                return False

            # Emit verification_required signal so GUI updates to "Waiting for captcha"
            if self.on_verification_started is not None:
                self.on_verification_started("hCaptcha" if kind == "hcaptcha" else "Cloudflare verification")

            verification_attempted = True
            post_submit_verification = True
            logger.info("Waiting for %s verification on %s...", kind, docket)

            # ----- Manual verification flow (no CDP polling) -----
            # 1. Disconnect Playwright CDP cleanly so the browser stays alive
            #    on the CDP port but is no longer driven by this adapter.
            #    This prevents the Turnstile loop that occurs when Playwright
            #    stays attached and keeps polling the page.
            self._disconnect_cdp_clean()

            # 2. Poll /json/list to wait for the user to complete the challenge
            #    in the visible Chrome window. The tab's URL/title will transition
            #    from "Just a moment…" to the CaseSearch page.
            port = self._cdp_session.port
            while True:
                try:
                    data = urllib.request.urlopen(
                        f"http://127.0.0.1:{port}/json/list", timeout=5.0
                    ).read()
                    tabs = json.loads(data.decode("utf-8"))
                except Exception:
                    tabs = []

                if tabs:
                    # Find the CaseSearch tab (or use the first tab)
                    tab = tabs[0]
                    for t in tabs:
                        if "nyscef" in t.get("url", "").lower() and "casesearch" in t.get("url", "").lower():
                            tab = t
                            break

                    title = tab.get("title", "")
                    url_val = tab.get("url", "")
                    if self.on_log is not None:
                        kind_label = "Cloudflare verification" if (
                            "challenges.cloudflare.com" in url_val.casefold()
                            or "just a moment" in title.casefold()
                        ) else "hCaptcha"
                        self.on_log(
                            f"Waiting for {kind_label} — "
                            f"tab title: {title!r}, url: {url_val}"
                        )

                    # Stop waiting when the challenge is gone and we're back on CaseSearch
                    # Detect challenge type for proper labeling
                    is_cloudflare = (
                        "challenges.cloudflare.com" in url_val.casefold()
                        or "just a moment" in title.casefold()
                    )
                    is_hcaptcha = "captcha" in title.casefold()
                    if not is_cloudflare and not is_hcaptcha and "nyscef" in url_val.casefold():
                        break
                time.sleep(3)
            # -------------------------------------------------------

            # Emit verification_cleared signal so GUI updates back to "Scanning"
            if self.on_verification_cleared is not None:
                self.on_verification_cleared("hCaptcha" if kind == "hcaptcha" else "Cloudflare verification")

            # 3. Re-attach CDP to the now-cleared tab and get the NEW page object
            logger.info("Verification completed — reattaching for fresh page object...")
            page = self._reattach_cdp()
            deadline = time.monotonic() + grace_ms / 1000

    def case_caption(self) -> str:
        """Read a configured caption or discover a case-caption heading."""
        check_verified_selectors(self.config, "nyscef", required_keys=("caption",))
        self._nyscef_selectors()
        page = self._require_page()
        selector = self._nyscef_selector("caption")
        candidates = page.locator(selector)
        excluded = {"case search", "case details", "case information", "documents"}
        for candidate in candidates.all():
            text = (candidate.inner_text() or "").strip()
            if text and text.casefold() not in excluded:
                return text
        return ""

    def brief_documents(self) -> list[tuple[str, Any]]:
        """Discover brief-titled document links on the open NYSCEF case page."""
        check_verified_selectors(
            self.config, "nyscef", required_keys=("document_link",)
        )
        self._nyscef_selectors()
        page = self._require_page()
        match_cfg = self.config.get("brief_match", {})
        include_any = match_cfg.get("include_any")
        exclude_any = match_cfg.get("exclude_any")
        target_any = match_cfg.get("target_any")

        doc_links = page.locator(self._nyscef_selector("document_link"))
        count = doc_links.count()
        matched: list[tuple[str, Any]] = []
        for idx in range(count):
            loc = doc_links.nth(idx)
            title = (loc.inner_text() or "").strip()
            if is_deleted_title(title):
                continue

            # Apply strict NY document classification BEFORE clicking/downloading
            # This filters out non-target documents (exclusions) and ensures only
            # target documents (briefs, motions, petitions) are downloaded
            # Use ny_classify_document() directly — it already enforces all strict
            # exclusions and target rules, so we don't need the legacy is_brief_title() gate
            classification = ny_classify_document(title)
            if classification is None:
                logger.info(f"NY document skipped by classifier: {title}")
                continue

            # Document passed classification — log the matched target and add to matched list
            logger.info(f"NY document matched target '{classification}': {title}")
            matched.append((title, loc))
        return matched

    _IN_PAGE_FETCH_JS = """
    async (url) => {
        const resp = await fetch(url, { credentials: "include" });
        if (!resp.ok) {
            return { ok: false, status: resp.status, contentType: "" };
        }
        const buf = await resp.arrayBuffer();
        let binary = "";
        const bytes = new Uint8Array(buf);
        const chunk = 0x8000;
        for (let i = 0; i < bytes.length; i += chunk) {
            binary += String.fromCharCode.apply(
                null, bytes.subarray(i, i + chunk)
            );
        }
        return {
            ok: true,
            status: resp.status,
            contentType: resp.headers.get("content-type") || "",
            contentDisposition: resp.headers.get("content-disposition") || "",
            base64: btoa(binary),
        };
    }
    """

    def download(self, locator: Any, title: str = "") -> InlinePdf:
        """Fetch a document's PDF bytes via in-page fetch() — no click, no popup.

        NYSCEF rejects `context.request.get()` with HTTP 403 (the request
        leaves the Chrome renderer, losing its TLS fingerprint, Referer, and
        Sec-Fetch-* headers). The primary path runs fetch(url,
        {credentials:"include"}) inside the open case page via page.evaluate,
        so the request carries the browser's real TLS stack, cookies, and
        headers. If in-page fetch is blocked (CORS, non-PDF, no body), the
        fallback clicks the link and captures a native Playwright download via
        expect_download(), saving through download.save_as() so no bare UUID
        temp file remains. Filename: Content-Disposition (never renamed), with
        a <CASE_NUMBER>_<DOC_TITLE>.pdf fallback.
        """
        self._nyscef_selectors()
        page = self._require_page()

        if self._has_visible_captcha(page):
            raise HumanVerificationRequired(
                "hCaptcha appeared on the case page before the document could be fetched."
            )

        href = locator.get_attribute("href")
        if not href:
            raise PlaywrightError(
                "The NYSCEF document link has no href to fetch."
            )
        url = urljoin(page.url, href)

        data, disposition = self._fetch_pdf_in_page(page, url)
        native_filename = ""
        if data is None:
            data, native_filename = self._fetch_pdf_via_click(page, locator, url)
        if not data.startswith(b"%PDF"):
            raise PlaywrightError(
                f"NYSCEF document fetch did not return a PDF for {url}."
            )

        if native_filename and self._is_server_given_name_usable(native_filename):
            # Native download path: suggested_filename IS the server's
            # filename — keep it verbatim (never renamed).
            filename = store_sanitize_filename(native_filename)
        else:
            filename = self._filename_from_disposition(disposition, url)
            if not filename or filename == "document.pdf" or not self._is_server_given_name_usable(filename):
                # No Content-Disposition and no usable URL basename: fall back
                # to <CASE_NUMBER>_<DOC_TITLE>.pdf (Task C).
                # Also fall back if the disposition filename is a UUID or generic
                # that should not be kept as-is (cf. native path at line 1144).
                docket = self._current_docket or "UNKNOWN_CASE"
                doc_title = title or "document"
                filename = store_sanitize_filename(f"{docket}_{doc_title}.pdf")
        return InlinePdf(data=data, suggested_filename=filename)

    def _fetch_pdf_in_page(
        self, page: Any, url: str
    ) -> tuple[bytes | None, str]:
        """Primary: in-page fetch() with the browser's own TLS/session.

        Returns (data, content_disposition) on success, or (None, "") when the
        fetch was rejected (HTTP error) so the caller can try the click
        fallback. A thrown fetch (CORS, network) is also treated as a
        fallback trigger.
        """
        try:
            payload = page.evaluate(self._IN_PAGE_FETCH_JS, url)
        except PlaywrightError as exc:
            logger.warning("In-page fetch failed for %s — %s", url, exc)
            return None, ""
        if not isinstance(payload, dict) or not payload.get("ok"):
            status = payload.get("status") if isinstance(payload, dict) else "?"
            logger.warning(
                "In-page fetch returned HTTP %s for %s — trying native download.",
                status,
                url,
            )
            return None, ""
        import base64 as _base64

        try:
            data = _base64.b64decode(payload.get("base64") or "")
        except (ValueError, binascii.Error) as exc:
            logger.warning(
                "In-page fetch produced undecodable base64 for %s — %s",
                url,
                exc,
            )
            return None, ""
        disposition = str(payload.get("contentDisposition") or "")
        return data, disposition

    def _fetch_pdf_via_click(
        self, page: Any, locator: Any, url: str
    ) -> tuple[bytes, str]:
        """Fallback: click the link and capture a native Chrome download via CDP.

        Uses Browser.downloadWillBegin / Browser.downloadProgress with
        behavior="allow" so Chrome downloads directly to disk with no temp
        UUID copies and no inline PDF viewer tab.
        """
        target_dir = Path(ny_download_dir())
        target_dir.mkdir(parents=True, exist_ok=True)
        download_dir = str(target_dir)

        cdp_session = getattr(self, "_cdp_session", None)
        cdp: Any = getattr(cdp_session, "_browser_cdp", None)
        owns_cdp = False
        if (
            cdp is None
            and self._context is not None
            and self._context.browser is not None
        ):
            cdp = self._context.browser.new_browser_cdp_session()
            owns_cdp = True
        if cdp is None:
            raise RuntimeError(
                "No active CDP browser session is available for native downloads."
            )

        cdp.send(
            "Browser.setDownloadBehavior",
            {
                "behavior": "allow",
                "downloadPath": download_dir,
                "eventsEnabled": True,
            },
        )

        state: dict[str, Any] = {
            "guid": None,
            "suggested": "",
            "file_path": "",
            "status": "pending",
        }

        def on_will_begin(msg: Any) -> None:
            if state["guid"] is None:
                state["guid"] = msg.get("guid")
                state["suggested"] = msg.get("suggestedFilename") or ""

        def on_progress(msg: Any) -> None:
            if state["guid"] is None or msg.get("guid") != state["guid"]:
                return
            dl_state = msg.get("state", "")
            if dl_state == "completed":
                state["status"] = "completed"
                state["file_path"] = msg.get("filePath") or ""
            elif dl_state == "canceled":
                state["status"] = "canceled"

        cdp.on("Browser.downloadWillBegin", on_will_begin)
        cdp.on("Browser.downloadProgress", on_progress)

        try:
            started_at = time.time()
            existing_files = {p.resolve() for p in target_dir.iterdir()}
            deadline = time.monotonic() + 60.0

            try:
                locator.click()
            except PlaywrightError:
                page.evaluate("url => { window.location.href = url; }", url)

            while time.monotonic() < deadline:
                if state["status"] in ("completed", "canceled"):
                    break
                page.wait_for_timeout(100)

            if state["status"] == "canceled":
                raise PlaywrightError(
                    f"NYSCEF native download was canceled for {url}."
                )
            if state["status"] != "completed":
                raise PlaywrightError(
                    f"NYSCEF native download timed out for {url}."
                )

            downloaded_path: Path | None = None
            if state["file_path"]:
                candidate = Path(state["file_path"])
                if candidate.is_file():
                    downloaded_path = candidate

            if downloaded_path is None:
                new_files: list[Path] = []
                for entry in target_dir.iterdir():
                    try:
                        if (
                            entry.is_file()
                            and entry.resolve() not in existing_files
                            and not entry.name.lower().endswith(
                                (".crdownload", ".tmp")
                            )
                            and entry.stat().st_mtime >= started_at - 1.0
                        ):
                            new_files.append(entry)
                    except OSError:
                        continue
                if new_files:
                    downloaded_path = max(
                        new_files, key=lambda p: p.stat().st_mtime
                    )

            if downloaded_path is None and state["suggested"]:
                candidate = target_dir / Path(state["suggested"]).name
                if candidate.is_file():
                    downloaded_path = candidate

            if downloaded_path is None or not downloaded_path.is_file():
                raise PlaywrightError(
                    f"NYSCEF native download produced no saved file for {url}."
                )

            data = downloaded_path.read_bytes()
            if not data.startswith(b"%PDF-"):
                try:
                    downloaded_path.unlink(missing_ok=True)
                except OSError:
                    pass
                head = data[:4096].lower()
                if any(
                    marker in head
                    for marker in (
                        b"<html",
                        b"just a moment",
                        b"cloudflare",
                        b"cf-challenge",
                        b"captcha",
                    )
                ):
                    try:
                        page.goto(url, wait_until="domcontentloaded")
                        page.bring_to_front()
                    except Exception:
                        pass
                    raise HumanVerificationRequired(
                        "NYSCEF returned a verification/HTML page instead of a PDF; "
                        "complete verification in the visible browser window."
                    )
                raise PlaywrightError(
                    f"NYSCEF native download did not produce a valid PDF for {url}."
                )

            # Safe COLLISION handling: if Chrome saved "name (1).pdf" next to
            # an existing "name.pdf", read bytes above, delete only the (1)
            # duplicate, and leave the existing original file untouched.
            final_name = downloaded_path.name
            dup_match = re.match(r"^(.*)\s+\((\d+)\)(\.[^.]+)$", final_name)
            if dup_match is not None:
                candidate_original = (
                    downloaded_path.parent
                    / f"{dup_match.group(1)}{dup_match.group(3)}"
                )
                if (
                    candidate_original.is_file()
                    and candidate_original != downloaded_path
                ):
                    try:
                        downloaded_path.unlink(missing_ok=True)
                    except OSError:
                        pass
                    final_name = candidate_original.name

            # Anti-UUID / extensionless guard: return "" so the caller applies
            # its sanitized court .pdf naming rule.
            stem = Path(final_name).stem
            is_uuid = bool(
                re.fullmatch(
                    r"[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-"
                    r"[0-9a-fA-F]{4}-[0-9a-fA-F]{12}",
                    stem,
                )
            )
            if (
                not final_name.lower().endswith(".pdf")
                or is_uuid
                or stem.lower() == "viewdocument"
            ):
                return data, ""

            return data, final_name
        finally:
            try:
                cdp.remove_listener("Browser.downloadWillBegin", on_will_begin)
            except Exception:
                pass
            try:
                cdp.remove_listener("Browser.downloadProgress", on_progress)
            except Exception:
                pass
            if owns_cdp:
                try:
                    cdp.detach()
                except Exception:
                    pass
                
    @staticmethod
    def _filename_from_disposition(disposition: str, url: str) -> str:
        if disposition:
            match = re.search(
                r"filename\*?=(?:UTF-8''|\")?([^\";]+)", disposition
            )
            if match:
                from urllib.parse import unquote

                name = unquote(match.group(1).strip().strip('"')).strip()
                if name:
                    return name
        path = urlsplit(url).path
        name = Path(path).name
        if not name or "." not in name:
            # Query-only URLs like ViewDocument?docIndex=12 carry no filename.
            return ""
        return name

    @staticmethod
    def _is_server_given_name_usable(name: str) -> bool:
        """Return True if `name` looks like a real server-suggested filename.

        NYSCEF's native download path hands Playwright a `suggested_filename`
        that is often a UUID temp file (e.g.
        `24e9e043-ee81-4379-b21f-547dedafeb16.pdf`) or a bare generic name
        such as `document.pdf`. Those are not usable as-is, so the caller
        falls back to `<CASE_NUMBER>_<DOC_TITLE>.pdf`.
        """
        base = name.rsplit(".", 1)[0] if "." in name else name
        if not base:
            return False
        lower = base.lower()
        if lower in {"document", "download", "file", "temp"}:
            return False
        # UUID: 8-4-4-4-12 hex groups (32 hex digits, any case).
        if re.fullmatch(
            r"[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}",
            base,
        ):
            return False
        return True

    def take_screenshot(self, dest_path: Path) -> Path | None:
        """Save a full-page error screenshot if a page is active."""
        if self._page is None:
            return None
        dest_path.parent.mkdir(parents=True, exist_ok=True)
        try:
            self._page.screenshot(path=str(dest_path), full_page=True)
            return dest_path
        except Exception as exc:
            logger.warning("Failed to take screenshot: %s", exc)
            return None


__all__ = [
    "CourtAdapter",
    "InlinePdf",
    "NYAD2Adapter",
    "SelectorNotVerified",
    "get_court_credentials",
]