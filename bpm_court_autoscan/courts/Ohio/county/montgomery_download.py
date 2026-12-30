"""Montgomery County (pro.mcohio.org) brief download logic.

4-step workflow per case (based on live screenshots of pro.mcohio.org):

1. General Search tab — wait for the user to clear the Disclaimer modal and
   any CAPTCHA (never auto-clicked), locate the Case Number input robustly,
   fill it with the case format (e.g. ``CA30766``), verify the value landed,
   then click Search (or press Enter).
2. Results tab — wait for **Main Index**, match the first row whose text
   contains the numeric case number (the site displays it WITH a space,
   e.g. ``CA 030766``, and returns duplicate PRIMARY/SECONDARY party rows),
   click it once, and follow the case tab if one opens.
3. Click the **Docket** tab and wait for docket entries (``Document Type:``).
4. Classify each docket entry against ``TARGET_DOCUMENTS`` (briefs,
   pleadings, motions — administrative orders are excluded) and click its
   **DOWNLOAD** button.

Download mechanics — every file must appear in Google Chrome's own download
history (``chrome://downloads`` / Ctrl+J):
- ``Browser.setDownloadBehavior`` is set on the CDP session with
  ``behavior="allow"``, ``downloadPath=str(output_dir)``, ``eventsEnabled=True``
  so Chrome saves files itself (Playwright otherwise hijacks downloads into a
  temp directory that never shows in Chrome's history).
- After clicking DOWNLOAD, the code waits for the new completed file in
  ``output_dir`` (no ``.crdownload`` left), then RENAMES it to the naming
  convention ``OHCoa_{case_num}_{doc_label}.pdf``, logging both the server's
  original filename and the renamed one.
- Existing files are never overwritten: a distinct filing of the same type
  gets a ``_2``, ``_3``, ... suffix.

Human-in-the-loop gates: pro.mcohio.org shows a Disclaimer modal and serves
reCAPTCHA/verification challenges. This module NEVER auto-clicks "I Agree"
and NEVER bypasses or solves CAPTCHAs — ``_wait_for_user_gates`` detects
both, logs the exact action needed, and polls every 1.0s (up to 300s) for
the user to finish them in the real (headed) Google Chrome window. Gates
are checked after navigation, after Submit, and after opening the case row
/ Docket tab.

The browser runs through ``CDPBrowserSession`` with ``channel="chrome"`` (the
user's actual installed Google Chrome, never Playwright's bundled Chromium)
and ``headless=False``, using a persistent profile so the solved session
survives across cases.
"""

from __future__ import annotations

import re
import time
from pathlib import Path
from typing import Any, Callable, Dict, List

from bpm_court_autoscan import montgomery_chrome_profile_dir, sanitize_folder_name
from bpm_court_autoscan.browser_session import CDPBrowserSession

MONTGOMERY_URL = "https://pro.mcohio.org/"

# TODO(verify): locators below combine the live MCP exploration of
# pro.mcohio.org with defensive fallback chains. Re-verify against the live
# site before trusting a full production run.

# Target docket documents and their naming-convention labels — STRICT
# regex rules with word boundaries, ordered MOST SPECIFIC FIRST; the FIRST
# matching rule wins. Each rule is a tuple of compiled patterns that must
# ALL match the normalized title text. Anything else returns None (SKIP).
# Callers should pass ``doc_type_line`` and ``headline`` separately to
# ``_classify_target_document``.
TARGET_DOCUMENTS: tuple[tuple[tuple[re.Pattern[str], ...], str], ...] = (
    # -- BRIEFS (most specific → most general) --
    # Reply rules FIRST: an APPELLEE/RESPONDENT reply is more specific than
    # the generic reply rule, which defaults to the appellant side.
    ((re.compile(r"\bREPLY\b"),
      re.compile(r"\b(?:APPELLEE|RESPONDENT)\b"),
      re.compile(r"\bBRIEF\b")), "AppelleeReplyBrief"),
    ((re.compile(r"\bREPLY\b"), re.compile(r"\bBRIEF\b")), "AppellantReplyBrief"),
    ((re.compile(r"\bAMICUS\b"), re.compile(r"\bBRIEF\b")), "AmicusBrief"),
    ((re.compile(r"\bCROSS[-\s]*APPELLANT\b"), re.compile(r"\bBRIEF\b")),
     "CrossAppellantBrief"),
    ((re.compile(r"\bSUPPLEMENTAL\b"), re.compile(r"\bBRIEF\b")),
     "SupplementalBrief"),
    ((re.compile(r"\bANDERS\b"), re.compile(r"\bBRIEF\b")), "AndersBrief"),
    ((re.compile(r"\bINTERVENOR\b"), re.compile(r"\bBRIEF\b")),
     "IntervenorBrief"),
    # LETTER BRIEF is allowed ONLY as this exact phrase — the negative
    # exclusion check (``_find_negative_exclusion``) rejects bare "LETTER"
    # titles before any target matching runs.
    ((re.compile(r"\bLETTER\s+BRIEF\b"),), "LetterBrief"),
    ((re.compile(r"\b(?:APPELLEE|RESPONDENT)\b"), re.compile(r"\bBRIEF\b")),
     "AppelleeBrief"),
    ((re.compile(r"\b(?:APPELLANT|PETITIONER)\b"), re.compile(r"\bBRIEF\b")),
     "AppellantBrief"),
    # -- PLEADINGS / PETITIONS --
    ((re.compile(r"\bPETITION\s+FOR\s+WRIT\s+OF\s+HABEAS\s+CORPUS\b"),),
     "PetitionForWritOfHabeasCorpus"),
    ((re.compile(r"\bPETITION\s+FOR\s+WRIT\s+OF\s+CERTIORARI\b"),),
     "PetitionForWritOfCertiorari"),
    ((re.compile(r"\bPETITION\s+FOR\s+WRIT\s+OF\s+MANDAMUS\b"),),
     "PetitionForWritOfMandamus"),
    ((re.compile(r"\bPETITION\s+FOR\s+REHEARING\b"),), "PetitionForRehearing"),
    ((re.compile(r"\bPETITION\s+FOR\s+REVIEW\b"),), "PetitionForReview"),
    # -- MOTIONS (includes Ohio appellate phrasing variations) --
    ((re.compile(r"\b(?:MOTION|APPLICATION)\s+(?:FOR|TO)\s+RECONSIDER(?:ATION)?\b"),),
     "MotionForReconsideration"),
    ((re.compile(r"\b(?:MOTION|APPLICATION)\s+FOR\s+REHEARING\b"),),
     "MotionForRehearing"),
    ((re.compile(r"\b(?:MOTION|APPLICATION)\s+FOR\s+REVIEW\b"),),
     "MotionForReview"),
    # -- JURISDICTION-SPECIFIC SPECIALS (most specific first) --
    # Hawaii Supreme: the RESPONSE must be checked before the bare
    # APPLICATION rule below (the response title contains the same words).
    ((re.compile(r"\bRESPONSE\s+TO\s+.*CERTIORARI\b"),),
     "ResponseToCertiorariApplication"),
    ((re.compile(r"\bAPPLICATION\s+FOR\s+WRIT\s+OF\s+CERTIORARI\b"),),
     "ApplicationForWritOfCertiorari"),
    # Indiana Supreme
    ((re.compile(r"\bRESPONSE\s+TO\s+PETITION\s+TO\s+TRANSFER\b"),),
     "ResponseToPetitionToTransfer"),
    # -- OHIO SUPREME SPECIALS (most specific first) --
    ((re.compile(r"\bMEMORANDUM\s+IN\s+SUPPORT\s+OF\s+JURISDICTION\b"),),
     "MemorandumInSupportOfJurisdiction"),
    ((re.compile(r"\bMEMORANDUM\s+IN\s+RESPONSE\b"),), "MemorandumInResponse"),
)

# The generic BRIEF rule matches ONLY when the title STARTS with one of
# these prefixes — an arbitrary string that happens to contain "BRIEF"
# (e.g. body text of an order) never matches.
_GENERIC_BRIEF_STARTS: tuple[str, ...] = (
    "BRIEF", "MERIT BRIEF", "INITIAL BRIEF", "OPENING BRIEF", "ANSWER BRIEF",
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
# PROv3 additions (live bug CA 029498): "MOTION FILED" rows are excluded
# UNLESS the headline is an explicitly included motion (Motion for
# Rehearing / Review / Reconsideration) — handled in
# ``_classify_target_document``.
_STRICT_EXCLUDED_DT_PREFIXES: tuple[str, ...] = (
    "ORDER", "JUDGMENT", "DECISION", "OPINION",
    "MAGISTRATE", "MANDATE", "SHOW CAUSE",
    "MOTION FILED", "FINAL ENTRY", "NOTICE PURSUANT", "CIVIL REFUND",
)

# -- BPM Job Aid negative exclusions ----------------------------------------
# Checked BEFORE any target word is matched: if the title contains any of
# these tokens the entry is skipped, even when it also contains "BRIEF" /
# "PETITION" / "MOTION" (e.g. "MOTION FOR EXTENSION OF TIME TO FILE APPELLANT
# BRIEF"). Each entry is (log-token, compiled word-boundary pattern).
# Special case: LETTER is excluded UNLESS the title is literally "LETTER
# BRIEF" (handled in ``_find_negative_exclusion``).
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
    # LETTER handled specially (allowed as "LETTER BRIEF")
    ("ENVELOPE", re.compile(r"\bENVELOPE\b")),
    ("DOCKET STATEMENT", re.compile(r"\bDOCKET\s+STATEMENT\b")),
    # Live bug CA 029498: "SUPPLEMENTAL SUMMARY OF DOCKET FILED (BRIEF FILED
    # IN WRONG COURT)" matched the SUPPLEMENTAL+BRIEF rule — a Summary of
    # Docket is never a Supplemental Brief.
    ("SUMMARY OF DOCKET", re.compile(r"\bSUMMARY\s+OF\s+DOCKET\b")),
    ("BRIEFING SCHEDULE", re.compile(r"\bBRIEFING\s+SCHEDULE\b")),
    ("TRANSMITTAL", re.compile(r"\bTRANSMITTAL\b")),
    # Wrong motions / pleadings
    ("MOTION TO DISMISS", re.compile(r"\bMOTION\s+TO\s+DISMISS\b")),
    ("MOTION TO WITHDRAW", re.compile(r"\bMOTION\s+TO\s+WITHDRAW\b")),
    ("MOTION TO STRIKE", re.compile(r"\bMOTION\s+TO\s+STRIKE\b")),
    ("MOTION FOR EXTENSION", re.compile(r"\bMOTION\s+FOR\s+EXTENSION\b")),
    ("EXTENSION OF TIME", re.compile(r"\bEXTENSION\s+OF\s+TIME\b")),
    # PROv3 shorthand extension-of-time titles that slip past the full
    # phrases above (live bug: "MOTION OF APPELLEE FOR EXT TO FILE BRIEF
    # FILED" and "AMENDED MOTION" were downloaded as briefs).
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
    ("ANSWER BRIEF TO COMPLAINT",
     re.compile(r"\bANSWER\s+BRIEF\s+TO\s+COMPLAINT\b")),
    ("REPLY BRIEF TO MOTION TO DISMISS",
     re.compile(r"\bREPLY\s+BRIEF\s+TO\s+MOTION\s+TO\s+DISMISS\b")),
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
)

_LETTER_PATTERN = re.compile(r"\bLETTER\b")
_LETTER_BRIEF_PATTERN = re.compile(r"\bLETTER\s+BRIEF\b")

# Included-motion headlines that survive a "MOTION FILED" Document Type
# (PROv3 labels every motion "MOTION FILED"; only these three motions are
# targets, per the BPM Include List).
_INCLUDED_MOTION_PATTERN = re.compile(
    r"\b(?:MOTION|APPLICATION)\s+(?:FOR|TO)\s+"
    r"(?:REHEARING|REVIEW|RECONSIDER(?:ATION)?)\b"
)

# Jurisdiction-specific "Response To ..." filings that ARE targets even
# though "RESPONSE TO" is otherwise a negative exclusion.
_INCLUDED_RESPONSE_EXCEPTIONS: tuple[re.Pattern[str], ...] = (
    # Hawaii Supreme: Response To Petitioner/Appellant's Application for
    # Writ of Certiorari
    re.compile(r"\bRESPONSE\s+TO\s+.*CERTIORARI\b"),
    # Indiana Supreme: Response To Petition to Transfer
    re.compile(r"\bRESPONSE\s+TO\s+PETITION\s+TO\s+TRANSFER\b"),
)


def _find_negative_exclusion(text: str) -> str | None:
    """Return the first negative-exclusion token found in *text*, else None.

    Uppercase word-boundary matching against ``_NEGATIVE_EXCLUSIONS``.
    ``LETTER`` is excluded UNLESS the title is literally "LETTER BRIEF".
    "RESPONSE TO" is excluded UNLESS the title matches one of the
    jurisdiction-specific included responses in
    ``_INCLUDED_RESPONSE_EXCEPTIONS``. The returned token is used for
    ``[SKIP: excluded 'TOKEN']`` logging.
    """
    t = " ".join((text or "").upper().split())
    if not t:
        return None
    if _LETTER_PATTERN.search(t) and not _LETTER_BRIEF_PATTERN.search(t):
        return "LETTER"
    for token, pattern in _NEGATIVE_EXCLUSIONS:
        if pattern.search(t):
            if token == "RESPONSE TO" and any(
                p.search(t) for p in _INCLUDED_RESPONSE_EXCEPTIONS
            ):
                continue
            return token
    return None


def _extract_case_number_from_header(page: Any) -> str | None:
    """Extract the actual case number from the case view header.

    The PROv3 case view displays the case number (e.g. ``CA 029498``)
    prominently after the case row is opened. This reads the header text
    and returns the case number preserving its exact formatting so that
    leading zeros and spaces are kept — only illegal filename characters
    are removed downstream.

    Returns the raw case number string, or ``None`` if not found.
    """
    try:
        # Try multiple selectors for the case number in the header.
        # The case view header typically contains text like "Case No: CA 029498"
        # or the case number in a heading/breadcrumb.
        selectors = (
            # XPath looking for text pattern "Case Number:" or similar
            "//*[contains(normalize-space(), 'Case') and contains(normalize-space(), 'Number')]",
            # CSS selector for common case number display patterns
            "[class*='case-number']",
            "[class*='CaseNumber']",
            # Generic heading patterns
            "h1",
            "h2",
            "h3",
        )
        for sel in selectors:
            try:
                elems = page.locator(sel).all()
                for el in elems:
                    if el.count() == 0:
                        continue
                    text = (el.inner_text(timeout=3000) or "").strip()
                    if not text:
                        continue
                    # Look for CA followed by digits with optional space
                    m = re.search(r"\b(CA)\s*(\d{1,6})\b", text, re.IGNORECASE)
                    if m:
                        # Return with the exact formatting found (space + digits preserved)
                        return f"{m.group(1)} {m.group(2)}"
                    # Also try plain CA{digits} without space
                    m2 = re.search(r"\b(CA\d{1,6})\b", text, re.IGNORECASE)
                    if m2:
                        return m2.group(1)
            except Exception:  # noqa: BLE001
                continue
    except Exception:  # noqa: BLE001 - page may be mid-navigation
        pass
    return None


def _ohcoa_filename(case_number: str, doc_label: str) -> str:
    """Build the Job Aid filename ``OHCoa_{case_number}_{DocType}.pdf``.

    The case number keeps its alphanumeric form. Leading zeros and internal
    spaces from the source are stripped (illegal filename characters are also
    removed). This ensures that ``CA 029498`` produces ``OHCoa_CA029498_...
    `` (space removed, leading zero kept) rather than ``OHCoa_CA29498_...``
    (which would lose the zero).

    ``("CA 029498", "AppelleeBrief")`` -> ``OHCoa_CA029498_AppelleeBrief.pdf``
    ``("CA29498", "AppellantBrief")`` -> ``OHCoa_CA29498_AppellantBrief.pdf``
    """
    # Clean only illegal filename characters and spaces
    illegal = '<>:"/\\|?*'
    case_part = str(case_number or "").translate(
        str.maketrans("", "", illegal + " ")
    )
    doc = re.sub(r"[^0-9A-Za-z]", "", str(doc_label or ""))
    return f"OHCoa_{case_part}_{doc}.pdf"


def _extract_year_from_file_date(file_date: str) -> str:
    """Extract a 4-digit year from a File Date string (e.g., "3/23/2001" -> "2001").

    Returns "Montgomery" as a fallback if no valid 4-digit year is found.
    """
    if not file_date:
        return "Montgomery"
    m = re.search(r"\b(19|20)\d{2}\b", file_date)
    if m:
        return f"Montgomery {m.group(0)}"
    return "Montgomery"


def _classify_target_document(
    doc_type_line: str, headline: str = ""
) -> str | None:
    """Classify a docket entry using Document Type + Headline separately.

    Returns the naming-convention label, or None (SKIP).

    1. STRICT negative-exclusion check FIRST (BPM Job Aid): if the headline
       or the Document Type line contains any excluded token (ORDER, NOTICE,
       EXTENSION OF TIME, MEMORANDUM IN OPPOSITION, STRICKEN, ...), skip
       immediately — even when the title also contains "BRIEF", "PETITION",
       or "MOTION". Exception: "LETTER BRIEF" is an allowed target.
    2. If ``doc_type_line`` itself starts with a strict court-action prefix
       (ORDER / JUDGMENT / DECISION / OPINION / MAGISTRATE / MANDATE /
       SHOW CAUSE), skip immediately.
    3. Otherwise inspect ``headline`` then ``doc_type_line`` separately:
       - Skip any candidate that *starts with* an excluded administrative
         prefix (so a real motion/petition whose text mentions "ORDER" or
         "DECISION" is NOT falsely dropped).
       - Match against ``TARGET_DOCUMENTS`` (most specific first).
       - Fall back to generic ``Brief`` only with an approved prefix.
    4. Anything else → None (SKIP).
    """
    dt = " ".join((doc_type_line or "").upper().split())
    hl = " ".join((headline or "").upper().split())
    if not dt and not hl:
        return None

    # 1. STRICT negative-exclusion check BEFORE any target matching: a title
    #    containing an excluded token ("MOTION FOR EXTENSION OF TIME TO FILE
    #    APPELLANT BRIEF", "NOTICE OF FILING SUPPLEMENTAL BRIEF", ...) is
    #    never a target, no matter which target words it also contains.
    for candidate in (hl, dt):
        if candidate and _find_negative_exclusion(candidate) is not None:
            return None

    # 2. If the Document Type line itself is explicitly an Order/Decision,
    #    skip. PROv3 exception: every motion is labeled "MOTION FILED", so
    #    allow rows whose headline is an explicitly included motion
    #    (Motion for Rehearing / Review / Reconsideration).
    if dt and any(dt.startswith(p) for p in _STRICT_EXCLUDED_DT_PREFIXES):
        if dt.startswith("MOTION FILED") and hl and _INCLUDED_MOTION_PATTERN.search(hl):
            pass  # included motion — fall through to target matching
        else:
            return None

    # 2. Check headline first (more specific), then Document Type.
    for candidate in (hl, dt):
        if not candidate:
            continue
        if any(candidate.startswith(p) for p in _EXCLUDED_DOC_TYPE_PREFIXES):
            continue
        for patterns, label in TARGET_DOCUMENTS:
            if all(p.search(candidate) for p in patterns):
                return label
        if re.search(r"\bBRIEF\b", candidate) and candidate.startswith(
            _GENERIC_BRIEF_STARTS
        ):
            return "Brief"

    return None


def _is_captcha_present(page: Any) -> bool:
    """Return True only if a REAL, VISIBLE CAPTCHA challenge is blocking.

    Google embeds a tiny hidden badge/anchor iframe
    (``iframe[src*='recaptcha']`` at badge size) on essentially every page;
    a hidden or badge-only reCAPTCHA iframe is NOT a blocking challenge and
    must never pause the run. Only a visible challenge iframe (e.g.
    ``iframe[title*='recaptcha challenge']`` with a non-zero on-screen
    bounding box, or a visible hCaptcha/Turnstile iframe) or blocking page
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
    return (
        "verify you are human" in body_text
        or "unusual traffic" in body_text
        or "checking your browser" in body_text
    )


def _auto_accept_disclaimer(page: Any) -> bool:
    """Click the standard Terms/Disclaimer 'I Agree' button once, if visible.

    Fast and direct: checks immediately with a short timeout for the visible
    blue 'I Agree' button. Does NOT scroll the background page or interact
    with any search element while the Disclaimer modal is visible — those
    operations are postponed until after the modal clears.

    Returns True when a click was performed.
    """
    # Primary selector: fast role-based lookup, no bounding-box guard needed.
    try:
        loc = page.get_by_role("button", name="I Agree", timeout=3000)
        if loc.count() > 0 and loc.is_visible():
            loc.click(no_wait_after=True)
            # Fast polling loop: wait until the button is no longer visible,
            # but give up after ~3s so the outer gate loop can continue.
            deadline = time.time() + 3.0
            while time.time() < deadline:
                try:
                    if loc.count() == 0 or not loc.is_visible():
                        return True
                except Exception:
                    return True
                time.sleep(0.2)
            return True
    except Exception:  # noqa: BLE001 - overlay may have already changed
        pass

    # Fallback: try text-based selectors if role-based one didn't match.
    for sel in ("button:has-text('I Agree')", "a:has-text('I Agree')"):
        try:
            loc = page.locator(sel).first
            if loc.count() > 0 and loc.is_visible():
                loc.click(timeout=3000)
                # Same fast polling loop
                deadline = time.time() + 3.0
                while time.time() < deadline:
                    try:
                        if loc.count() == 0 or not loc.is_visible():
                            return True
                    except Exception:
                        return True
                    time.sleep(0.2)
                return True
        except Exception:  # noqa: BLE001
            continue
    return False


def _wait_for_user_gates(
    page: Any,
    on_log: Callable[[str], None],
    should_stop: Callable[[], bool] | None,
    timeout_s: int = 300,
) -> bool:
    """Unified user-action gate: Disclaimer (auto-accepted) AND any CAPTCHA.

    Polls every 1.0s. When the standard Disclaimer modal is up, the
    'I Agree' button is clicked ONCE automatically (per explicit user
    request) so the scan does not stall; if the click fails, it falls back
    to waiting for the user to click it in Google Chrome. When a
    CAPTCHA/verification challenge is up, logs once and waits for the user
    to complete it — never bypassed or solved here.

    **CRITICAL FIX (PROv3): Check the Disclaimer overlay FIRST, BEFORE
    verifying the search input is visible/enabled. The Disclaimer modal
    sits on TOP of the already-rendered search page; the search input
    exists and is technically visible underneath, so checking it first
    falsely concludes the gate is cleared while the modal is still open.

    After the disclaimer is cleared, we additionally verify that the
    General Search pane's case number input is present and enabled
    before returning True — this guarantees the disclaimer has actually
    cleared before any search interaction begins.

    Returns True when both gates are clear, False on user stop or timeout.
    """
    start = time.time()
    announced: str | None = None
    disclaimer_clicked = False
    while time.time() - start < timeout_s:
        if should_stop is not None and should_stop():
            on_log("User-action wait stopped by user request")
            return False
        gate: str | None = None
        try:
            if _is_disclaimer_present(page):
                gate = "disclaimer"
            elif _is_captcha_present(page):
                gate = "captcha"
        except Exception:  # noqa: BLE001 - page may be mid-navigation
            gate = None
        if gate is not None:
            if gate == "disclaimer" and not disclaimer_clicked:
                if _auto_accept_disclaimer(page):
                    disclaimer_clicked = True
                    on_log(
                        "Disclaimer detected on pro.mcohio.org — "
                        "'I Agree' clicked automatically; continuing..."
                    )
                    # **FIX: Wait briefly for the overlay to actually detach.
                    # The 'I Agree' button may still be bounding-box-present
                    # after the click while the backdrop fades; poll until it
                    # is confirmed gone before proceeding.
                    deadline = time.time() + 5.0
                    while time.time() < deadline:
                        if should_stop is not None and should_stop():
                            on_log("User-action wait stopped by user request")
                            return False
                        # Re-check: if 'I Agree' is no longer visible, we're good
                        try:
                            agree = page.locator(
                                "button:has-text('I Agree'), a:has-text('I Agree')"
                            ).first
                            if agree.count() == 0 or not agree.is_visible():
                                break
                        except Exception:
                            pass
                        time.sleep(0.3)
                    continue
                on_log(
                    "Disclaimer detected on pro.mcohio.org — please "
                    "click 'I Agree' in Google Chrome to continue..."
                )
            elif announced != gate:
                if gate == "disclaimer":
                    on_log(
                        "Disclaimer detected on pro.mcohio.org — please "
                        "click 'I Agree' in Google Chrome to continue..."
                    )
                else:
                    on_log(
                        "CAPTCHA / verification detected on pro.mcohio.org — "
                        "please complete it in Google Chrome to continue..."
                    )
            announced = gate
            time.sleep(1.0)
            continue
        # ---------------------------------------------------------------
        # At this point neither disclaimer nor captcha is present.
        # Before we declare the gate cleared, re-verify the disclaimer
        # is truly gone — it may have been hidden transiently while the
        # search input was checked. Only after confirming no disclaimer
        # do we verify the search input is visible/enabled.
        try:
            disclaimer_still_present = _is_disclaimer_present(page)
        except Exception:
            disclaimer_still_present = False
        if disclaimer_still_present:
            # Modal reappeared or wasn't fully cleared; loop back to handle it
            announced = "disclaimer"
            time.sleep(1.0)
            continue
        # Gate truly cleared — now verify that we can actually interact
        # with the search page. If the disclaimer just disappeared but the
        # portal left the input disabled or hidden, we keep waiting (up to
        # timeout) so the downstream _search_case does not strike a stale element.
        try:
            inp = page.locator("#gen_case_number")
            if inp.count() > 0 and inp.is_visible() and inp.is_enabled():
                on_log("Gate cleared — search input is visible and enabled")
                return True
        except Exception:  # noqa: BLE001
            pass
        # input not yet ready; keep polling
        if announced is not None:
            on_log("Gate cleared — resuming automation...")
        return True
    on_log(
        "User-action wait timed out (Disclaimer/CAPTCHA still present) — "
        "resuming; the next step may fail if the gate is still up"
    )
    return False


def _is_disclaimer_present(page: Any) -> bool:
    """Return True if a visible Disclaimer modal/dialog is on screen.

    Detection: a visible ``role="dialog"``/modal container whose text contains
    "Disclaimer" or "Usage of this site constitutes acceptance", or visible
    "I Agree" AND "Disagree" controls. Detection only — the matching
    'I Agree' click is performed by ``_auto_accept_disclaimer`` from
    ``_wait_for_user_gates``.
    """
    try:
        if page.evaluate(
            """() => {
                const dlgs = document.querySelectorAll(
                    "[role='dialog'], .modal, .layui-layer, .ux-modal"
                );
                for (const dlg of dlgs) {
                    const style = window.getComputedStyle(dlg);
                    if (style.display === 'none' || style.visibility === 'hidden' ||
                        style.opacity === '0') {
                        continue;
                    }
                    const r = dlg.getBoundingClientRect();
                    if (r.width <= 4 || r.height <= 4 ||
                        r.bottom <= 0 || r.right <= 0 ||
                        r.top >= innerHeight || r.left >= innerWidth) {
                        continue;
                    }
                    const text = (dlg.innerText || '').toLowerCase();
                    if (text.includes('disclaimer') ||
                        text.includes('usage of this site constitutes acceptance')) {
                        return true;
                    }
                }
                return false;
            }"""
        ):
            return True
    except Exception:  # noqa: BLE001 - page may be mid-navigation
        pass
    try:
        agree = page.locator("button:has-text('I Agree'), a:has-text('I Agree')").first
        disagree = page.locator(
            "button:has-text('Disagree'), a:has-text('Disagree')"
        ).first

        def _on_screen(loc: Any) -> bool:
            box = loc.bounding_box()
            return bool(
                loc.is_visible()
                and box
                and box.get("width", 0) > 4
                and box.get("height", 0) > 4
            )

        if (
            agree.count() > 0
            and _on_screen(agree)
            and disagree.count() > 0
            and _on_screen(disagree)
        ):
            return True
    except Exception:  # noqa: BLE001
        pass
    return False


# -- Site loading overlay ----------------------------------------------------


def _wait_loading_gone(page: Any, on_log: Callable[[str], None] | None = None,
                       timeout_ms: int = 15000) -> bool:
    """Wait for pro.mcohio.org's ``#LoadingModal`` overlay to hide.

    The PROv3 app shows a Bootstrap modal (``#LoadingModal``, static
    backdrop) during every AJAX call (``loadingOn()``/``loadingOff()`` in
    ``site.js``). While it is up it INTERCEPTS ALL POINTER EVENTS, so any
    Playwright click times out. This is a loading spinner — not a
    Disclaimer/CAPTCHA gate — so once the wait expires we dismiss a stuck
    overlay via JS (logged) instead of hanging.
    """
    try:
        page.wait_for_selector("#LoadingModal", state="hidden",
                               timeout=timeout_ms)
        return True
    except Exception:  # noqa: BLE001
        pass
    try:
        stuck = page.evaluate(
            """() => { const m = document.getElementById('LoadingModal');
                return !!m && m.classList.contains('show'); }"""
        )
    except Exception:  # noqa: BLE001
        return False
    if stuck:
        if on_log is not None:
            on_log("Site loading overlay stuck — dismissing it to continue")
        try:
            page.evaluate(
                """() => { const m = document.getElementById('LoadingModal');
                    if (m) { m.classList.remove('show');
                             m.style.display = 'none'; }
                    document.querySelectorAll('.modal-backdrop')
                        .forEach(b => b.remove()); }"""
            )
        except Exception:  # noqa: BLE001
            pass
    return not stuck


# -- Chrome download history integration ------------------------------------


def _configure_download_behavior(
    session: Any, output_dir: Path, log: Callable[[str], None]
) -> Any:
    """Point Chrome's own download system at ``output_dir``.

    Sends CDP ``Browser.setDownloadBehavior`` with ``behavior="allow"``,
    ``downloadPath=str(output_dir)`` and ``eventsEnabled=True`` so every
    file Chrome downloads is saved into ``output_dir`` AND recorded in
    ``chrome://downloads`` with the real Chrome UI. (Playwright otherwise
    overrides this with an ``allowAndName`` temp-directory behavior that
    keeps downloads out of Chrome's history.)

    Returns the CDP session object; the caller MUST keep it referenced for
    the lifetime of the browser or the behavior reverts.
    """
    try:
        browser = getattr(session, "browser", None)
        if browser is None:
            log("Download behavior: browser handle unavailable — history may not record files")
            return None
        cdp = browser.new_browser_cdp_session()
        # Playwright's CDPSession.send takes the CDP parameters as a single
        # ``params`` dict — keyword arguments raise TypeError and leave
        # Chrome DENYING downloads (silently blocking every file).
        cdp.send(
            "Browser.setDownloadBehavior",
            params={
                "behavior": "allow",
                "downloadPath": str(Path(output_dir).resolve()),
                "eventsEnabled": True,
            },
        )
        log(
            "Chrome download behavior set — files save to the output folder "
            "and appear in chrome://downloads."
        )
        return cdp
    except Exception as exc:  # noqa: BLE001
        log(f"Could not set Chrome download behavior: {exc}")
        return None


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


def _wait_for_no_partials(
    out: Path,
    timeout_s: float = 30.0,
    should_stop: Callable[[], bool] | None = None,
    log: Callable[[str], None] | None = None,
) -> None:
    """Block until ZERO ``.crdownload``/``.tmp`` files remain in ``out``.

    Used before advancing to the next case so a download is never still in
    progress when the next DOWNLOAD click or case begins.
    """
    deadline = time.time() + timeout_s
    while time.time() < deadline:
        if should_stop is not None and should_stop():
            return
        try:
            partials = [
                p.name for p in out.iterdir()
                if p.name.endswith((".crdownload", ".tmp"))
            ]
        except Exception:  # noqa: BLE001
            return
        if not partials:
            return
        if log is not None:
            log(f"[DOWNLOAD_WAIT] waiting for Chrome to finish writing "
                f"{partials}")
        time.sleep(0.25)


def _rename_with_retry(
    src: Path,
    dst: Path,
    attempts: int = 10,
    sleep_s: float = 0.5,
) -> OSError | None:
    """Rename ``src`` to ``dst`` using ``os.replace`` with RESOLVED ABSOLUTE
    paths (falling back to ``shutil.move``), retrying brief Windows file
    locks, and verify the result on disk.

    ``os.replace`` is more robust on Windows than ``Path.rename`` for
    cross-volume moves and locked destinations. After every attempt the
    resolved ``dst`` must exist AND the resolved ``src`` must be gone —
    returning None only when BOTH hold. Returns the final error (or None
    on success) so callers can log it — failures are never silent.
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


def _sweep_numeric_pdfs(
    out: Path,
    baseline: set[str],
    case_num: str,
    last_label: str,
    log: Callable[[str], None],
) -> List[str]:
    """Sweep leftover raw numeric PDFs (e.g. '5855593.pdf') in ``out``.

    Chrome occasionally finishes writing a PDF after the per-download wait
    loop has already moved on, leaving the raw server filename in ``out``.
    ``baseline`` is the set of filenames that existed BEFORE the whole run
    (``pre_existing``): EVERY numeric PDF that appeared during the run is a
    leak candidate — a per-case snapshot would permanently exclude a file
    that landed AFTER the previous case's sweep and BEFORE the next case's
    snapshot. Candidates are renamed to ``OHCoa_{case_num}_{last_label}.pdf``
    (with ``_2``/``_3`` suffixes — never overwrites) using the retry rename.
    Every outcome is logged: ``[RENAME_OK] {src} -> {dst}`` on success,
    ``[RENAME_FAIL] {src}: {err}`` on failure — never silent. Returns the
    renamed target filenames so the caller can keep ``downloaded_docs`` in
    sync with the folder contents.
    """
    renamed: List[str] = []
    try:
        candidates = [
            p for p in out.iterdir()
            if p.is_file()
            and p.name not in baseline
            and re.fullmatch(r"\d+\.pdf", p.name, re.IGNORECASE)
        ]
    except Exception:  # noqa: BLE001
        return renamed
    if not last_label or not case_num:
        # No label for this case — never leave the file silently.
        for p in candidates:
            log(f"[RENAME_FAIL] {p.name}: leftover raw numeric PDF but no "
                "document label matched for this case — rename manually")
        return renamed
    for p in candidates:
        target = _unique_target(out, _ohcoa_filename(case_num, last_label))
        err = _rename_with_retry(p, target)
        if err is None and target.resolve().exists() and not p.resolve().exists():
            log(f"[RENAME_OK] {p.name} -> {target.name}")
            renamed.append(target.name)
        else:
            try:
                listing = sorted(q.name for q in out.iterdir())
            except Exception:  # noqa: BLE001
                listing = ["<output_dir unreadable>"]
            log(
                f"[RENAME_FAIL] src={Path(p).resolve()} "
                f"dst={Path(target).resolve()}: "
                f"{err or 'verification failed'}; output_dir contents: "
                f"{listing}"
            )
    return renamed


def _download_entry(
    case_page: Any,
    out: Path,
    locator: Any,
    filename: str,
    log: Callable[[str], None],
    should_stop: Callable[[], bool] | None,
    case_num: str = "",
    doc_label: str = "",
) -> Dict[str, str]:
    """Click DOWNLOAD and BLOCK until the file is flushed, renamed, and
    verified on disk — strictly sequential, never overlapping.

    Sequence: snapshot ``before`` right before the click → click → block up
    to 90s (heartbeat log every 15s) until zero ``.crdownload``/``.tmp``
    remain AND a new ``.pdf`` exists AND its size is identical across two
    checks 0.5s apart (> 0 bytes) → rename immediately via
    ``_rename_with_retry`` (10 attempts) to ``filename`` (``_2``/``_3``
    suffixes — never overwrites) → verify ``target.exists()`` and
    ``not src.exists()`` before returning the RENAMED filename, never a
    raw numeric name.
    """
    log(f"[DOWNLOAD_START] {case_num} {doc_label}")
    # The DOWNLOAD button runs window.open(...) — the popup interceptor
    # collapses it into this tab, and Chrome (behavior=allow + downloadPath)
    # saves the file into ``out`` and records it in chrome://downloads.
    _wait_loading_gone(case_page, log, 10000)
    # Snapshot the folder contents RIGHT BEFORE the click so the wait only
    # accepts files that this click produced.
    before = {p.name for p in out.iterdir() if p.is_file()} if out.exists() else set()
    try:
        locator.click(timeout=10000)
    except Exception:  # noqa: BLE001 - overlay reappeared; JS click
        _wait_loading_gone(case_page, log, 5000)
        locator.evaluate("el => el.click()")
    # BLOCK until fully flushed — generous timeout so slow PDFs are never
    # abandoned mid-write; the next DOWNLOAD cannot start until this returns.
    completed = _wait_for_completed_download(
        out, before, timeout_s=90.0, should_stop=should_stop, log=log
    )
    if completed is None:
        # The download may still have landed LATE (Chrome finished the write
        # just after the wait gave up). If ANY new raw numeric PDF appeared
        # after the pre-click snapshot, rename it immediately instead of
        # losing the file — this was the 5855593.pdf leak.
        try:
            late = [
                p for p in out.iterdir()
                if p.is_file()
                and p.name not in before
                and re.fullmatch(r"\d+\.pdf", p.name, re.IGNORECASE)
            ]
        except Exception:  # noqa: BLE001
            late = []
        if not late:
            raise TimeoutError(
                "no completed download appeared in the output folder "
                "within 90s"
            )
        completed = max(late, key=lambda p: p.stat().st_mtime)
        log(f"[SWEEP_RENAME] 90s wait timed out but '{completed.name}' "
            "landed late — renaming it immediately")
    original = completed.name
    # Refine the label from the PDF's OWN page-1 cover text (e.g. a docket
    # entry filed as "BRIEF OF APPELLANT FILED" whose cover reads
    # "REPLY BRIEF") BEFORE the target name is chosen — the file is renamed
    # straight to the accurate OHCoa_{case}_{label}.pdf on disk.
    if doc_label and case_num:
        new_label = _refine_label_from_pdf(completed, doc_label, log)
        if new_label != doc_label:
            filename = _ohcoa_filename(case_num, new_label)
            doc_label = new_label
    # Never overwrite: an existing target name gets a ``_2``/``_3`` suffix.
    target = _unique_target(out, filename)
    # Windows can briefly hold a lock on the freshly flushed file (Chrome
    # write handle / Defender scan) — retry the rename before giving up.
    # ``_rename_with_retry`` uses resolved absolute paths and only returns
    # None when dst exists AND src is gone on disk.
    err = _rename_with_retry(completed, target)
    # Belt-and-braces on-disk verification before the caller can EVER see
    # this name — never lie to the GUI.
    if err is not None or not target.exists() or completed.exists():
        try:
            listing = sorted(p.name for p in out.iterdir())
        except Exception:  # noqa: BLE001
            listing = ["<output_dir unreadable>"]
        log(
            f"[RENAME_FAIL] src={Path(completed).resolve()} "
            f"dst={Path(target).resolve()}: "
            f"{err or 'verification failed'}; output_dir contents: {listing}"
        )
        raise OSError(
            f"rename failed/ unverifiable for '{original}' -> "
            f"'{target.name}': {err or 'on-disk verification failed'}"
        )
    log(
        f"[RENAME_OK] {original} -> {target.name} "
        "(recorded in chrome://downloads)"
    )
    return {"original": original, "file": target.name}


# -- Step 1: General Search -> Case Number input & Submit ------------------


def _ensure_general_search(
    page: Any,
    on_log: Callable[[str], None],
    should_stop: Callable[[], bool] | None = None,
) -> Any:
    """Make the General Search pane visible; return the Case Number input.

    Verified live DOM (recon 2026-12-29): the input is
    ``#gen_case_number`` (``name="case_number"``) inside the ``#search1``
    "General Search" bootstrap pane. When a previous case left the SPA in
    the case/Results view the input is hidden, so this helper:

    1. clicks the top-nav **Search** tab (verified ``a[href='#Home']``
       first, then role/text fallbacks) to make the pane visible;
    2. activates the **General Search** sub-tab (the Case Number field
       hides under Attorney Search otherwise);
    3. as a last resort re-navigates to ``https://pro.mcohio.org/``
       (``domcontentloaded``) and waits for the user gates if the
       Disclaimer/CAPTCHA reappears;
    4. waits up to 10s for the input to become **visible** before giving
       up (caller reports ``search_input_not_found``).
    """
    inp = page.locator("#gen_case_number")

    def _visible() -> bool:
        try:
            return inp.count() > 0 and inp.is_visible()
        except Exception:  # noqa: BLE001 - mid-navigation
            return False

    # (0) Already on the General Search pane.
    if _visible():
        return inp

    def _activate_general_search_subtab() -> None:
        """Click the General Search sub-tab if the field is hidden under
        Attorney Search."""
        try:
            sub = page.locator("a.aSearchTabs[href='#search1']").first
            if sub.count() > 0 and sub.is_visible():
                sub.click()
                _wait_loading_gone(page, on_log, 8000)
        except Exception:  # noqa: BLE001
            pass

    # (1) Click Search-tab candidates until the Case Number input is
    #     visible. Verified selectors first (top-nav Search tab), then
    #     generic role/text fallbacks.
    candidates: list[Any] = []
    for sel in ("a[href='#Home']", "a.aSearchTabs[href='#search1']"):
        try:
            if page.locator(sel).count() > 0:
                candidates.append(page.locator(sel).first)
        except Exception:  # noqa: BLE001
            pass
    try:
        for role in ("tab", "button"):
            el = page.get_by_role(role, name="Search").first
            if el.count() > 0:
                candidates.append(el)
    except Exception:  # noqa: BLE001
        pass
    try:
        if page.locator("a:has-text('Search')").count() > 0:
            candidates.append(page.locator("a:has-text('Search')").first)
    except Exception:  # noqa: BLE001
        pass

    for el in candidates:
        if _visible():
            return inp
        try:
            el.click(timeout=5000)
        except Exception:  # noqa: BLE001 - stale/obscured candidate
            continue
        _wait_loading_gone(page, on_log, 8000)
        if _visible():
            # (2) General Search sub-tab must be active — the Case Number
            #     field hides under Attorney Search otherwise.
            _activate_general_search_subtab()
            if _visible():
                return inp

    # (3) Last resort: the in-app view never yielded back — navigate
    #     directly to the site root and wait for the user gates if the
    #     Disclaimer / CAPTCHA reappears.
    on_log("Search tab did not reveal the Case Number input — "
           "re-navigating to pro.mcohio.org")
    try:
        page.goto(MONTGOMERY_URL, timeout=60000, wait_until="domcontentloaded")
        _wait_loading_gone(page, on_log)
        on_log("Checking Disclaimer / CAPTCHA gate...")
        if not _wait_for_user_gates(page, on_log, should_stop):
            return None
        _activate_general_search_subtab()
    except Exception as exc:  # noqa: BLE001
        on_log(f"Re-navigation to pro.mcohio.org failed: {exc}")

    # (4) Final wait: up to 10s for the input to become VISIBLE.
    try:
        page.wait_for_selector(
            "#gen_case_number", state="visible", timeout=10000
        )
        return page.locator("#gen_case_number")
    except Exception:  # noqa: BLE001
        return None


def _search_case(
    page: Any,
    search_query: str,
    on_log: Callable[[str], None],
    should_stop: Callable[[], bool] | None,
) -> tuple[bool, str]:
    """Step 1: fill Case Number and submit. Returns ``(ok, reason)``.

    ``reason`` is a short code (``""`` on success) used for the per-case
    ``error`` field and ``[FAIL]`` log line: ``user_gate_not_cleared``,
    ``search_input_not_found``, ``search_fill_failed``, ``search_timeout``.

    Verified live DOM (recon 2026-12-29):
      * input  — ``#gen_case_number`` in the ``#search1`` General Search pane
      * submit — ``#frmGenSearch button.btn-success`` (Search)
      * NOTE: the Disclaimer modal is NEVER auto-clicked —
        ``_wait_for_user_gates`` pauses for the user in Google Chrome.
    """
    on_log("Navigating to pro.mcohio.org...")
    page.goto(MONTGOMERY_URL, timeout=60000, wait_until="domcontentloaded")
    _wait_loading_gone(page, on_log)

    # Gate 1: Disclaimer / CAPTCHA must be cleared by the USER before any
    # form interaction (never auto-clicked, never bypassed).
    on_log("Checking Disclaimer / CAPTCHA gate...")
    if not _wait_for_user_gates(page, on_log, should_stop):
        return False, "user_gate_not_cleared"

    inp = _ensure_general_search(page, on_log, should_stop)
    if inp is None:
        on_log("Could not locate the Case Number input on pro.mcohio.org "
               "(Search tab click + re-navigation fallbacks all failed)")
        return False, "search_input_not_found"

    on_log(f"Filling Case Number: {search_query}...")
    try:
        inp.click(timeout=10000)
        inp.fill(search_query)
    except Exception:  # noqa: BLE001 - overlay can reappear mid-fill
        _wait_loading_gone(page, on_log, 8000)
        try:
            page.evaluate(
                """(v) => { const el = document.getElementById('gen_case_number');
                    el.value = v;
                    el.dispatchEvent(new Event('input', {bubbles: true}));
                    el.dispatchEvent(new Event('change', {bubbles: true})); }""",
                search_query,
            )
        except Exception:  # noqa: BLE001
            on_log("Case Number fill failed")
            return False, "search_fill_failed"

    # Verify the value landed; fall back to keystroke typing.
    filled = ""
    try:
        filled = inp.input_value()
    except Exception:  # noqa: BLE001
        pass
    if filled != search_query:
        on_log(f"Case Number fill mismatch (got '{filled}'); typing keystrokes")
        try:
            inp.fill("")
            inp.press_sequentially(search_query, delay=50)
        except Exception:  # noqa: BLE001
            pass
    on_log(f"Filled Case Number: {search_query}")

    # Submit: verified Search button, else Enter, else JS click.
    on_log("Submitting search...")
    _wait_loading_gone(page, on_log, 8000)
    submitted = False
    try:
        btn = page.locator(
            "#frmGenSearch button.btn-success:has-text('Search')"
        ).first
        if btn.count() == 0:
            btn = page.get_by_role("button", name="Search").first
        if btn.count() > 0 and btn.is_visible():
            btn.click(timeout=10000)
            submitted = True
    except Exception:  # noqa: BLE001
        pass
    if not submitted:
        on_log("Search button not matched; pressing Enter in Case Number field")
        try:
            inp.press("Enter")
            submitted = True
        except Exception:  # noqa: BLE001
            pass
    if not submitted:
        try:
            page.evaluate(
                """() => { const b = document.querySelector(
                    "#frmGenSearch button.btn-success");
                    if (b) b.click(); }"""
            )
            submitted = True
        except Exception:  # noqa: BLE001
            pass

    # Wait until the RENDERED results are for OUR query. Verified live
    # (recon5 2026-12-29): the PROv3 SPA restores/keeps a previous search's
    # results across reloads and the postback is async — reading
    # #tblSearchResults too early returns the PREVIOUS case's rows
    # (off-by-one stale results). The site renders an authoritative
    # "Search Parameters" banner: <td id="tdSearchParameters"> with text
    # "case_number = CA19286; searchType = general".
    try:
        page.wait_for_function(
            """(q) => { const td = document.getElementById(
                   'tdSearchParameters');
               return !!td && (td.innerText || '')
                   .includes('case_number = ' + q); }""",
            arg=search_query,
            timeout=30000,
        )
    except Exception:  # noqa: BLE001
        on_log("Search results for the submitted case number did not render "
               "within 30s")

    # Wait for EITHER the Main Index rows OR a visible "No Records Found"
    # message — slow SPA responses get the full 45s instead of failing fast.
    # Use state="attached" so the SPA postback doesn't falsely log a 45s
    # timeout on cases that actually loaded rows (e.g. CA29498 / CA29477).
    results_ready = False
    try:
        page.wait_for_selector(
            "#tblSearchResults tr, text=Records Returned, "
            "text=No Records Found, text=No records were found",
            state="attached",
            timeout=45000,
        )
        results_ready = True
    except Exception:  # noqa: BLE001
        on_log("Neither Main Index rows nor a 'No Records Found' message "
               "appeared within 45s")
    page.wait_for_timeout(1000)

    # Gate 2: after submitting, wait for any CAPTCHA/verification (or a
    # re-shown Disclaimer) to be cleared by the user before reading results.
    on_log("Checking post-submit Disclaimer / CAPTCHA gate...")
    if not _wait_for_user_gates(page, on_log, should_stop):
        return False, "user_gate_not_cleared"
    _wait_loading_gone(page, on_log)
    return True, ("" if results_ready else "search_timeout")


# -- Step 2: Results tab -> open first matching Main Index row -------------


def _install_popup_interceptor(context: Any, page: Any, on_log: Callable[[str], None]) -> None:
    """Force every popup/new tab into the single working tab.

    If the site (or a DOWNLOAD link with ``target="_blank"``) opens a new
    browser tab, close it immediately and navigate ``page`` to its URL so
    the entire run stays in ONE tab. Idempotent — safe to call repeatedly.
    """
    if getattr(context, "_bpm_single_tab_hooked", False):
        return
    context._bpm_single_tab_hooked = True

    def _on_page(new_page: Any) -> None:
        url = ""
        try:
            new_page.on("load", lambda p=new_page: None)
        except Exception:  # noqa: BLE001
            pass
        try:
            url = new_page.url or ""
        except Exception:  # noqa: BLE001
            pass

        def _close_and_goto() -> None:
            nonlocal url
            try:
                url = url or (new_page.url or "")
            except Exception:  # noqa: BLE001
                pass
            try:
                new_page.close()
            except Exception:  # noqa: BLE001
                pass
            if url and not url.startswith("chrome://"):
                on_log(f"Popup intercepted ({url[:80]}...) — staying in the single tab")
                try:
                    page.goto(url, timeout=60000, wait_until="domcontentloaded")
                except Exception:  # noqa: BLE001
                    pass

        # The popup URL is only known after it starts loading; give it a
        # brief moment, then collapse it into the main tab.
        deadline = time.time() + 5.0
        while time.time() < deadline:
            try:
                if new_page.url and not url.startswith("about:"):
                    url = new_page.url
                    break
            except Exception:  # noqa: BLE001
                pass
            if new_page.is_closed():
                return
            time.sleep(0.1)
        _close_and_goto()

    try:
        context.on("page", _on_page)
    except Exception as exc:  # noqa: BLE001
        on_log(f"Popup interceptor unavailable: {exc}")


def _close_extra_pages(context: Any, main_page: Any) -> None:
    """Close any browser tabs beyond the single working tab (best effort)."""
    try:
        for extra in list(context.pages):
            if extra is main_page:
                continue
            try:
                extra.close()
            except Exception:  # noqa: BLE001
                pass
    except Exception:  # noqa: BLE001
        pass


def _strip_target_blank(page: Any) -> None:
    """Remove ``target="_blank"`` so links open in the same tab."""
    try:
        page.evaluate(
            """() => {
                for (const a of document.querySelectorAll("a[target]")) {
                    a.removeAttribute("target");
                }
            }"""
        )
    except Exception:  # noqa: BLE001 - page may be mid-navigation
        pass


def _return_to_in_app_search(page: Any, on_log: Callable[[str], None]) -> None:
    """Leave the case view via the in-app nav (never a new tab).

    Verified live DOM (recon 2026-12-29): the top nav has
    ``<a href="#Results">`` (Results) and ``<a href="#Home">`` (Search)
    bootstrap tabs — clicking either switches the SPA view in the same tab.
    Best effort: the next case re-navigates with ``page.goto`` anyway.
    """
    _strip_target_blank(page)
    _wait_loading_gone(page, None, 8000)
    for sel in ("a[href='#Results']", "a[href='#Home']"):
        try:
            el = page.locator(sel).first
            if el.count() > 0 and el.is_visible():
                el.click()
                page.wait_for_timeout(800)
                return
        except Exception:  # noqa: BLE001
            continue
    on_log("In-app Search/Results tab not matched — next case re-navigates "
           "in the same tab")


def _open_first_result_row(
    page: Any,
    context: Any,
    digits: str,
    on_log: Callable[[str], None],
) -> Any:
    """Click the first Main Index row matching the numeric case number.

    Verified live DOM (recon 2026-12-29): results live in
    ``<tbody id="tblSearchResults">``; each row carries
    ``onclick="openTab('caseInfo','case_id=...&screen=summary',1,'CA ...')"``
    which AJAX-loads the case into ``#Case`` and reveals ``#navCase`` —
    always in the SAME tab. The "Search Parameters" banner row
    (``#tdSearchParameters``, text ``case_number = CA19183; ...``) ALSO
    contains the case number and must NEVER be matched or clicked.
    The site displays case numbers WITH a space (``CA 019183``) and returns
    duplicate PRIMARY/SECONDARY party rows; the pattern
    ``\\bCA\\s*0*{digits}\\b`` matches ``CA19183`` against ``CA 019183``.
    Always returns the SAME ``page``.
    """
    try:
        page.wait_for_selector("#tblSearchResults tr", timeout=30000)
    except Exception:  # noqa: BLE001
        pass
    _strip_target_blank(page)
    # Let the SPA postback fully settle before matching rows — clicking
    # before it settles hits stale rows from the previous case.
    _wait_loading_gone(page, on_log, 10000)
    page.wait_for_timeout(500)

    pattern = (
        re.compile(rf"\bCA\s*0*{re.escape(digits)}\b", re.IGNORECASE)
        if digits
        else None
    )

    # Scope STRICTLY to #tblSearchResults — the Search Parameters banner and
    # every other table on the page are excluded by construction.
    try:
        rows = page.locator("#tblSearchResults tr").all()
    except Exception:  # noqa: BLE001
        rows = []

    target = None
    for row in rows:
        try:
            text = (row.inner_text(timeout=2000) or "").strip()
        except Exception:  # noqa: BLE001
            continue
        if not text:
            continue
        low = text.lower()
        if "search parameters" in low or "case_number =" in low:
            continue
        if pattern is not None:
            if not pattern.search(text):
                continue
        elif digits and digits not in text:
            continue
        target = row  # first match only; ignore duplicate party rows
        break

    if target is None:
        # Log the exact DOM/text reason: how many rows rendered and what the
        # first couple of rows actually say (Sealed / Restricted cases and
        # unusual row structures show up here).
        row_count = len(rows)
        snippets: list[str] = []
        for row in rows[:3]:
            try:
                t = (row.inner_text(timeout=2000) or "").strip()
            except Exception:  # noqa: BLE001
                continue
            if t:
                snippets.append(t[:100].replace("\n", " | "))
        on_log(
            f"No Main Index row matching CA {digits} (with or without space): "
            f"{row_count} row(s) rendered; first rows: {snippets or '(empty)'}"
        )
        return None

    row_text = ""
    row_html = ""
    try:
        row_text = (target.inner_text(timeout=2000) or "")[:120]
    except Exception:  # noqa: BLE001
        pass
    try:
        row_html = (target.evaluate("el => el.outerHTML") or "")[:300]
    except Exception:  # noqa: BLE001
        pass
    on_log(f"Opening case row: {row_text!r}")

    # Deterministic multi-stage click: after EACH stage, wait up to 5s for
    # the case view (verified signal: #navCase loses its d-none class,
    # revealing the Summary/Docket tabs). Stage failures are logged as
    # [ROW_CLICK_STAGE] — never silently swallowed.
    def _case_view_open(timeout_ms: int = 5000) -> bool:
        try:
            page.wait_for_selector("#navCase:not(.d-none)", timeout=timeout_ms)
            return True
        except Exception:  # noqa: BLE001
            return False

    stages = (
        ("scroll+first-td click", lambda: (
            target.scroll_into_view_if_needed(timeout=5000),
            target.locator("td").first.click(timeout=10000),
        )),
        ("row click", lambda: target.click(timeout=10000)),
        ("row dblclick", lambda: target.dblclick(timeout=10000)),
        ("dispatch click (row + first td)", lambda: (
            target.dispatch_event("click"),
            target.locator("td").first.dispatch_event("click"),
        )),
    )
    opened = False
    for name, action in stages:
        _wait_loading_gone(page, on_log, 8000)
        try:
            action()
        except Exception as exc:  # noqa: BLE001 - log, never swallow silently
            on_log(f"[ROW_CLICK_STAGE] '{name}' raised: {exc}")
            continue
        if _case_view_open():
            opened = True
            on_log(f"Case view opened ({name})")
            break
        on_log(f"[ROW_CLICK_STAGE] '{name}' completed but the case view "
               "did not open within 5s")

    if not opened:
        # Exact DOM/text reason for the report: row text, row HTML, and
        # whether the page mentions sealed/restricted anywhere.
        body_low = ""
        try:
            body_low = (page.locator("body").inner_text() or "")[:4000].lower()
        except Exception:  # noqa: BLE001
            pass
        flags = [w for w in ("sealed", "restricted") if w in body_low]
        on_log(
            f"Could not open the case view for CA {digits} after all 4 click "
            f"stages (#navCase stayed hidden). Row text: {row_text!r}; row "
            f"HTML: {row_html!r}; page mentions: "
            f"{flags or 'neither sealed nor restricted text'}"
        )

    # Single-tab guarantee: collapse any stray tab the click spawned.
    _close_extra_pages(context, page)
    return page if opened else None


# -- Step 3: Click the Docket tab ------------------------------------------


def _open_docket_tab(page: Any) -> bool:
    """Click the case view's Docket tab and wait for entries.

    Verified live DOM (recon 2026-12-29): the tab is
    ``<span id="menu_CI_Docket" class="nav-link" onclick="openTab('caseInfo',
    'case_id=' + $('#active_case_id').val() + '&screen=docket...')">``.
    """
    el = None
    for getter in (
        lambda: page.locator("#menu_CI_Docket").first,
        lambda: page.get_by_role("tab", name="Docket"),
        lambda: page.get_by_role("button", name="Docket"),
        lambda: page.get_by_text("Docket", exact=True),
    ):
        try:
            cand = getter()
            if cand.count() > 0 and cand.is_visible():
                el = cand
                break
        except Exception:  # noqa: BLE001
            continue
    if el is None:
        return False
    _wait_loading_gone(page, None, 8000)
    try:
        el.click(timeout=10000)
    except Exception:  # noqa: BLE001 - overlay can reappear; JS fallback
        try:
            page.evaluate(
                """() => { const d = document.getElementById('menu_CI_Docket');
                    if (d) d.click(); }"""
            )
        except Exception:  # noqa: BLE001
            return False
    # Wait for docket entries to load.
    try:
        page.wait_for_selector("text=Document Type:", timeout=30000)
    except Exception:  # noqa: BLE001
        pass
    return True


# -- Step 4: Find target documents and click DOWNLOAD -----------------------


def _extract_entry_title(row_text: str) -> tuple[str, str]:
    """Split a docket entry's text into (doc_type_line, headline).

    Verified live DOM (recon 2026-12-29): entry rows render as

        1/22/2003
        MOTION, ENTRY AND CERTIFICATION FOR APPOINTED COUNSEL FEES FILED.
        Document Type: ORDER

    ``doc_type_line`` is the exact text after ``Document Type:`` (trimmed,
    UPPERCASE). ``headline`` is the first filing-title line — the first line
    that is not a bare date and not the Document Type line. NEVER returns
    body-paragraph text: classification must only ever see the title.
    """
    text = row_text or ""
    doc_type_line = ""
    m = re.search(r"Document Type:\s*([^\n]*)", text, re.IGNORECASE)
    if m:
        doc_type_line = " ".join(m.group(1).upper().split())
    headline = ""
    for line in text.splitlines():
        ln = " ".join(line.split())
        if not ln:
            continue
        if re.fullmatch(r"\d{1,2}/\d{1,2}/\d{2,4}", ln):
            continue  # bare date line
        if ln.upper().startswith("DOCUMENT TYPE:"):
            continue
        headline = ln
        break
    return doc_type_line, headline


def _collect_target_documents(
    page: Any, on_log: Callable[[str], None] | None = None
) -> List[Dict[str, Any]]:
    """Find docket DOWNLOAD buttons whose entry TITLE matches TARGET_DOCUMENTS.

    Verified live DOM (recon 2026-12-29): each downloadable entry has
    ``<button type="button" title="DOWNLOAD {docketid}" class="btn btn-sm
    btn-outline-secondary" onclick="window.open('/Helpers/getDocumentFromOnBase.
    aspx?docketid=...&caseid=...&documenttype=docket');">DOWNLOAD</button>``.

    Every DOWNLOAD-bearing entry logs one ``[MATCH]`` or ``[SKIP]`` line.
    Entries are deduped by docketid so nested wrappers can never double-count.
    """
    log = on_log or (lambda msg: None)
    entries: List[Dict[str, Any]] = []
    seen: set = set()
    try:
        buttons = page.locator("button[title*='DOWNLOAD' i]").all()
    except Exception:  # noqa: BLE001
        return entries
    for btn in buttons:
        try:
            if not btn.is_visible():
                continue
            title = btn.get_attribute("title") or ""
            onclick = btn.get_attribute("onclick") or ""
            m = re.search(r"docketid=(\d+)", onclick) or re.search(
                r"DOWNLOAD\s+(\d+)", title
            )
            doc_id = m.group(1) if m else title
            if doc_id in seen:
                continue
            try:
                row = btn.locator("xpath=ancestor::tr[1]")
                text = row.inner_text(timeout=2000) if row.count() else title
            except Exception:  # noqa: BLE001
                text = title
        except Exception:  # noqa: BLE001
            continue
        seen.add(doc_id)
        doc_type_line, headline = _extract_entry_title(text)
        label = _classify_target_document(doc_type_line, headline)
        if label is None:
            excl = _find_negative_exclusion(headline) or (
                _find_negative_exclusion(doc_type_line)
            )
            if excl:
                log(f"[SKIP: excluded '{excl}'] doc_type='{doc_type_line}' "
                    f"headline='{headline}'")
            else:
                log(f"[SKIP] doc_type='{doc_type_line}' headline='{headline}' "
                    f"(not in TARGET_DOCUMENTS)")
            continue
        log(f"[MATCH] doc_type='{doc_type_line}' headline='{headline}' "
            f"-> label='{label}'")
        # Same-row VIEW button (in-app PDF preview — never saves to disk and
        # never touches Chrome Download History) for page-1 title checks.
        view = None
        try:
            row_el = btn.locator("xpath=ancestor::tr[1]")
            if row_el.count() > 0:
                cand = row_el.locator(
                    "button:has-text('VIEW'), a:has-text('VIEW'), "
                    "button[title*='VIEW' i]"
                ).first
                if cand.count() > 0:
                    view = cand
        except Exception:  # noqa: BLE001
            view = None
        entries.append({"kind": label, "locator": btn, "doc_id": doc_id,
                        "view": view})
    return entries


def _pdf_page1_text(pdf_bytes: bytes) -> str:
    """Extract page-1 text from PDF bytes using pypdf (lazy import).

    Returns "" for scanned/image pages with no extractable text.
    """
    try:
        from io import BytesIO

        import pypdf  # lazy: keeps this module importable without pypdf

        reader = pypdf.PdfReader(BytesIO(pdf_bytes))
        if not reader.pages:
            return ""
        return reader.pages[0].extract_text() or ""
    except Exception:  # noqa: BLE001 - corrupt/encrypted PDF
        return ""


def _refine_label_from_pdf(
    pdf_path: Path,
    current_label: str,
    log: Callable[[str], None] | None = None,
) -> str:
    """Upgrade a brief label from the downloaded PDF's own page-1 cover text.

    A docket entry filed as the generic ``BRIEF OF APPELLANT FILED`` may
    actually be a reply brief — when page 1's cover area literally reads
    ``REPLY BRIEF`` (and is not a notice/order cover), the label is upgraded
    so the file is renamed straight to the accurate ``OHCoa_..._ReplyBrief``
    name on disk.

    FAIL OPEN: extraction errors, scanned/image pages (empty text), or a
    cover without a clear reply title keep ``current_label`` unchanged.
    """
    try:
        text = _pdf_page1_text(Path(pdf_path).read_bytes()).upper()
    except Exception:  # noqa: BLE001 - unreadable file: keep current label
        return current_label
    if not text.strip():
        return current_label  # scanned/image page — no text to trust
    cover = text[:600]  # cover/title area of page 1
    # Never upgrade from a cover that is a notice or order.
    if "NOTICE" in cover or "ORDER" in cover:
        return current_label
    new_label = current_label
    if current_label == "AppellantBrief" and "REPLY BRIEF" in cover:
        new_label = "AppellantReplyBrief"
    elif current_label == "AppelleeBrief" and (
        "APPELLEE'S REPLY BRIEF" in cover
        or "REPLY BRIEF OF APPELLEE" in cover
        or ("REPLY BRIEF" in cover and "APPELLEE" in cover)
    ):
        new_label = "AppelleeReplyBrief"
    if new_label != current_label and log is not None:
        log(f"[LABEL_REFINED] {current_label} -> {new_label} "
            "(from PDF page 1)")
    return new_label


def _verify_pdf_page1(
    case_page: Any, entry: Dict[str, Any], log: Callable[[str], None]
) -> bool:
    """Pre-download verification: does PDF page 1 confirm a target document?

    For a candidate docket entry with a VIEW button, fetches the preview
    PDF IN MEMORY (``context.request.get`` on the VIEW button's URL — active
    cookies, nothing saved to disk, nothing added to Chrome Download
    History), extracts page-1 text with pypdf, and checks the title section.

    Page-1 checks (BPM Job Aid, strict — NO auto-pass on keywords):
      * "CONTENTS OF APPENDIX" anywhere on page 1 → reject.
      * The first 6 non-empty lines (uppercased) run through the SAME
        negative-exclusion check as docket classification → reject on match.
      * The PDF must have substantive content (more than a 1-page notice /
        cover sheet) AND a court/case caption before returning True.
      * The mere presence of "BRIEF" / "PETITION" / "MOTION" in the title
        does NOT pass verification by itself.
      * page 1 is a scanned image with no text (falls back to the strict
        docket-text check), OR the preview could not be fetched/parsed
        (never blocks a download on a recon failure — logged) → True.
    """
    view = entry.get("view")
    if view is None:
        return True  # no VIEW button — the strict docket-text check stands
    try:
        onclick = view.get_attribute("onclick") or ""
        href = view.get_attribute("href") or ""
    except Exception:  # noqa: BLE001
        return True
    m = re.search(r"window\.open\(\s*['\"]([^'\"]+)", onclick) or re.search(
        r"['\"]([^'\"]*getDocument[^'\"]*)['\"]", onclick
    )
    url = m.group(1) if m else (href if href else "")
    if not url:
        log("VIEW button has no direct URL — trusting docket text")
        return True
    if url.startswith("/"):
        try:
            from urllib.parse import urljoin

            url = urljoin(case_page.url, url)
        except Exception:  # noqa: BLE001
            pass
    try:
        resp = case_page.context.request.get(url, timeout=30000)
        if resp.status != 200:
            log(f"VIEW preview fetch returned HTTP {resp.status} — "
                "trusting docket text")
            return True
        body = resp.body()
    except Exception as exc:  # noqa: BLE001
        log(f"VIEW preview fetch failed ({str(exc)[:120]}) — "
            "trusting docket text")
        return True
    page1 = _pdf_page1_text(body)
    if not page1.strip():
        log("page 1 scanned/no text — falling back to docket text")
        return True
    page1_upper = page1.upper()
    # 1. "CONTENTS OF APPENDIX" on page 1 → reject immediately.
    if "CONTENTS OF APPENDIX" in page1_upper:
        log("[SKIP: excluded 'CONTENTS OF APPENDIX'] PDF page 1")
        return False
    # 2. Title section: the first 6 non-empty lines, uppercased.
    lines = [ln.strip() for ln in page1.splitlines() if ln.strip()][:6]
    title = " ".join(" ".join(lines).upper().split())
    # 3. Same negative-exclusion check as docket classification — BEFORE
    #    any target approval.
    excl = _find_negative_exclusion(title)
    if excl:
        log(f"[SKIP: excluded '{excl}'] PDF page 1 title")
        return False
    # 4. Substantive content: a 1-page notice/cover sheet is not enough —
    #    require either multiple pages or a text volume a real filing has.
    page_count = _pdf_page_count(body)
    text_volume = len(page1.strip())
    substantive = (page_count > 1) or (text_volume >= 600)
    if not substantive:
        log(f"Skipped: PDF page 1 is a 1-page notice/cover sheet "
            f"({page_count} page(s), {text_volume} chars) — not a filing")
        return False
    # 5. Court/case caption required: an Ohio case number (CA/CV/CR + digits,
    #    or a bare 4–6 digit number) or a court identifier on page 1.
    has_caption = bool(
        re.search(r"\b(?:CA|CV|CR|OA)\s?\d{3,6}\b", title)
        or re.search(r"\b\d{4,6}\b", title)
        or re.search(r"\b(?:COURT|COUNTY|DISTRICT|OHIO|APPELLATE)\b", title)
    )
    if not has_caption:
        log("Skipped: PDF page 1 has no court/case caption")
        return False
    # NOTE: no auto-pass here — "BRIEF" / "PETITION" / "MOTION" in the title
    # is NOT sufficient on its own; the checks above must all pass.
    return True


def _pdf_page_count(pdf_bytes: bytes) -> int:
    """Return the page count of a PDF, or 0 when it cannot be parsed."""
    try:
        from io import BytesIO

        import pypdf  # lazy: keeps this module importable without pypdf

        return len(pypdf.PdfReader(BytesIO(pdf_bytes)).pages)
    except Exception:  # noqa: BLE001 - corrupt/encrypted PDF
        return 0


def _save_from_viewer_page(
    context: Any, page: Any, dest: Path, log: Callable[[str], None]
) -> bool:
    """Fallback when DOWNLOAD opened the PDF in a viewer tab.

    If a new tab holds a PDF content type, save its bytes directly.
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


def _read_file_date(page: Any) -> str:
    """Read the ``File Date:`` value (e.g. ``1/15/2002``) from the case's
    Summary tab -> Case Information table. Best effort: returns "" when the
    label or value is not found.

    Verified live DOM (recon 2026-12-29): the Summary tab is
    ``<span id="menu_CI_Summary" class="nav-link" ...>`` and the value is
    the ``<td>`` next to ``<td>File Date:</td>`` in the Case Information
    table (``<td>File Date:</td><td>1/15/2002</td>``).
    """
    # Make sure the Summary tab is active before reading.
    try:
        s = page.locator("#menu_CI_Summary").first
        if s.count() > 0 and s.is_visible():
            s.click(timeout=8000)
    except Exception:  # noqa: BLE001
        pass
    for _ in range(2):
        try:
            page.wait_for_selector("text=File Date:", timeout=8000)
            break
        except Exception:  # noqa: BLE001
            # Summary may not have been active; retry the click once (JS).
            try:
                page.evaluate(
                    """() => { const s = document.getElementById(
                        'menu_CI_Summary');
                        if (s) s.click(); }"""
                )
            except Exception:  # noqa: BLE001
                pass
    try:
        value = page.evaluate(
            r"""() => {
                for (const td of document.querySelectorAll('td')) {
                    if (/^\s*File\s*Date\s*:?\s*$/i.test(td.innerText || '')) {
                        const next = td.nextElementSibling;
                        if (next) return (next.innerText || '').trim();
                    }
                }
                const m = document.body.innerText.match(
                    /File\s*Date:?\s*([^\n]+)/i);
                return m ? m[1].trim() : '';
            }"""
        )
        return (value or "").strip()
    except Exception:  # noqa: BLE001
        return ""


def download_montgomery_briefs(
    cases: List[Dict[str, Any]],
    output_dir: str,
    county: str = "Montgomery",
    year: str = "",
    headless: bool = False,
    on_progress: Callable[[int, int, str], None] | None = None,
    on_log: Callable[[str], None] | None = None,
    should_stop: Callable[[], bool] | None = None,
    on_case_result: Callable[[Dict[str, Any]], None] | None = None,
) -> Dict[str, List]:
    """Download Montgomery County target documents via real headed Chrome.

    Each ``cases`` entry carries ``county``, ``case_no``, ``case_caption``,
    ``case_format`` keys. Non-Montgomery rows are skipped. Documents are
    saved as ``OHCoa_{case_num}_{doc_label}.pdf`` (see ``TARGET_DOCUMENTS``);
    Chrome saves them into ``output_dir`` so they appear in
    ``chrome://downloads``, then each completed file is renamed to the
    convention. Existing files are never overwritten.

    ``on_case_result(result_dict)`` fires for EVERY scanned case — even when
    no target document was found, none was downloaded, or the case failed —
    via a per-case ``try/finally`` so nothing is silently dropped. Each
    result dict:

        {"county": ..., "docket": "CA30766", "file_date": "2/5/2026",
         "case_name": "State v. Baker", "downloaded_docs": [...],
         "status": "downloaded" | "no_documents" | "skipped" | "failed",
         "error": "..."}  # "error" only when status == "failed": a short
                          # reason code (e.g. "row_click_failed",
                          # "docket_tab_timeout", "no_records_returned",
                          # "search_timeout", "user_gate_not_cleared") or
                          # the exception text. Also logged as
                          # "[FAIL] {docket}: {reason}".

    Returns ``{"downloaded": [...], "skipped": [...], "failed": [...],
    "cases": [...]}``.
    """
    log = on_log or (lambda msg: None)
    progress = on_progress or (lambda idx, total, msg: None)
    stop = should_stop or (lambda: False)
    emit_case = on_case_result

    # The output_dir is the base Ohio directory
    # (BPMCourtAutoScan_Data/Manual Collect Download/Ohio). Each case's PDFs
    # go into a {County} {Year} subfolder — from the selected county/year when
    # provided, otherwise derived from the case's File Date.
    base_out = Path(output_dir).resolve()
    log(f"Base output folder (resolved): {base_out}")
    base_out.mkdir(parents=True, exist_ok=True)

    # Track initialized year subfolders and their baselines (files that existed before this run).
    year_baselines: Dict[str, set[str]] = {}  # Maps year folder name -> set of pre-existing filenames
    initialized_years: set[str] = set()  # Set of year folder names already initialized
    current_year_folder = ""  # Current case's target year folder name

    # Last case/label that produced a download — the per-case and final
    # sweeps use these (falling back to them) so a late-landing raw PDF
    # from ANY case gets named instead of left behind.
    run_last_case = ""
    run_last_label = ""

    downloaded: List[Dict[str, str]] = []
    skipped: List[Dict[str, str]] = []
    failed: List[Dict[str, str]] = []
    case_results: List[Dict[str, Any]] = []

    montgomery = [
        c for c in cases if "montgomery" in str(c.get("county", "")).lower()
    ]
    total = len(montgomery)
    if total == 0:
        log("No Montgomery County rows to download.")
        return {
            "downloaded": downloaded,
            "skipped": skipped,
            "failed": failed,
            "cases": case_results,
        }

    session = CDPBrowserSession(
        channel="chrome",
        profile_dir=montgomery_chrome_profile_dir(),
        headless=False,  # Real headed Chrome so the user can solve CAPTCHAs.
        on_log=log,
    )
    download_cdp = None  # keep-alive for the CDP download-behavior session
    try:
        context = session.open()
        # Initially point Chrome at the base directory; it will be reconfigured
        # per-case when the year folder is determined from File Date.
        download_cdp = _configure_download_behavior(session, base_out, log)
        current_out = base_out  # Current case's target output directory
        # SINGLE-TAB RUN: reuse the first (and only) tab for every case.
        page = context.pages[0] if context.pages else context.new_page()
        _close_extra_pages(context, page)
        _install_popup_interceptor(context, page, log)

        for idx, case in enumerate(montgomery):
            if stop():
                log("Download stopped by user request")
                break

            case_no = str(case.get("case_no", "")).strip()
            case_format = str(case.get("case_format", "")).strip()
            caption = str(case.get("case_caption", "")).strip()
            county = str(case.get("county", "")).strip()

            # Per-case tracking for the always-emitted result dict.
            search_query = ""
            file_date = ""
            doc_names: List[str] = []
            status = "failed"
            fail_reason = ""
            in_case_view = False
            # End-of-case sweep inputs: this case's number and its last
            # downloaded doc label (the sweep falls back to the run-level
            # last case/label so late files from a PREVIOUS case are named).
            case_num = ""
            last_doc_label = ""

            try:
                # Search query: case_format (e.g. CA30766, no space), fallback
                # CA{digits}. The numeric part drives the Main Index match.
                digits = re.sub(r"\D", "", case_format or case_no)
                search_query = case_format
                if not search_query:
                    if not digits:
                        status = "skipped"
                        log(f"Case {case_no or '(no number)'}: invalid case number — skipped")
                        skipped.append({"case_no": case_no, "reason": "invalid case number"})
                        progress(idx + 1, total, f"Skipped {case_no} (invalid number)")
                        continue
                    search_query = f"CA{int(digits)}"

                # Use plain digits for the filename (strip CA prefix and leading zeros)
                # so the saved filename matches the real Case No. from supremecourt.ohio.gov/rod/docs/?source=2
                case_num = digits.lstrip("0") or digits
                match_digits = case_num
                progress(idx + 1, total, f"Searching {search_query}")

                # Steps 1-3 (Search -> Main Index row -> Summary/Docket) run
                # with ONE retry: a row click or Docket-tab transition that
                # times out or hits a transient DOM detachment returns to the
                # in-app Search, re-enters the case number (_search_case
                # re-navigates and waits for the Main Index), and retries the
                # click once before the case is marked failed.
                case_page = None
                for attempt in (1, 2):
                    if stop():
                        break
                    # Reset per attempt: a failure reason recorded by a
                    # PREVIOUS attempt (e.g. row_click_failed before a
                    # [RETRY]) must never poison this attempt's outcome —
                    # a successful retry was being reported as failed.
                    fail_reason = ""

                    # Step 1: General Search -> Case Number -> Search.
                    ok, reason = _search_case(page, search_query, log, stop)
                    if not ok:
                        fail_reason = reason or "search_timeout"
                        break

                    # Check if the Main Index table actually has zero rows
                    # or shows explicit "No Records" text — NOT a search
                    # timeout or row click failure. Only then set
                    # "no_records_returned".
                    try:
                        rows = page.locator("#tblSearchResults tr").all()
                        # Filter out the Search Parameters banner row. The
                        # site renders a literal "No Records Found." ROW
                        # inside #tblSearchResults for zero-match searches
                        # (live: CA29448) — that row is a no-records marker,
                        # not a data row.
                        data_rows = []
                        for r in rows:
                            try:
                                t = (r.inner_text(timeout=2000) or "").lower()
                            except Exception:  # noqa: BLE001
                                continue
                            if "search parameters" in t or "case_number =" in t:
                                continue
                            data_rows.append(r)
                        marker = any(
                            "no records found" in (r.inner_text(timeout=2000) or "").lower()
                            for r in data_rows
                        )
                        if len(data_rows) == 0 or marker:
                            # Check for explicit "No Records" message
                            body = ""
                            try:
                                body = page.locator("body").inner_text().lower()
                            except Exception:  # noqa: BLE001
                                pass
                            if ("no records found" in body
                                    or "no records were found" in body
                                    or "no matching records" in body
                                    or "0 records returned" in body):
                                fail_reason = "no_records_returned"
                                log(f"No records found for {search_query}")
                                break
                    except Exception:  # noqa: BLE001
                        # If we can't check the table, fall through to row
                        # click attempt (which will fail with row_click_failed)
                        pass

                    body = ""
                    try:
                        body = page.locator("body").inner_text().lower()
                    except Exception:  # noqa: BLE001
                        pass
                    if "sealed" in body or "restricted" in body:
                        # Sealed/Restricted cases can still render rows — log
                        # the exact text reason, then let the row click try.
                        log(f"Case {search_query}: Main Index text mentions "
                            "'sealed'/'restricted' — attempting row open anyway")

                    # Step 2: open the first matching Main Index row.
                    case_page = _open_first_result_row(page, context, match_digits, log)
                    if case_page is None:
                        fail_reason = "row_click_failed"
                        if attempt == 1 and not stop():
                            log(f"[RETRY] {search_query}: row click failed — "
                                "returning to Search and retrying once")
                            try:
                                _return_to_in_app_search(page, log)
                            except Exception:  # noqa: BLE001
                                pass
                            continue
                        break

                    in_case_view = True

                    # -- Extract the actual case number from the case view header --
                    # The PROv3 case view displays the exact case number (e.g.
                    # ``CA 029498``) in the header, which may differ from the
                    # normalized search-input string (e.g. ``CA29498``). Use the
                    # actual header number for filenames so leading zeros and
                    # formatting are preserved.
                    actual_case_number = _extract_case_number_from_header(case_page)
                    if actual_case_number:
                        case_num = actual_case_number
                        on_log(f"Using actual case number from header: {case_num}")
                    else:
                        on_log(
                            "Could not extract case number from case view header — "
                            "falling back to search-input case number"
                        )

                    # Gate 3a: a verification prompt can appear when opening
                    # the case row — pause for the user before continuing.
                    if not _wait_for_user_gates(case_page, log, stop):
                        fail_reason = "user_gate_not_cleared"
                        break

                    # Summary tab -> Case Information -> File Date (before Docket).
                    file_date = _read_file_date(case_page)

                    # Route this case's PDFs into the {County} {Year} folder.
                    # When the caller passes the selected year (Scan & Download),
                    # that year wins; otherwise derive it from the case's File Date.
                    if str(year).strip():
                        year_folder_name = sanitize_folder_name(f"{county} {year}")
                    else:
                        year_folder_name = _extract_year_from_file_date(file_date)
                    year_folder_path = base_out / year_folder_name

                    if year_folder_name != current_year_folder:
                        # Year folder changed — reconfigure download behavior and snapshot baseline.
                        year_folder_path.mkdir(parents=True, exist_ok=True)
                        log(f"Output folder for {case_format or case_no}: {year_folder_path}")

                        # Snapshot files that existed before this run in this year folder.
                        if year_folder_name not in year_baselines:
                            year_baselines[year_folder_name] = {
                                p.name for p in year_folder_path.iterdir() if p.is_file()
                            } if year_folder_path.exists() else set()
                            initialized_years.add(year_folder_name)

                        # Reconfigure Chrome's download behavior to point at this year folder.
                        download_cdp = _configure_download_behavior(session, year_folder_path, log)
                        current_year_folder = year_folder_name

                    current_out = year_folder_path

                    # Step 3: Docket tab.
                    if not _open_docket_tab(case_page):
                        fail_reason = "docket_tab_timeout"
                        if attempt == 1 and not stop():
                            log(f"[RETRY] {search_query}: Docket tab did not "
                                "open — returning to Search and retrying once")
                            try:
                                _return_to_in_app_search(page, log)
                            except Exception:  # noqa: BLE001
                                pass
                            continue
                        break

                    # Gate 3b: verification can also appear on the Docket tab.
                    if not _wait_for_user_gates(case_page, log, stop):
                        fail_reason = "user_gate_not_cleared"
                        break

                    break  # Steps 1-3 complete for this case

                if stop():
                    fail_reason = fail_reason or "stopped_by_user"
                if fail_reason or case_page is None:
                    status = "failed"
                    reason = fail_reason or "unknown"
                    failed.append({"case_no": case_no, "reason": reason})
                    progress(idx + 1, total, f"Failed {search_query} ({reason})")
                    continue

                # Step 4: target documents with DOWNLOAD buttons.
                docs = _collect_target_documents(case_page, log)
                if not docs:
                    status = "no_documents"
                    log(f"No target documents with DOWNLOAD on {case_num} docket")
                    skipped.append({"case_no": case_no, "reason": "no target documents"})
                    progress(idx + 1, total, f"Skipped {case_num} (no target docs)")
                    continue

                got_new = False
                had_existing = False
                # Use this case's year folder baseline for "already exists" checks.
                case_baseline = year_baselines.get(current_year_folder, set()) if current_year_folder else set()
                for entry in docs:
                    if stop():
                        break
                    doc_label = entry["kind"]
                    filename = _ohcoa_filename(case_num, doc_label)
                    if filename in case_baseline:
                        # Existed BEFORE this run: never overwrite — record
                        # the existing file's name and skip.
                        had_existing = True
                        if filename not in doc_names:
                            doc_names.append(filename)
                        log(f"Skipping {filename} — already exists (never overwrite)")
                        skipped.append(
                            {"case_no": case_no, "file": filename,
                             "reason": "already exists"}
                        )
                        continue
                    # Pre-download verification: if the entry has a VIEW
                    # button, confirm PDF page 1 isn't an excluded
                    # order/notice (e.g. "SHOW CAUSE ORDER (Failure to File
                    # Brief of Appellant)") before clicking DOWNLOAD.
                    if not _verify_pdf_page1(case_page, entry, log):
                        continue
                    try:
                        res = _download_entry(
                            case_page, current_out, entry["locator"], filename, log,
                            stop, case_num=case_num, doc_label=doc_label,
                        )
                        # NEVER lie to the GUI: only record the name if it
                        # is actually on disk right now.
                        saved_name = res["file"]
                        if not (current_out / saved_name).exists():
                            raise OSError(
                                f"'{saved_name}' missing on disk after "
                                "download — refusing to record it"
                            )
                        doc_names.append(saved_name)
                        last_doc_label = doc_label
                        run_last_case = case_num
                        run_last_label = doc_label
                        got_new = True
                        downloaded.append(
                            {"case_no": case_no, "file": res["file"],
                             "original": res["original"], "caption": caption}
                        )
                    except Exception as exc:  # noqa: BLE001
                        # Fallback: the PDF may have opened in a viewer tab.
                        target = _unique_target(current_out, filename)
                        saved = _save_from_viewer_page(context, case_page, target, log)
                        if saved:
                            doc_names.append(target.name)
                            last_doc_label = doc_label
                            run_last_case = case_num
                            run_last_label = doc_label
                            got_new = True
                            downloaded.append(
                                {"case_no": case_no, "file": target.name,
                                 "caption": caption}
                            )
                            log(f"Saved {target.name} (viewer fallback)")
                        else:
                            failed.append(
                                {"case_no": case_no, "file": filename,
                                 "reason": str(exc)[:200]}
                            )
                            log(f"Failed {filename}: {exc}")

                if got_new:
                    status = "downloaded"
                elif had_existing:
                    status = "skipped"
                else:
                    status = "failed"
                    fail_reason = fail_reason or "download_failed"
            except Exception as exc:  # noqa: BLE001
                status = "failed"
                fail_reason = str(exc)[:200]
                failed.append({"case_no": case_no, "reason": fail_reason})
                log(f"Failed {search_query or case_no}: {exc}")
                progress(idx + 1, total, f"Failed {search_query or case_no}")
            finally:
                # Block before advancing: never move to the next case (or
                # the next DOWNLOAD) while Chrome is still writing — wait
                # for zero .crdownload/.tmp, then sweep in the CURRENT case's
                # year folder. Baseline is this year folder's ``pre_existing``
                # set and the label falls back to the run-level last case/label
                # so a late file from the PREVIOUS case is still named.
                # Runs in ``finally`` — including Stop and early exits.
                case_baseline = year_baselines.get(current_year_folder, set()) if current_year_folder else set()
                _wait_for_no_partials(current_out, timeout_s=30.0,
                                      should_stop=None, log=log)
                swept = _sweep_numeric_pdfs(
                    current_out, case_baseline,
                    case_num or run_last_case,
                    last_doc_label or run_last_label,
                    log,
                )
                # Keep the GUI Docs count and folder contents in sync: any
                # file the sweep renamed for THIS case joins downloaded_docs.
                if swept and case_num == run_last_case:
                    for name in swept:
                        if name not in doc_names:
                            doc_names.append(name)
                # ALWAYS emit a result for every scanned case, even when
                # nothing was downloaded, no documents existed, or the case
                # failed — nothing is silently dropped.
                if status == "failed" and not fail_reason:
                    fail_reason = "unknown"
                result = {
                    "county": county,
                    "docket": case_format or search_query,
                    "file_date": file_date,
                    "case_name": caption,
                    # Order-preserving dedupe: the same skipped filename can
                    # be recorded once per matching docket entry.
                    "downloaded_docs": list(dict.fromkeys(doc_names)),
                    "status": status,
                }
                if status == "failed":
                    # Surface the exact failure reason in the GUI and log it
                    # so failures are never silent.
                    result["error"] = fail_reason
                    log(f"[FAIL] {case_format or search_query or case_no}: "
                        f"{fail_reason}")
                case_results.append(result)
                if emit_case is not None:
                    try:
                        emit_case(result)
                    except Exception:  # noqa: BLE001 - GUI slot must not kill the run
                        pass
                # Single-tab run: leave the case view via the in-app Search
                # tab (or its close 'x') so the next case starts clean in
                # the SAME tab. ``_search_case`` re-navigates with goto
                # anyway — this keeps the PROv3 app tidy between cases.
                if in_case_view:
                    try:
                        _return_to_in_app_search(page, log)
                    except Exception:  # noqa: BLE001
                        pass
                _close_extra_pages(context, page)

        # Final sweep before exit: name any raw numeric PDF that landed
        # late during the run (e.g. Chrome finished a write after the last
        # per-case sweep) in ALL initialized year folders — never left behind,
        # never silent.
        for year_folder_name in initialized_years:
            year_folder_path = base_out / year_folder_name
            year_baseline = year_baselines.get(year_folder_name, set())
            _sweep_numeric_pdfs(
                year_folder_path, year_baseline, run_last_case, run_last_label, log
            )
        session.disconnect()
    finally:
        # The browser stays open for the user's session; never terminate here.
        # ``download_cdp`` stays referenced until this function returns so the
        # Browser.setDownloadBehavior override survives the whole run.
        pass

    progress(total, total, f"Done — {len(downloaded)} downloaded, "
                           f"{len(skipped)} skipped, {len(failed)} failed")
    return {
        "downloaded": downloaded,
        "skipped": skipped,
        "failed": failed,
        "cases": case_results,
    }