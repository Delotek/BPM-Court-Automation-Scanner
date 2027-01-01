from __future__ import annotations

import random
import re
import time
from pathlib import Path
from typing import Any, Callable, Dict, List

from bpm_court_autoscan import darke_chrome_profile_dir, sanitize_folder_name
from bpm_court_autoscan.browser_session import CDPBrowserSession
from bpm_court_autoscan.core.bpm_classifier import (
    classify_bpm_with_rule,
    is_target_bpm,
)

DARKE_URL = "http://70.62.18.22/eservices/home.page.2"
DARKE_SEARCH_URL = "http://70.62.18.22/eservices/search.page.3"

# Target docket documents and their naming-convention labels — STRICT
# regex rules with word boundaries, ordered MOST SPECIFIC FIRST; the FIRST
# matching rule wins. Each rule is a tuple of compiled patterns that must
# ALL match the normalized title text. Anything else returns None (SKIP).
TARGET_DOCUMENTS: tuple[tuple[tuple[re.Pattern[str], ...], str], ...] = (
    # -- BRIEFS (most specific → most general) --
    ((re.compile(r"\bREPLY\b"),
     re.compile(r"\b(?:APPELLEES?|RESPONDENTS?|PLAINTIFFS?-APPELLEES?)\b"),
     re.compile(r"\bBRIEF\b")), "AppelleeReplyBrief"),
    ((re.compile(r"\bREPLY\b"), re.compile(r"\bBRIEF\b")), "AppellantReplyBrief"),
    ((re.compile(r"\bAMICUS\b"), re.compile(r"\bBRIEF\b")), "AmicusBrief"),
    ((re.compile(r"\bCROSS[-\s]*APPELLANT\b"), re.compile(r"\bBRIEF\b")),
     "CrossAppellantBrief"),
    ((re.compile(r"\bSUPPLEMENTAL\b"), re.compile(r"\bBRIEF\b")),
     "SupplementalBrief"),
    ((re.compile(r"\bANDERS\b"), re.compile(r"\bBRIEF\b")), "AndersBrief"),
    ((re.compile(r"\bAPPELLANTS?\b"), re.compile(r"\bBRIEF\b")),
     "AppellantBrief"),
    ((re.compile(r"\b(?:APPELLEES?|PLAINTIFFS?-APPELLEES?)\b"),
     re.compile(r"\bBRIEF\b")),
     "AppelleeBrief"),
    # -- PLEADINGS / PETITIONS --
    ((re.compile(r"\bPETITION\s+FOR\s+WRIT\s+OF\s+CERTIORARI\b"),),
     "PetitionForWritOfCertiorari"),
    ((re.compile(r"\bPETITION\s+FOR\s+REVIEW\b"),), "PetitionForReview"),
    # -- MOTIONS --
    ((re.compile(r"\b(?:MOTION|APPLICATION)\s+(?:FOR|TO)\s+RECONSIDER(?:ATION)?\b"),),
     "MotionForReconsideration"),
    ((re.compile(r"\b(?:MOTION|APPLICATION)\s+FOR\s+REHEARING\b"),),
     "MotionForRehearing"),
    ((re.compile(r"\b(?:MOTION|APPLICATION)\s+FOR\s+REVIEW\b"),),
     "MotionForReview"),
    # -- MOTIONS --
    ((re.compile(r"\b(?:MOTION|APPLICATION)\s+FOR\s+REVIEW\b"),),
     "MotionForReview"),
    # -- MOTIONS --
    ((re.compile(r"\b(?:MOTION|APPLICATION)\s+FOR\s+REVIEW\b"),),
     "MotionForReview"),
    # -- MOTIONS --
    ((re.compile(r"\b(?:MOTION|APPLICATION)\s+FOR\s+REVIEW\b"),),
     "MotionForReview"),
    # -- MOTIONS --
    ((re.compile(r"\b(?:MOTION|APPLICATION)\s+FOR\s+REVIEW\b"),),
     "MotionForReview"),
)

# Leading administrative-order prefixes (checked on headline / doc_type
# rather than naive substring match across "headline | doc_type").
_EXCLUDED_DOC_TYPE_PREFIXES: tuple[str, ...] = (
    "ORDER", "SHOW CAUSE", "JUDGMENT", "DECISION", "OPINION",
    "MAGISTRATE", "MANDATE", "NOTICE", "BRIEFING SCHEDULE",
    "SERVICE", "RETURN", "SUMMONS", "RECEIPT", "TRANSCRIPT",
    "RECORD", "DOCKET", "APPEARANCE", "WITHDRAW", "CONTINUANCE",
    "STAY", "SEAL", "COST", "FEE",
)

# Strict court-action Document Type prefixes that always mean the entry
# itself is a court order/decision rather than a party filing.
_STRICT_EXCLUDED_DT_PREFIXES: tuple[str, ...] = (
    "ORDER", "JUDGMENT", "DECISION", "OPINION",
    "MAGISTRATE", "MANDATE", "SHOW CAUSE",
    "MOTION FILED", "FINAL ENTRY", "NOTICE PURSUANT", "CIVIL REFUND",
)

# -- BPM Job Aid negative exclusions ----------------------------------------
# Checked BEFORE any target word is matched: if the title contains any of
# these tokens the entry is skipped, even when it also contains "BRIEF" /
# "PETITION" / "MOTION".
_NEGATIVE_EXCLUSIONS: tuple[tuple[str, re.Pattern[str]], ...] = (
    # Court actions / non-targets
    ("ORDER", re.compile(r"\bORDER\b")),
    ("DECISION", re.compile(r"\bDECISION\b")),
    ("JUDGMENT", re.compile(r"\bJUDGMENT\b")),
    ("OPINION", re.compile(r"\bOPINION\b")),
    ("ENTRY", re.compile(r"\bENTRY\b")),
    ("NOTICE", re.compile(r"\bNOTICE\b")),
    ("CERTIFICATE", re.compile(r"\bCERTIFICATE\b")),
    ("DECLARATION", re.compile(r"\bDECLARATION\b")),
    ("APPENDIX", re.compile(r"\bAPPENDIX\b")),
    ("EXHIBIT", re.compile(r"\bEXHIBIT\b")),
    ("TRANSCRIPT", re.compile(r"\bTRANSCRIPT\b")),
    ("REPORT", re.compile(r"\bREPORT\b")),
    ("REQUEST", re.compile(r"\bREQUEST\b")),
    ("CORRESPONDENCE", re.compile(r"\bCORRESPONDENCE\b")),
    ("ENVELOPE", re.compile(r"\bENVELOPE\b")),
    ("DOCKET STATEMENT", re.compile(r"\bDOCKET\s+STATEMENT\b")),
    ("BRIEFING SCHEDULE", re.compile(r"\bBRIEFING\s+SCHEDULE\b")),
    ("TRANSMITTAL", re.compile(r"\bTRANSMITTAL\b")),
    # Wrong motions / pleadings
    ("MOTION TO DISMISS", re.compile(r"\bMOTION\s+TO\s+DISMISS\b")),
    ("MOTION TO WITHDRAW", re.compile(r"\bMOTION\s+TO\s+WITHDRAW\b")),
    ("MOTION TO STRIKE", re.compile(r"\bMOTION\s+TO\s+STRIKE\b")),
    ("MOTION FOR EXTENSION", re.compile(r"\bMOTION\s+FOR\s+EXTENSION\b")),
    ("EXTENSION OF TIME", re.compile(r"\bEXTENSION\s+OF\s+TIME\b")),
    ("EXT TO FILE", re.compile(r"\bEXT\s+TO\s+FILE\b")),
    ("FOR EXT", re.compile(r"\bFOR\s+EXT\b")),
    ("AMENDED MOTION", re.compile(r"\bAMENDED\s+MOTION\b")),
    ("LEAVE TO FILE", re.compile(r"\bLEAVE\s+TO\s+FILE\b")),
    ("LEAVE TO APPEAL", re.compile(r"\bLEAVE\s+TO\s+APPEAL\b")),
    ("TO AMEND", re.compile(r"\bTO\s+AMEND\b")),
    ("TO EXCEED PAGE", re.compile(r"\bTO\s+EXCEED\s+PAGE\b")),
    ("TO CONSOLIDATE", re.compile(r"\bTO\s+CONSOLIDATE\b")),
    ("TO STAY", re.compile(r"\bTO\s+STAY\b")),
    ("COMPLAINT", re.compile(r"\bCOMPLAINT\b")),
    # Responses / oppositions to motions
    ("MEMORANDUM IN OPPOSITION",
     re.compile(r"\bMEMORANDUM\s+IN\s+OPPOSITION\b")),
    ("RESPONSE TO", re.compile(r"\bRESPONSE\s+TO\b")),
    ("OPPOSITION TO", re.compile(r"\bOPPOSITION\s+TO\b")),
    ("OBJECTION TO", re.compile(r"\bOBJECTION\s+TO\b")),
    ("CONTRA", re.compile(r"\bCONTRA\b")),
    # Superseded / stricken / sealed entries
    ("STRICKEN", re.compile(r"\bSTRICKEN\b")),
    ("SEALED", re.compile(r"\bSEALED\b")),
    ("WITHDRAWN", re.compile(r"\bWITHDRAWN\b")),
    ("REJECTED", re.compile(r"\bREJECTED\b")),
    ("DUPLICATE", re.compile(r"\bDUPLICATE\b")),
    ("ORAL ARGUMENT", re.compile(r"\bORAL\s+ARGUMENT\b")),
    ("MOTION FOR ORAL ARGUMENT", re.compile(r"\bMOTION\s+FOR\s+ORAL\s+ARGUMENT\b")),
    ("REQUEST FOR ORAL ARGUMENT", re.compile(r"\bREQUEST\s+FOR\s+ORAL\s+ARGUMENT\b")),
    # Notifications / transmittals
    ("NOTIFICATION", re.compile(r"\bNOTIFICATION\b")),
)

# -- BPM Job Aid negative exclusions ----------------------------------------
# Checked BEFORE any target matching: if the title contains any of
# these tokens the entry is skipped, even when it also contains "BRIEF" /
# "PETITION" / "MOTION".
def _find_negative_exclusion(text: str) -> str | None:
    """Return the first negative-exclusion token found in *text*, else None.

    Uppercase word-boundary matching against ``_NEGATIVE_EXCLUSIONS``.
    The returned token is used for ``[SKIP: excluded 'TOKEN']`` logging.
    """
    t = " ".join((text or "").upper().split())
    if not t:
        return None
    for token, pattern in _NEGATIVE_EXCLUSIONS:
        if pattern.search(t):
            return token
    return None


def _classify_target_document(
    doc_type_line: str, headline: str = ""
) -> str | None:
    """Classify a docket entry using the shared BPM classifier (core).

    Combines Document Type + Headline, delegates to core.bpm_classifier
    with the 'darke' court override for Darke-specific patterns.
    Returns the OHCoa naming-convention label, or None (SKIP).
    """
    # Combine headline and doc_type_line for classification.
    # Headline is more specific, so put it first.
    parts = []
    if headline and headline.strip():
        parts.append(headline.strip())
    if doc_type_line and doc_type_line.strip():
        parts.append(doc_type_line.strip())
    if not parts:
        return None

    combined = " | ".join(parts)

    # HARD PRE-CHECK: exclusions FIRST, before any brief matching.
    # This is a safety net in case core classifier priorities shift.
    # Match on the *start* of the entry (first ~2 lines / 200 chars)
    # to catch JOURNAL ENTRY, DECISION AND ENTRY, ORDER, etc. before
    # they can match "BRIEF OF ..." buried in body text.
    start_text = combined[:200].upper()
    exclusion_patterns = [
        r"^\s*JOURNAL\s+ENTRY",
        r"^\s*DECISION\s+(?:AND\s+)?ENTRY",
        r"^\s*JUDGMENT\s+ENTRY",
        r"^\s*FINAL\s+ENTRY",
        r"^\s*SHOW\s+CAUSE",
        r"^\s*ORDER(?:ED\s+THAT)?",
        r"^\s*EXTENSION\s+OF\s+TIME",
        r"^\s*ADDITIONAL\s+TIME",
        r"^\s*MOTION\s+FOR\s+EXTENSION",
        # MOTION TO WITHDRAW and motion ... FOR EXTENSION/ADDITIONAL/ENLARGING TIME
        r"^\s*MOTION\s+TO\s+WITHDRAW",
        r"^\s*MOTION.*FOR\s+EXTENSION\s+OF\s+TIME",
        r"^\s*MOTION.*ADDITIONAL\s+TIME",
        r"^\s*MOTION.*(?:ENLARGING|ENLGARGING)\s+TIME",
        # Generic MOTION at start (with negative lookahead for protected motions)
        r"^\s*MOTION(?!.*(?:FOR\s+(?:REHEARING|REVIEW|RECONSIDER(?:ATION)?)|TO\s+RECONSIDER(?:ATION)?|RELIEF\s+FROM\s+FINAL\s+ORDER))",
        r"^\s*AFFIDAVIT",
        r"^\s*OPINION",
        r"^\s*TRANSCRIPT",
        r"^\s*PRAECIPE",
        r"^\s*NOTIFICATION",
    ]
    for pat in exclusion_patterns:
        if re.search(pat, start_text, re.IGNORECASE):
            return None  # Skip immediately

    # Fast path: use core classifier as yes/no gate.
    if not is_target_bpm(combined, court_key="darke"):
        return None

    # Get specific rule label for naming convention.
    category, rule_label, _ = classify_bpm_with_rule(combined, court_key="darke")
    if category != "briefs":
        # For non-briefs (pleadings, motions), return None to skip --
        # Darke only downloads briefs per naming convention.
        return None

    # Map core rule labels to Darke's OHCoa filename labels.
    label_map = {
        "AppellantBrief": "AppellantBrief",
        "AppelleeBrief": "AppelleeBrief",
        "AppellantReplyBrief": "AppellantReplyBrief",
        "AppelleeReplyBrief": "AppelleeReplyBrief",
        "MeritsBrief": "AppellantBrief",   # Merits brief = appellant brief
        "GenericBrief": "AppellantBrief",  # Default fallback
        "CrossAppellantBrief": "CrossAppellantBrief",
        "SupplementalBrief": "SupplementalBrief",
        "AmicusBrief": "AmicusBrief",
        "AndersBrief": "AndersBrief",
    }
    return label_map.get(rule_label, "AppellantBrief")



def normalize_case_number(raw_case_no: str, fallback_year: str = "") -> str:
    """Normalize Darke County case numbers to CourtVIEW search format.

    Handles three formats:
    - Bare digits only (no year prefix): ``1578`` + year ``2002`` -> ``02CA01578``
    - Year + ``CA`` without 5-digit padding: ``02CA1584`` -> ``02CA01584``
    - Full dashed formats (newer years): ``2026-CA-2`` -> ``26CA00002``

    Returns the normalized case number, or the raw input if no pattern matches.
    ``fallback_year`` is used when no year prefix is present (e.g., from the
    row's ``Posted`` column or the selected ``Year`` filter).
    """
    raw = (raw_case_no or "").strip().upper()
    if not raw:
        return ""

    # Format 3: Dashed, 4-digit year (2026-CA-2) or 2-digit year (02-CA-1573)
    m = re.match(r"^(\d{2}|\d{4})\s*-\s*CA\s*-\s*(\d+)$", raw)
    if m:
        raw_year, num = m.group(1), m.group(2)
        yy = raw_year if len(raw_year) == 2 else raw_year[-2:]
        return f"{yy}CA{int(num):05d}"

    # Format 2: Year + CA without padding (02CA1584)
    m = re.match(r"^(\d{2})CA(\d+)$", raw)
    if m:
        yy, num = m.group(1), m.group(2)
        return f"{yy}CA{int(num):05d}"

    # Format 1: Bare digits (1578) — need fallback_year
    if raw.isdigit():
        if not fallback_year:
            return raw  # Can't normalize without year
        # Extract 2-digit year from fallback (e.g., "2002" -> "02")
        m = re.search(r"\b(19|20)(\d{2})\b", fallback_year)
        if m:
            yy = m.group(2)
            return f"{yy}CA{int(raw):05d}"

    # Already normalized (26CA00005)
    m = re.match(r"^(\d{2})CA(\d{5})$", raw)
    if m:
        return raw

    return raw


def _ohcoa_filename(case_number: str, doc_label: str) -> str:
    """Build the Job Aid filename ``OHCoa_{case_number}_{DocType}.pdf``.

    Uses the ORIGINAL/display case number (e.g. ``2026-CA-2``), not the
    CourtVIEW padded search string (``26CA00002``).

    ``("2026-CA-2", "AppellantBrief")`` -> ``OHCoa_2026-CA-2_AppellantBrief.pdf``
    """
    case_part = re.sub(r"[^0-9A-Za-z-]", "", str(case_number or ""))
    doc = re.sub(r"[^0-9A-Za-z]", "", str(doc_label or ""))
    return f"OHCoa_{case_part}_{doc}.pdf"


def _interruptible_sleep(seconds: float, stop: Callable[[], bool] | None) -> bool:
    """Sleep in small chunks so a Stop click / worker interrupt is honored.

    Returns True when the full delay elapsed, False when ``stop()`` reported
    a stop request early (the caller should then exit its loop). Never logs —
    pacing is deliberately silent.
    """
    remaining = max(0.0, float(seconds))
    while remaining > 0:
        try:
            if stop is not None and stop():
                return False
        except Exception:  # noqa: BLE001 - a broken stop callback must not hang the run
            pass
        chunk = min(0.25, remaining)
        time.sleep(chunk)
        remaining -= chunk
    return True


def _extract_year_from_posted(posted_date: str) -> str:
    """Extract a 4-digit year from a Posted Date string (e.g., "1/15/2002" -> "2002".

    Returns "" if no valid 4-digit year is found.
    """
    if not posted_date:
        return ""
    m = re.search(r"\b(19|20)\d{2}\b", posted_date)
    return m.group(0) if m else ""


def _allow_insecure_content_for_courtview(profile_dir: Path) -> None:
    """Allow insecure content for CourtVIEW via the profile's Preferences JSON.

    Darke County CourtVIEW is plain HTTP (http://70.62.18.22), so Chrome would
    otherwise block its PDFs with "Insecure download blocked". The
    ``--unsafely-treat-insecure-origin-as-secure`` CLI flag fixes that but
    makes Chrome show the "unsupported command-line flag" banner, so instead
    this merges the per-site exceptions into ``Default/Preferences`` before
    launch (same clean pattern as the PDF preferences in browser_session):

      profile.content_settings.exceptions.mixed_script["http://70.62.18.22:80,*"]
      profile.content_settings.exceptions.insecure_content["http://70.62.18.22:80,*"]
      profile.content_settings.exceptions.insecure_content["http://70.62.18.22,*"]
      profile.content_settings.exceptions.popups["http://70.62.18.22:80,*"]
      profile.content_settings.exceptions.popups["http://70.62.18.22,*"]
        -> {"setting": 1}  (Allow)

    Skipped when a Chrome instance is already running on this profile —
    editing a live profile's Preferences would be clobbered by Chrome on
    exit; the settings simply apply on the next fresh launch.
    """
    import json
    import os

    from bpm_court_autoscan.browser_session import (
        chromium_cdp_version,
        read_persisted_cdp_port,
    )

    # A running browser on this profile? Then leave Preferences alone.
    port = read_persisted_cdp_port(profile_dir) or 9222
    if chromium_cdp_version(port):
        return

    prefs_path = profile_dir / "Default" / "Preferences"
    prefs_path.parent.mkdir(parents=True, exist_ok=True)

    existing: dict[str, Any] = {}
    if prefs_path.is_file():
        try:
            with open(prefs_path, "r", encoding="utf-8") as f:
                existing = json.load(f)
        except (json.JSONDecodeError, OSError):
            existing = {}

    allow = {"setting": 1}
    profile = existing.setdefault("profile", {})
    settings = profile.setdefault("content_settings", {})
    exceptions = settings.setdefault("exceptions", {})
    mixed = exceptions.setdefault("mixed_script", {})
    mixed.setdefault("http://70.62.18.22:80,*", allow)
    mixed.setdefault("http://70.62.18.22,*", allow)
    insecure = exceptions.setdefault("insecure_content", {})
    insecure.setdefault("http://70.62.18.22:80,*", allow)
    insecure.setdefault("http://70.62.18.22,*", allow)
    popups = exceptions.setdefault("popups", {})
    popups.setdefault("http://70.62.18.22:80,*", allow)
    popups.setdefault("http://70.62.18.22,*", allow)

    tmp_path = prefs_path.with_suffix(".tmp")
    try:
        with open(tmp_path, "w", encoding="utf-8") as f:
            json.dump(existing, f, ensure_ascii=False, indent=2)
            f.flush()
            os.fsync(f.fileno())
        os.replace(tmp_path, prefs_path)
    except OSError:
        tmp_path.unlink(missing_ok=True)
        raise


def _is_visible_click_here(page: Any) -> bool:
    """True if a VISIBLE 'Click Here' link/button is on the page.

    Darke County's "Important Notice about eAccess" disclaimer page asks the
    user to solve a letters-from-image CAPTCHA and then click "Click Here" to
    accept — both are manual user actions, never automated.
    """
    try:
        return bool(page.evaluate(
            """() => {
                const els = document.querySelectorAll(
                    "a, button, input[type='button'], input[type='submit']"
                );
                for (const el of els) {
                    const t = ((el.innerText || el.value || "") + "")
                        .trim().toLowerCase();
                    if (t !== "click here") continue;
                    const r = el.getBoundingClientRect();
                    if (r.width > 4 && r.height > 4 &&
                        r.bottom > 0 && r.right > 0 &&
                        r.top < innerHeight && r.left < innerWidth) {
                        return true;
                    }
                }
                return false;
            }"""
        ))
    except Exception:  # noqa: BLE001 - page may be mid-navigation
        return False


def _is_captcha_present(page: Any) -> bool:
    """Return True only if a REAL, VISIBLE CAPTCHA challenge is blocking.

    Google embeds a tiny hidden badge/anchor iframe
    (``iframe[src*='recaptcha']`` at badge size) on essentially every page;
    a hidden or badge-only reCAPTCHA iframe is NOT a blocking challenge and
    must never pause the run. Only a visible challenge iframe (e.g.
    ``iframe[title*='recaptcha challenge' i], ``iframe[title*='challenge' i], ``iframe[src*='hcaptcha'], iframe[src*='turnstile']`` or blocking page
    text ("verify you are human" / "unusual traffic" / "checking your
    browser") counts.
    """
    try:
        has_visible_challenge = page.evaluate(
            """() => {
                const frames = document.querySelectorAll(
                    "iframe[title*='recaptcha challenge' i], " +
                    "iframe[title*='challenge' i], " +
                    "iframe[src*='hcaptcha'], iframe[src*='turnstile']"
                );
                for (const f of frames) {
                    const r = f.getBoundingClientRect();
                    if (r.width > 4 && r.height > 4 &&
                        r.bottom > 0 && r.right > 0 &&
                        r.top < innerHeight && r.left < innerWidth) {
                        return true;
                    }
                }
                return false;
            }"""
        )
        if has_visible_challenge:
            return True
        body_text = page.evaluate(
            "() => document.body ? document.body.innerText : ''"
        ).lower()
    except Exception:  # noqa: BLE001 - page may be mid-navigation
        return False
    if (
        "verify you are human" in body_text
        or "unusual traffic" in body_text
        or "checking your browser" in body_text
    ):
        return True
    # Darke County "Important Notice about eAccess" disclaimer + CAPTCHA gate.
    if (
        "important notice about eaccess" in body_text
        or "please enter letters from image" in body_text
        or "to accept the conditions stated above" in body_text
    ):
        return True
    # A visible "Click Here" accept button on the notice page.
    return _is_visible_click_here(page)


def _wait_for_user_gates(
    page: Any,
    on_log: Callable[[str], None],
    should_stop: Callable[[], bool] | None,
) -> bool:
    """Pause indefinitely for CAPTCHA / verification / disclaimer.

    Detects both and logs the exact action needed, polling for the user to
    finish in the real (headed) Google Chrome window. NEVER auto-bypasses
    and never times out — the only early exit is a Stop request (``should_stop()
    `` is True).
    """
    announced: str | None = None

    while True:
        if should_stop is not None and should_stop():
            on_log("User-action wait stopped by user request")
            return False

        # 1. CAPTCHA / eAccess disclaimer (manual only — never auto-bypassed).
        try:
            if _is_captcha_present(page):
                if announced != "captcha":
                    on_log(
                        'Waiting for user - complete CAPTCHA & click '
                        '"Click Here" in Chrome (eAccess notice / '
                        'verification detected; no timeout)'
                    )
                    announced = "captcha"
                time.sleep(0.75)
                continue
        except Exception:  # noqa: BLE001
            pass

        # 2. Check if page is ready (no more gates).
        if announced is not None:
            on_log("Gate cleared - resuming automation...")
        return True


# Chrome interstitial markers for the HTTP-only site warning that surfaces as
# net::ERR_BLOCKED_BY_CLIENT ("This site doesn't support a secure connection").
_HTTP_WARNING_MARKERS = (
    "this site doesn't support a secure connection",
    "this site does not support a secure connection",
    "continue to site",
)


def _goto_past_http_warning(
    page: Any,
    url: str,
    on_log: Callable[[str], None],
    should_stop: Callable[[], bool] | None,
) -> bool:
    """Navigate to *url*, pausing indefinitely on Chrome's HTTP warning page.

    ``page.goto`` can raise ``net::ERR_BLOCKED_BY_CLIENT`` when Chrome shows
    its "This site doesn't support a secure connection" interstitial. That is
    NOT a failure: log the exact manual action once, poll every 0.75s (no
    timeout) until the warning clears, then retry the navigation. The only
    early exit is a Stop request. Returns True once the page loaded.
    """
    announced = False
    while True:
        if should_stop is not None and should_stop():
            on_log("User-action wait stopped by user request")
            return False
        try:
            page.goto(url, wait_until="domcontentloaded", timeout=60000)
            return True
        except Exception as exc:  # noqa: BLE001
            if not announced:
                on_log(
                    'Waiting for user - click "Continue to site" in Chrome '
                    f"(browser blocked the navigation: {str(exc)[:120]})"
                )
                announced = True
            # Wait for the interstitial to disappear before retrying.
            while True:
                if should_stop is not None and should_stop():
                    on_log("User-action wait stopped by user request")
                    return False
                try:
                    body = (
                        page.locator("body").inner_text(timeout=2000) or ""
                    ).lower()
                except Exception:  # noqa: BLE001 - mid-navigation
                    body = ""
                if not any(m in body for m in _HTTP_WARNING_MARKERS):
                    break  # warning gone — retry the navigation
                time.sleep(0.75)
            time.sleep(0.5)


def _unique_target(out: Path, filename: str) -> Path:
    """Return ``out/filename`` if free, else ``stem_2``, ``stem_3``, ...
    
    Distinct filings of the same document type never overwrite each other.
    """
    target = out / filename
    if not target.exists():
        return target
    stem, suffix = target.stem, target.suffix
    n = 2
    while True:
        candidate = out / f"{stem}_{n}{suffix}"
        if not candidate.exists():
            return candidate
        n += 1


def _rename_with_retry(
    src: Path,
    dst: Path,
    attempts: int = 10,
    sleep_s: float = 0.5,
) -> OSError | None:
    """Rename ``src`` to ``dst`` using ``os.replace`` with RESOLVED ABSOLUTE
    paths (falling back to ``shutil.move``), retrying brief Windows file
    locks, and verify the result on disk.

    Returns the final error (or None on success) so callers can log it —
    failures are never silent.
    """
    import os
    import shutil
    src_r = Path(src).resolve()
    dst_r = Path(dst).resolve()
    last_err: OSError | None = None
    for _ in range(attempts):
        try:
            os.replace(str(src_r), str(dst_r))
        except (PermissionError, OSError) as exc:
            # os.replace failed — try shutil.move as a fallback
            try:
                shutil.move(str(src_r), str(dst_r))
            except (PermissionError, OSError) as exc2:
                last_err = exc2
                time.sleep(sleep_s)
                continue
        except Exception as exc:  # noqa: BLE001 - unexpected error
            last_err = exc
            time.sleep(sleep_s)
            continue
        # Verify on disk before trusting the rename.
        if dst_r.exists() and not src_r.exists():
            return None
        last_err = OSError(
            f"post-rename verification failed: dst exists="
            f"{dst_r.exists()}, src exists={src_r.exists()}"
        )
        # The source is gone — retrying the rename cannot help.
        return last_err
    return last_err


def _wait_for_completed_download(
    out: Path,
    before: set[str],
    timeout_s: float = 90.0,
    should_stop: Callable[[], bool] | None = None,
    log: Callable[[str], None] | None = None,
    heartbeat_s: float = 15.0,
) -> Path | None:
    """Wait for a NEW completed PDF in ``out`` (no ``.crdownload`` left).

    Chrome writes ``name.crdownload`` while downloading and renames it to
    the final name when done. Polls until ALL THREE hold:

    1. a new ``.pdf`` (not in ``before``) exists in ``out``;
    2. ZERO ``.crdownload``/``.tmp`` files remain anywhere in ``out``;
    3. the new file's size is identical across two checks 0.5s apart —
       Chrome has completely flushed the bytes (a still-growing size means
       the write is in progress even though the final name already exists).

    Returns the completed Path or None. Blocks (heartbeat-logged every
    ``heartbeat_s``) so slow PDFs are never abandoned mid-write.
    """
    deadline = time.time() + timeout_s
    next_beat = time.time() + heartbeat_s
    while time.time() < deadline:
        if should_stop is not None and should_stop():
            return None
        if log is not None and time.time() >= next_beat:
            next_beat = time.time() + heartbeat_s
            log(f"[DOWNLOAD_WAIT] still waiting for a flushed new PDF "
                f"({int(deadline - time.time())}s of {int(timeout_s)}s left)")
        try:
            current = {p.name: p for p in out.iterdir() if p.is_file()}
        except Exception:  # noqa: BLE001
            current = {}
        partial = [n for n in current if n.endswith((".crdownload", ".tmp"))]
        new_pdfs = [
            n for n in current
            if n not in before and n.lower().endswith(".pdf")
        ]
        if new_pdfs and not partial:
            candidate = current[new_pdfs[-1]]
            try:
                size1 = candidate.stat().st_size
            except OSError:
                time.sleep(0.25)
                continue
            time.sleep(0.5)
            try:
                size2 = candidate.stat().st_size
            except OSError:  # noqa: PERF203 - transient mid-flush
                continue
            if size1 == size2 and size1 > 0:
                return candidate
        time.sleep(0.25)
    return None


def _darke_folder_name(county: str, file_date: str) -> str:
    """{County} {Year} folder name for a Darke case (Montgomery's convention).

    When the File Date carries a 4-digit year (e.g. "3/23/2001") the folder is
    "{County} {Year}"; otherwise it falls back to the bare county name.
    """
    if file_date:
        m = re.search(r"\b(19|20)\d{2}\b", file_date)
        if m:
            return sanitize_folder_name(f"{county} {m.group(0)}")
    return sanitize_folder_name(county)


# --------------------------------------------------------------------------
# Page-1 OCR Cover-Page Verification
# --------------------------------------------------------------------------

def _extract_brief_title_from_cover(cover_text: str) -> str:
    """Extract the brief title line(s) from cover page text.

    Cover pages typically have:
    - Caption lines (party names, case numbers, attorney info) - IGNORE
    - Brief title line (e.g., "BRIEF OF PLAINTIFF-APPELLEE, STATE OF OHIO") - KEEP
    - Sometimes the title wraps to the next line

    Strategy: Find the first line containing "BRIEF" (case-insensitive) and
    include the next line if it looks like a continuation (short, no period).
    """
    import re
    lines = [line.strip() for line in cover_text.splitlines() if line.strip()]

    for i, line in enumerate(lines):
        if re.search(r"\bBRIEF\b", line, re.IGNORECASE):
            # Found a brief title line - include it and possibly the next line
            title_parts = [line]
            # Check next line for continuation (short, no period, no case number pattern)
            if i + 1 < len(lines):
                next_line = lines[i + 1]
                if len(next_line) < 80 and not re.search(r"\b(?:CASE|NO\.?|VS|V\.)\b", next_line, re.IGNORECASE):
                    if not next_line.endswith("."):
                        title_parts.append(next_line)
            return " ".join(title_parts)

    # Fallback: return first 500 chars if no BRIEF line found
    return cover_text[:500]


def _verify_brief_label_with_ocr(
    pdf_path: Path,
    docket_label: str,
    log: Callable[[str], None],
) -> str | None:
    """Verify/override brief label using OCR on page 1 of the downloaded PDF.

    Only runs for brief labels (AppellantBrief, AppelleeBrief, AppellantReplyBrief,
    AppelleeReplyBrief, ReplyBrief, etc.). Returns a corrected label if the cover
    page clearly indicates a more specific or contradictory brief type, otherwise
    returns None to keep the docket-based label.

    Strategy:
    - Try ``page.get_text()`` first (fast, works for text-based PDFs).
    - If extracted text < 50 chars, render top 65% of page 1 at 200 DPI as
      grayscale and run Tesseract OCR (--psm 6 = single uniform block).
    - Extract the brief title line from the cover text (ignoring caption/attorney lines).
    - Delegate to ``classify_bpm_with_rule(title_text, court_key="darke")`` as the
      single source of truth for classification.
    - If the core classifier returns a brief category with a more specific or
      contradictory rule_label, return that for renaming.
    - Auto-locates ``tesseract.exe`` on Windows if not on PATH.
    - Any failure (missing deps, Tesseract not found, OCR error) logs **one**
      warning and returns None (no crash in production).
    """
    # Only verify brief types that benefit from cover-page confirmation
    brief_labels = {
        "AppellantBrief",
        "AppelleeBrief",
        "AppellantReplyBrief",
        "AppelleeReplyBrief",
        "ReplyBrief",
        "CrossAppellantBrief",
        "SupplementalBrief",
        "AmicusBrief",
        "AndersBrief",
        "MeritsBrief",
        "GenericBrief",
    }
    if docket_label not in brief_labels:
        return None

    # Lazy imports with graceful fallback
    try:
        import pymupdf as fitz
    except Exception as exc:  # noqa: BLE001
        log(f"[OCR VERIFY] pymupdf not available: {exc}")
        return None

    try:
        import pytesseract
        from PIL import Image
    except Exception as exc:  # noqa: BLE001
        log(f"[OCR VERIFY] pytesseract/Pillow not available: {exc}")
        return None

    # Auto-set tesseract_cmd on Windows if not on PATH
    import shutil
    if not shutil.which("tesseract"):
        win_path = r"C:\Program Files\Tesseract-OCR\tesseract.exe"
        if Path(win_path).is_file():
            pytesseract.pytesseract.tesseract_cmd = win_path
        else:
            log("[OCR VERIFY] Tesseract not found on PATH or at default Windows location")
            return None

    try:
        doc = fitz.open(pdf_path)
        if doc.page_count == 0:
            log(f"[OCR VERIFY] {pdf_path.name}: empty PDF")
            return None
        page = doc[0]

        # 1. Try native text extraction first (fast, accurate for text PDFs)
        native_text = page.get_text() or ""
        if len(native_text.strip()) >= 50:
            cover_text = native_text.strip()
        else:
            # 2. Fallback: OCR the top 65% of page 1 at 200 DPI grayscale
            clip = fitz.Rect(0, 0, page.rect.width, page.rect.height * 0.65)
            pix = page.get_pixmap(dpi=200, clip=clip, colorspace=fitz.csGRAY)
            img = Image.frombytes("L", [pix.width, pix.height], pix.samples)
            cover_text = pytesseract.image_to_string(img, config="--psm 6")
        doc.close()

        if not cover_text or len(cover_text.strip()) < 10:
            return None

        # Extract the brief title line(s) - ignore caption/attorney/case number lines
        title_text = _extract_brief_title_from_cover(cover_text)

        # Delegate to core classifier as single source of truth
        from bpm_court_autoscan.core.bpm_classifier import classify_bpm_with_rule
        category, rule_label, normalized = classify_bpm_with_rule(title_text, court_key="darke")

        # Only act on brief classifications
        if category != "briefs":
            log(f"[OCR VERIFY] {pdf_path.name}: cover page classified as '{category}' ({rule_label}), not a brief - keeping docket label")
            return None

        # Map core rule labels to Darke's OHCoa filename labels (same as _classify_target_document)
        label_map = {
            "AppellantBrief": "AppellantBrief",
            "AppelleeBrief": "AppelleeBrief",
            "AppellantReplyBrief": "AppellantReplyBrief",
            "AppelleeReplyBrief": "AppelleeReplyBrief",
            "MeritsBrief": "AppellantBrief",   # Merits brief = appellant brief
            "GenericBrief": "AppellantBrief",  # Default fallback
            "CrossAppellantBrief": "CrossAppellantBrief",
            "SupplementalBrief": "SupplementalBrief",
            "AmicusBrief": "AmicusBrief",
            "AndersBrief": "AndersBrief",
            "ReplyBrief": "AppellantReplyBrief",  # Generic reply -> assume appellant
        }
        ocr_label = label_map.get(rule_label, rule_label)

        # Only rename if OCR found a different/more specific label
        if ocr_label != docket_label:
            log(f"[OCR VERIFY] {pdf_path.name}: docket='{docket_label}' vs cover='{ocr_label}' (rule={rule_label}, title='{title_text[:80]}')")
            return ocr_label

        log(f"[OCR VERIFY] {pdf_path.name}: cover page confirms '{docket_label}' (rule={rule_label})")
        return None

    except Exception as exc:  # noqa: BLE001
        log(f"[OCR VERIFY] {pdf_path.name}: OCR failed ({exc})")
        return None


def download_darke_briefs(
    cases: List[Dict[str, Any]],
    output_dir: str,
    county: str = "Darke",
    year: str = "",
    headless: bool = False,
    on_progress: Callable[[int, int, str], None] | None = None,
    on_log: Callable[[str], None] | None = None,
    should_stop: Callable[[], bool] | None = None,
    on_case_result: Callable[[Dict[str, Any]], None] | None = None,
) -> Dict[str, List]:
    """Download Darke County target documents via real headed Chrome.

    Each ``cases`` entry carries ``county``, ``case_no``, ``case_caption``,
    ``case_format`` keys. Non-Darke rows are skipped. Documents are
    saved as ``OHCoa_{case_num}_{doc_label}.pdf``; Chrome saves them into
    ``output_dir`` so they appear in ``chrome://downloads``, then each
    completed file is renamed to the convention. Existing files are never
    overwritten.

    ``on_case_result(result_dict)`` fires for EVERY scanned case — even when
    no target document was found, none was downloaded, or the case failed —
    via a per-case ``try/finally`` so nothing is silently dropped.

    Returns ``{"downloaded": [...], "skipped": [...], "failed": [...,
    "cases": [...]}``.
    """
    log = on_log or (lambda msg: None)
    progress = on_progress or (lambda idx, total, msg: None)
    stop = should_stop or (lambda: False)
    emit_case = on_case_result

    base_out = Path(output_dir).resolve()
    log(f"Base output folder (resolved): {base_out}")
    base_out.mkdir(parents=True, exist_ok=True)

    downloaded: List[Dict[str, str]] = []
    skipped: List[Dict[str, str]] = []
    failed: List[Dict[str, str]] = []
    case_results: List[Dict[str, Any]] = []

    darke = [
        c for c in cases if "darke" in str(c.get("county", "")).lower()
    ]
    total = len(darke)
    if total == 0:
        log("No Darke County rows to download.")
        return {
            "downloaded": downloaded,
            "skipped": skipped,
            "failed": failed,
            "cases": case_results,
        }

    # Allow insecure content for the plain-HTTP CourtVIEW site via the
    # profile's Preferences JSON (no CLI flag, so Chrome shows no
    # "unsupported command-line flag" banner). Applied before launch; only
    # takes effect on a fresh launch.
    _allow_insecure_content_for_courtview(darke_chrome_profile_dir())
    session = CDPBrowserSession(
        channel="chrome",
        profile_dir=darke_chrome_profile_dir(),
        headless=False,  # Real headed Chrome so the user can solve CAPTCHAs.
        on_log=log,
    )
    download_cdp = None  # keep-alive for the CDP download-behavior session
    try:
        log(f"Launching Google Chrome (profile: {darke_chrome_profile_dir()})...")
        try:
            context = session.open()
        except Exception as exc:  # noqa: BLE001
            log(f"Failed to launch Google Chrome: {exc}")
            raise
        log("Google Chrome window opened.")

        # Reuse an existing page from the CDP context instead of blindly
        # opening a new one — Chrome can start with an empty "New Tab" plus
        # the CourtVIEW tab, and a new_page() leaves the extra tab behind.
        page = context.pages[0] if context.pages else context.new_page()

        # Add a small delay to allow browser initialization and avoid client-side blocks
        time.sleep(1.0)

        # Navigate to the Darke County CourtVIEW URL.
        # Use DARKE_URL (no hardcoded jsessionid) and let CourtVIEW issue a fresh session.
        # Chrome's "This site doesn't support a secure connection" interstitial
        # (net::ERR_BLOCKED_BY_CLIENT) is a MANUAL gate, not a failure: pause
        # for "Continue to site" and retry instead of erroring the run.
        if not _goto_past_http_warning(page, DARKE_URL, log, stop):
            log("Stopped while waiting for the Chrome 'Continue to site' gate.")
            session.disconnect()
            return {
                "downloaded": [],
                "skipped": [],
                "failed": [{"case_no": "", "reason": "user_gate_not_cleared"}],
                "cases": [],
            }
        log(f"Navigated to Darke County CourtVIEW: {DARKE_URL}")

        # Wait for any CAPTCHA/disclaimer gate on the home page.
        # User must complete this manually in the headed Chrome window.
        log("Waiting for home-page disclaimer/CAPTCHA gate (please complete in Chrome)...")
        if not _wait_for_user_gates(page, log, stop):
            log("User did not clear the home-page gate - aborting.")
            session.disconnect()
            return {
                "downloaded": [],
                "skipped": [],
                "failed": [{"case_no": "", "reason": "user_gate_not_cleared"}],
                "cases": [],
            }
        log("Home-page gate cleared - proceeding with case downloads.")

        # Initially point Chrome at the base directory; it will be reconfigured
        # per-case when the year folder is determined from the case number.
        # from the _configure_download_behavior import in montgomery_download
        from bpm_court_autoscan.courts.Ohio.county.montgomery_download import (
            _configure_download_behavior,
            _install_popup_interceptor,
        )
        download_cdp = _configure_download_behavior(session, base_out, log)
        # CourtVIEW Image links run window.open(...)/target="_blank". Collapsing
        # every popup into the single working tab keeps the download flow in ONE
        # tab (same pattern as Montgomery), so a popup can never close the tab
        # the next click targets.
        _install_popup_interceptor(context, page, log)
        current_out = base_out  # Current case's target output directory
        current_year_folder = ""  # Current case's {County} {Year} folder name

        for idx, case in enumerate(darke):
            if stop():
                log("Download stopped by user request")
                break

            # Gentle, randomized pacing BETWEEN case searches.
            if idx > 0 and not _interruptible_sleep(
                random.uniform(2.0, 3.5), stop
            ):
                log("Download stopped by user request")
                break

            case_no = str(case.get("case_no", "")).strip()
            case_format = str(case.get("case_format", "")).strip()
            caption = str(case.get("case_caption", "")).strip()
            county = str(case.get("county", "")).strip()
            posted_date = str(case.get("posted_date", "")).strip()

            # Per-case tracking for the always-emitted result dict.
            file_date = ""
            doc_names: List[str] = []
            status = "failed"
            fail_reason = ""
            case_message = ""  # UI-facing status message (e.g. "No BPM Documents Found")
            search_query = ""
            case_input = None  # Initialize to avoid UnboundLocalError

            try:
                # Normalize the case number for CourtVIEW search.
                fallback_year = year or _extract_year_from_posted(posted_date)
                search_query = normalize_case_number(case_no, fallback_year)
                if not search_query:
                    status = "skipped"
                    log(f"Case {case_no or '(no number)'}: invalid case number - skipped")
                    skipped.append({"case_no": case_no, "reason": "invalid case number"})
                    progress(idx + 1, total, f"Skipped {case_no} (invalid number)")
                    continue

                case_num = search_query
                progress(idx + 1, total, f"Searching {search_query}")

                # --- Step 0: ALWAYS return to the Search page before each case ---
                # The previous case may have left Chrome on a Case Details page;
                # assuming the Search page is still showing causes every later
                # case to fail with case_number_panel_not_visible.
                try:
                    search_nav = page.get_by_role("link", name="Search").first
                    search_nav.click(timeout=10000)
                    page.wait_for_load_state("domcontentloaded", timeout=30000)
                    log("Returned to Search page via top-nav Search link")
                except Exception:  # noqa: BLE001 - link absent -> direct goto
                    try:
                        if _goto_past_http_warning(
                            page, DARKE_SEARCH_URL, log, stop
                        ):
                            log("Returned to Search page via direct navigation")
                    except Exception as exc:  # noqa: BLE001
                        log(f"[WARN] Could not return to Search page: {exc}")
                time.sleep(1.0)
                if not _wait_for_user_gates(page, log, stop):
                    status = "failed"
                    fail_reason = "user_gate_not_cleared"
                    continue

                # --- Step 1: Switch to the Case Number tab, then wait for its panel ---
                # Darke County searches exclusively by Case Number. The default
                # tab on load is "Name"; we must switch first, then confirm the
                # Case Number panel is active before touching ANY input.
                panel_input = page.locator('input[name="caseDscr"]')
                tab_clicked = False
                try:
                    tab = page.get_by_role("link", name="Case Number").first
                    tab.click(timeout=15000)
                    tab_clicked = True
                except Exception:  # noqa: BLE001 - overlay may intercept; the tab
                    # may already be selected, or the DOM differs — fall through
                    # to the panel check below.
                    pass

                # Wait for the Case Number panel to become visible (Wicket Ajax
                # tab switch). If it never does, the tab click failed — abort the
                # case rather than typing anywhere else.
                try:
                    panel_input.wait_for(state="visible", timeout=15000)
                    log("Case Number tab active - Case Number input visible")
                except Exception as exc:  # noqa: BLE001
                    log(f"[ERROR] Case Number input did not become visible after "
                        f"clicking the Case Number tab (clicked={tab_clicked}) - "
                        f"aborting this case: {exc}")
                    status = "failed"
                    fail_reason = "case_number_panel_not_visible"
                    continue

                # --- Step 2: Verify Name-tab inputs (lastName/firstName) are hidden ---
                # After switching tabs, ensure the Name fields are no longer visible,
                # so the Case Number panel is definitively the active one.
                try:
                    last_name = page.locator('[name="lastName"]')
                    first_name = page.locator('[name="firstName"]')
                    deadline = time.time() + 10
                    while time.time() < deadline:
                        if not last_name.is_visible() and not first_name.is_visible():
                            break
                        time.sleep(0.5)
                    else:
                        if last_name.is_visible() or first_name.is_visible():
                            log("[WARN] Name fields still visible after 10s - "
                                "Case Number panel may not be fully active")
                except Exception:  # noqa: BLE001 - overlay may come and go
                    pass

                # --- Step 3: Fill the Case Number input and verify the value ---
                # ``panel_input`` (input[name="caseDscr"]) was confirmed visible in
                # Step 1. No generic text-input fallbacks — Darke searches
                # exclusively by Case Number.
                try:
                    case_input = panel_input
                    case_input.click(timeout=10000)
                    case_input.fill(search_query)

                    # Verify the fill succeeded immediately before submit
                    time.sleep(0.5)
                    filled_value = case_input.input_value().strip()
                    if filled_value != search_query:
                        case_input.click()
                        case_input.fill("")  # Clear
                        case_input.type(search_query, delay=50)
                        time.sleep(0.5)
                        filled_value = case_input.input_value().strip()
                        if filled_value != search_query:
                            log(f"[ERROR] Case Number fill failed after retry: got '{filled_value}'")
                            status = "failed"
                            fail_reason = "case_input_fill_failed"
                            continue

                    log(f"Filled Case Number: {filled_value} (verified)")
                except Exception as exc:  # noqa: BLE001 - input detached, etc.
                    log(f"[WARN] Case Number fill issue: {exc}")
                    status = "failed"
                    fail_reason = f"case_input_fill_error: {exc}"[:200]
                    continue

                # --- Step 4: Submit the search (verified Case Number value first) ---
                try:
                    submit_value = case_input.input_value().strip()
                    if submit_value != search_query:
                        log(f"[ERROR] Case Number value changed before submit: "
                            f"'{submit_value}' != '{search_query}' — aborting this case")
                        status = "failed"
                        fail_reason = "case_input_not_set_before_submit"
                        continue
                    # Visible Search button for the Case Number tab
                    search_btn = page.locator(
                        '[name="submitLink"]:visible, input[type="submit"]:visible'
                    ).first
                    search_btn.click(timeout=10000)
                    log("Clicked Search button")
                except Exception as exc:  # noqa: BLE001
                    log(f"[WARN] Search button click issue: {exc} - pressing Enter")
                    try:
                        case_input.press("Enter")
                    except Exception:  # noqa: BLE001
                        pass

                # --- Step 5: Wait for search results ---
                # Darke County CourtVIEW never renders #tblSearchResults, so
                # waiting on it wasted 45s on every case. Poll quickly for
                # either the matching case link or a "No record(s)" message.
                try:
                    deadline = time.time() + 25
                    results_ready = False
                    while time.time() < deadline:
                        try:
                            body_text = (
                                page.locator("body").inner_text(timeout=2000)
                            ).lower()
                        except Exception:  # noqa: BLE001
                            body_text = ""
                        if "no record" in body_text:
                            results_ready = True
                            break
                        try:
                            if (
                                page.locator(
                                    f'table a:has-text("{search_query}")'
                                ).count()
                                > 0
                            ):
                                results_ready = True
                                break
                        except Exception:  # noqa: BLE001
                            pass
                        if stop():
                            break
                        time.sleep(0.5)
                    if results_ready:
                        log("Search results ready")
                    else:
                        log("[WARN] Results not detected within 25s - "
                            "checking page state")
                except Exception:  # noqa: BLE001
                    pass

                # Check for validation errors after submit
                try:
                    body_text = page.locator("body").inner_text(timeout=5000)
                    if "Case Number is required." in body_text:
                        log("[ERROR] Validation error: 'Case Number is required.' - search did not submit")
                        status = "failed"
                        fail_reason = "validation_case_number_required"
                        continue
                except Exception:  # noqa: BLE001
                    pass

                # Check if no records were found
                try:
                    body_text = page.locator("body").inner_text(timeout=5000).lower()
                    if "no records found" in body_text or "no records were found" in body_text:
                        # The case does not exist on CourtVIEW — this is NOT a
                        # "no documents" result; keep it strictly separate.
                        log(f"[NO MATCH] {search_query}: No Records Found")
                        status = "no_match"
                        case_message = "No Records Found"
                        continue
                except Exception:  # noqa: BLE001
                    pass

                # --- Step 6: Check for reCAPTCHA / verification after submit ---
                try:
                    body_l = (page.locator("body").inner_text(timeout=5000) or "").lower()
                    if "recaptcha score too low" in body_l:
                        log("Search blocked: 'reCAPTCHA score too low'")
                        status = "failed"
                        fail_reason = "recaptcha_blocked"
                        raise TimeoutError("recaptcha_blocked")
                    # Also check for visible CAPTCHA challenge.
                    if page.evaluate(
                        """() => {
                            const frames = document.querySelectorAll(
                                "iframe[title*='recaptcha challenge' i], " +
                                "iframe[title*='challenge' i], " +
                                "iframe[src*='hcaptcha'], iframe[src*='turnstile']"
                            );
                            for (const f of frames) {
                                const r = f.getBoundingClientRect();
                                if (r.width > 4 && r.height > 4 &&
                                    r.bottom > 0 && r.right > 0 &&
                                    r.top < innerHeight && r.left < innerWidth) {
                                    return true;
                                }
                            }
                            return false;
                        }"""
                    ):
                        log("[WARN] CAPTCHA visible after submit - user must complete it in Chrome")
                        # Pause for manual user action — never attempt to bypass.
                        if not _wait_for_user_gates(page, log, stop):
                            status = "failed"
                            fail_reason = "user_gate_not_cleared"
                except Exception:  # noqa: BLE001
                    pass

                # --- Step 7: Navigate to the case docket page ---
                # CourtVIEW search results show party rows; click the first
                # matching Case Number link to open the full case details.
                try:
                    case_link = page.locator(
                        f'table a:has-text("{search_query}")'
                    ).first
                    case_link.wait_for(state="visible", timeout=15000)
                    case_link.click(timeout=10000)
                    page.wait_for_load_state("networkidle", timeout=30000)
                    log(f"Opened case details page for {search_query}")
                except Exception as exc:  # noqa: BLE001
                    log(f"[WARN] Case link click issue: {exc}")
                    status = "failed"
                    fail_reason = f"case_link_not_found: {exc}"[:200]
                    raise

                # --- Step 7b: Scrape the header "File Date" (e.g. 02/12/2002) ---
                # The Case Details header table contains a "File Date:" cell;
                # emit it so the GUI's Filed Date column is populated.
                try:
                    file_date = (
                        page.evaluate(
                            """() => {
                                // Scan the rendered page text line-by-line: the
                                // header shows a "File Date:" label whose value
                                // may sit on the same line or the next one.
                                const txt = document.body.innerText || "";
                                const lines = txt.split(/\\r?\\n/)
                                    .map((s) => s.trim()).filter(Boolean);
                                for (let i = 0; i < lines.length; i++) {
                                    const m = lines[i].match(
                                        /(?:File|Filed)\\s*Date\\s*:?\\s*(.*)$/i
                                    );
                                    if (!m) continue;
                                    let v = (m[1] || "").trim();
                                    if (!v && i + 1 < lines.length) {
                                        v = lines[i + 1];
                                    }
                                    const dm = v.match(
                                        /(\\d{1,2}\\/\\d{1,2}\\/\\d{2,4})/
                                    );
                                    if (dm) return dm[1];
                                    if (v) return v;
                                }
                                return "";
                            }"""
                        )
                        or ""
                    ).strip()
                    # Guard against grabbing the NEXT header label when the
                    # File Date cell is empty (e.g. "DCM Track:") — only
                    # accept an actual MM/DD/YYYY-style date.
                    if file_date and not re.match(
                        r"^\d{1,2}/\d{1,2}/\d{2,4}$", file_date
                    ):
                        log(f"[WARN] File Date value '{file_date}' is not a "
                            f"date - ignoring")
                        file_date = ""
                    if file_date:
                        log(f"File Date: {file_date}")
                    else:
                        log("[WARN] 'File Date' cell not found (or empty) "
                            "on Case Details page")
                except Exception:  # noqa: BLE001 - filing date is best-effort
                    pass

                # --- Step 7c: Route this case's PDFs into the {County} {Year}
                # folder (Montgomery's exact convention). The caller-selected
                # year wins; otherwise the year comes from the case's File Date.
                # Reconfigure Chrome's download behavior whenever the folder
                # changes so downloads AND renamed OHCoa files land inside it.
                if str(year).strip():
                    year_folder_name = sanitize_folder_name(f"{county} {year}")
                else:
                    year_folder_name = _darke_folder_name(
                        county or "Darke", file_date
                    )
                year_folder_path = base_out / year_folder_name
                if year_folder_name != current_year_folder:
                    year_folder_path.mkdir(parents=True, exist_ok=True)
                    log(f"Output folder for {case_format or case_no}: "
                        f"{year_folder_path}")
                    download_cdp = _configure_download_behavior(
                        session, year_folder_path, log
                    )
                    current_year_folder = year_folder_name
                current_out = year_folder_path

                # --- Step 8: Parse docket rows and classify target documents ---
                # Docket table structure: Date | Description | Image link
                # Each row may have an "Image" link that opens the PDF.
                try:
                    docket_table = page.locator(
                        "table:has(th:has-text('Docket Text'))"
                    )
                    if not docket_table.is_visible():
                        # Fallback: any table with a Date column
                        docket_table = page.locator(
                            "table:has(th:has-text('Date'))"
                        )
                    docket_table.wait_for(state="visible", timeout=15000)

                    rows = docket_table.locator("tbody tr, tr").all()
                    if not rows:
                        log("No docket rows found in table")
                        status = "skipped"
                        continue

                    # Extract (date, description, image_link) from each row
                    docket_entries: list[dict[str, Any]] = []
                    for row in rows:
                        cells = row.locator("td").all()
                        if len(cells) < 2:
                            continue
                        date_text = cells[0].inner_text().strip()
                        desc_text = cells[1].inner_text().strip()
                        # Check for Image link in the last cell (or any cell)
                        image_link = row.locator("a:has-text('Image')").first
                        has_image = image_link.count() > 0 if image_link else False

                        if desc_text:
                            docket_entries.append({
                                "date": date_text,
                                "description": desc_text,
                                "has_image": has_image,
                                "image_link": image_link if has_image else None,
                            })

                    if not docket_entries:
                        log("No docket entries extracted")
                        status = "skipped"
                        continue

                    log(f"Found {len(docket_entries)} docket entries")

                    # Classify each entry against TARGET_DOCUMENTS
                    for entry in docket_entries:
                        label = _classify_target_document(
                            entry["description"], ""
                        )
                        if label:
                            entry["label"] = label
                            log(f"  MATCH: {entry['description'][:80]}... -> {label}")
                        else:
                            log(f"  SKIP: {entry['description'][:80]}")

                    target_entries = [e for e in docket_entries if "label" in e]

                except Exception as exc:  # noqa: BLE001
                    log(f"[ERROR] Docket parsing failed: {exc}")
                    status = "failed"
                    fail_reason = f"docket_parse_error: {exc}"[:200]
                    raise

                # --- Step 9: Download matched target documents ---
                # For each classified entry, click the Image link and handle
                # both direct download and new-tab PDF viewer scenarios.
                no_image_skipped = 0  # matched briefs with no usable Image link
                for entry in target_entries:
                    if stop():
                        log("Download stopped by user request")
                        break

                    try:
                        label = entry["label"]
                        desc = entry["description"]
                        date = entry["date"]
                        image_link = entry["image_link"]

                        # Fail fast: if the row has no visible/enabled Image
                        # link, skip immediately — never burn the 90s download
                        # wait on a brief that cannot download.
                        has_clickable = False
                        if image_link is not None:
                            try:
                                has_clickable = (
                                    image_link.count() > 0
                                    and image_link.is_visible()
                                    and image_link.is_enabled()
                                )
                            except Exception:  # noqa: BLE001
                                has_clickable = False
                        if not has_clickable:
                            no_image_skipped += 1
                            log(f"  [SKIP] No Image link for {desc[:60]}")
                            skipped.append({
                                "case_no": case_no,
                                "reason": f"no_image_link: {desc[:60]}",
                            })
                            continue

                        # Snapshot files before download
                        before_files = {p.name for p in current_out.iterdir() if p.is_file()}
                        downloaded_file: Path | None = None  # Initialize to avoid unbound variable

                        # Click Image link. CourtVIEW runs wicketAjaxGet(...)
                        # which returns a Wicket AJAX response containing a
                        # setTimeout("window.open('...')") payload. Instead of
                        # relying on the popup interceptor (which can miss the
                        # setTimeout), we intercept the AJAX response, extract
                        # the window.open URL, and navigate directly.
                        popup_url: str | None = None

                        def _on_ajax_response(resp):
                            nonlocal popup_url
                            if popup_url is not None:
                                return
                            try:
                                ct = (resp.headers.get("content-type") or "").lower()
                                url_l = (resp.url or "").lower()
                                # Match Wicket AJAX responses: text/xml, or
                                # URLs containing wicket/searchresults/x=.
                                is_xml = "text/xml" in ct or "xml" in ct
                                is_wicket = any(
                                    s in url_l
                                    for s in ("wicket", "searchresults.page", "x=")
                                )
                                if not (is_xml or is_wicket):
                                    return
                                body = resp.text()[:5000]
                                # Tolerant regex: handle single/double quotes,
                                # escaped quotes, HTML entities, whitespace.
                                m = re.search(
                                    r'window\.open\s*\(\s*[\'"\\]+([^\'"\\]+)',
                                    body
                                )
                                if m:
                                    raw_url = m.group(1)
                                    # Unescape HTML entities and resolve
                                    # relative URLs against the current page.
                                    import html
                                    import urllib.parse
                                    unescaped = html.unescape(raw_url)
                                    popup_url = urllib.parse.urljoin(
                                        page.url, unescaped
                                    )
                            except Exception:  # noqa: BLE001
                                pass

                        page.on("response", _on_ajax_response)
                        try:
                            image_link.click(timeout=10000)
                        except Exception:  # noqa: BLE001 - overlay may intercept
                            image_link.evaluate("el => el.click()")

                        # Wait for the AJAX response to arrive and extract the URL.
                        ajax_deadline = time.time() + 10
                        while time.time() < ajax_deadline and popup_url is None:
                            if stop():
                                break
                            time.sleep(0.25)
                        page.remove_listener("response", _on_ajax_response)

                        if popup_url is not None:
                            # Navigate directly to the popup URL — this is the
                            # actual download link. Chrome (behavior=allow +
                            # downloadPath) will save the file into the output
                            # folder.
                            log(f"  Extracted download URL from AJAX response")
                            try:
                                page.goto(popup_url, wait_until="domcontentloaded", timeout=30000)
                            except Exception as exc:  # noqa: BLE001
                                log(f"  [WARN] Navigation to download URL failed: {exc}")

                        # Confirm a download actually started (any new file,
                        # including .crdownload/temp) before blocking up to
                        # 90s — a click that produced nothing must not hang.
                        # If nothing starts within 15s, Chrome may still be
                        # holding the PDF behind an "Insecure download
                        # blocked" bubble: log the manual action once and
                        # give a 45s grace window for the user to click Keep.
                        download_started = False
                        deadline = time.time() + 15
                        keep_grace = False
                        while True:
                            try:
                                now_names = {
                                    p.name for p in current_out.iterdir()
                                    if p.is_file()
                                }
                            except Exception:  # noqa: BLE001
                                now_names = set()
                            if now_names - before_files:
                                download_started = True
                                break
                            now = time.time()
                            if now >= deadline:
                                if not keep_grace:
                                    log('Waiting for user - click "Keep" in '
                                        'Chrome downloads if blocked (or set '
                                        'Insecure content: Allow for '
                                        'http://70.62.18.22 in '
                                        'chrome://settings/content/siteDetails'
                                        '?site=http://70.62.18.22)')
                                    keep_grace = True
                                    deadline = now + 45.0
                                    continue
                                break
                            if stop():
                                break
                            time.sleep(0.5)
                        if not download_started:
                            log(f"  [WARN] No download started (even after "
                                f"Keep-grace) for {desc[:60]}")
                            failed.append({
                                "case_no": case_no,
                                "reason": f"no_download_started: {desc[:60]}",
                            })
                            continue

                        # BLOCK until the new file is fully flushed.
                        downloaded_file = _wait_for_completed_download(
                            current_out, before_files, timeout_s=90.0,
                            should_stop=stop, log=log
                        )
                        if downloaded_file is None:
                            # The file may have landed late — sweep for ANY new
                            # PDF that appeared since the snapshot.
                            try:
                                late = [
                                    p for p in current_out.iterdir()
                                    if p.is_file() and p.name not in before_files
                                    and p.suffix.lower() == ".pdf"
                                ]
                            except Exception:  # noqa: BLE001
                                late = []
                            if late:
                                downloaded_file = max(late, key=lambda p: p.stat().st_mtime)
                                log(f"  Late download detected: {downloaded_file.name}")

                        # If we got a downloaded file, rename it to the Job Aid
                        # convention using the ORIGINAL case number
                        # (``OHCoa_2026-CA-2_AppellantBrief.pdf``).
                        if downloaded_file is not None:
                            target_name = _ohcoa_filename(case_no, label)
                            target_path = _unique_target(current_out, target_name)
                            err = _rename_with_retry(downloaded_file, target_path)
                            if err is not None:
                                log(f"  [ERROR] Rename failed: {err}")
                                failed.append({
                                    "case_no": case_no,
                                    "reason": f"rename_failed: {err}",
                                })
                            elif not (target_path.exists() and target_path.stat().st_size > 0):
                                log(f"  [ERROR] Renamed file missing or empty: {target_path}")
                                failed.append({
                                    "case_no": case_no,
                                    "reason": f"rename_verify_failed: {target_path.name}",
                                })
                            else:
                                log(f"  Saved {target_path.name}")
                                downloaded.append({
                                    "case_no": case_no,
                                    "file": target_path.name,
                                    "label": label,
                                })
                                doc_names.append(target_path.name)

                                # --- OCR Cover-Page Verification ---
                                # Verify the brief label against the actual cover page.
                                # If the cover page indicates a more specific/contradictory
                                # brief type, rename the file accordingly.
                                corrected_label = _verify_brief_label_with_ocr(
                                    target_path, label, log
                                )
                                if corrected_label and corrected_label != label:
                                    new_name = _ohcoa_filename(case_no, corrected_label)
                                    new_path = _unique_target(current_out, new_name)
                                    err = _rename_with_retry(target_path, new_path)
                                    if err is None and new_path.exists() and new_path.stat().st_size > 0:
                                        log(f"  [OCR VERIFY] Renamed {target_path.name} -> "
                                            f"{new_path.name} (cover page matched {corrected_label})")
                                        # Update the recorded download info
                                        downloaded[-1]["file"] = new_path.name
                                        downloaded[-1]["label"] = corrected_label
                                        doc_names[-1] = new_path.name
                                    else:
                                        log(f"  [OCR VERIFY] Rename failed for {target_path.name}: {err}")
                        else:
                            log(f"  [WARN] No file downloaded for {desc[:60]}")
                            failed.append({
                                "case_no": case_no,
                                "reason": f"no_download: {desc[:60]}",
                            })

                    except Exception as exc:  # noqa: BLE001
                        log(f"  [ERROR] Download failed for {desc[:60]}: {exc}")
                        failed.append({
                            "case_no": case_no,
                            "reason": f"download_error: {exc}",
                        })

                # --- Step 10: Set final status based on download results ---
                # "failed" is reserved for real errors; a case that exists but
                # has no downloadable BPM documents is "no_bpm".
                if doc_names:
                    status = "downloaded"
                    log(f"Case {search_query}: {len(doc_names)} document(s) downloaded")
                elif target_entries and no_image_skipped == len(target_entries):
                    # Brief rows matched, but none had a downloadable Image link.
                    status = "no_bpm"
                    case_message = "No BPM Documents Found"
                    log(f"[NO BPM] {search_query}: No BPM Documents Found "
                        f"({no_image_skipped} matched brief(s), no Image link)")
                elif target_entries:
                    # A real Image link click failed to download — an error.
                    status = "failed"
                    fail_reason = "target_docs_found_but_none_downloaded"
                    log(f"Case {search_query}: {len(target_entries)} target(s) "
                        f"found but none downloaded")
                else:
                    # Case Details loaded, but no docket row matched a target brief.
                    status = "no_bpm"
                    case_message = "No BPM Documents Found"
                    log(f"[NO BPM] {search_query}: No BPM Documents Found")

            except Exception as exc:  # noqa: BLE001
                status = "failed"
                fail_reason = str(exc)[:200]
                failed.append({"case_no": case_no, "reason": fail_reason})
                log(f"Failed {search_query or case_no}: {exc}")
                progress(idx + 1, total, f"Failed {search_query or case_no}")
            finally:
                # ALWAYS emit a result for every scanned case.
                if status == "failed" and not fail_reason:
                    fail_reason = "unknown"
                result = {
                    "county": county,
                    "docket": case_no or case_format or search_query,
                    "case_search": search_query or case_format,
                    # Formatted CourtVIEW case number (e.g. 02CA01578) so the
                    # GUI's Case No. column shows it, not the raw "1578".
                    "formatted_case_no": search_query or case_format,
                    "file_date": file_date,
                    "case_name": caption,
                    "downloaded_docs": list(dict.fromkeys(doc_names)),
                    "status": status,
                    "message": case_message,
                }
                if status == "failed":
                    result["error"] = fail_reason
                    log(f"[FAIL] {case_format or search_query or case_no}: "
                        f"{fail_reason}")
                case_results.append(result)
                if emit_case is not None:
                    try:
                        emit_case(result)
                    except Exception:  # noqa: BLE001 - GUI slot must not kill the run
                        pass

        session.disconnect()
    finally:
        # The browser stays open for the user's session; never terminate here.
        pass

    # Case-level summary: count cases by status
    bpm_cases = sum(1 for r in case_results if r.get("status") == "downloaded")
    no_bpm_cases = sum(1 for r in case_results if r.get("status") == "no_bpm")
    no_match_cases = sum(1 for r in case_results if r.get("status") == "no_match")
    failed_cases = sum(1 for r in case_results if r.get("status") == "failed")
    total_cases = len(case_results)
    total_docs = sum(len(r.get("downloaded_docs", [])) for r in case_results)

    progress(total, total,
        f"Finished Darke BPM collection -- "
        f"{bpm_cases} BPM case(s) ({total_docs} doc(s) saved), "
        f"{no_bpm_cases} no BPM, {no_match_cases} no match, "
        f"{failed_cases} failed (total: {total_cases} cases)")
    return {
        "downloaded": downloaded,
        "skipped": skipped,
        "failed": failed,
        "cases": case_results,
    }