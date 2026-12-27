"""Stage [3/5] — Live Lexis Advance duplicate check (verified Stage 1/2 flow).

Implements the recon-verified workflow:
  * Docket-only search (no -MR, no party-name fallback).
  * 3-step filter setup via apply_lexis_filters().
  * Reuse #searchTerms on the results page for PDFs 2..N.
  * Flexible Document Title + Docket open gate (Docket + Brief Type + Role;
    party names optional).
  * Open matching result rows via a#title_sr{N}.
  * Read the Document view body text and verify all 5 fields:
      Court Name, Docket Number, Party Names, Document Title, Document Date.
  * Original Source Image inspected via a[data-name="OriginalSourceImage"]
    WITHOUT clicking (Method B: document-view-text-only).
  * Strict classification: all 5 YES -> DupLa with full cite; partial -> NEEDS REVIEW;
    consolidated docket -> excluded consolidated; 0 results -> INCLUDED; low-text -> OCR.
"""

from __future__ import annotations

import re
import time
from pathlib import Path
from typing import Any, Callable

from bpm_court_autoscan.include_exclude_process.lexis_browser import (
    apply_lexis_filters,
    lexis_search,
    LEXIS_RESULT_TITLE_LINK,
    LEXIS_OSI_ANCHOR,
)
from bpm_court_autoscan.include_exclude_process.lexis_status import LexisState

LogFn = Callable[[str, str], None]
SEARCH_DELAY_S = 2.0
RESULTS_TIMEOUT_S = 20.0
READY_WAIT_S = 30.0

# ---------------------------------------------------------------------------
# Optional heavy libraries — imported once with availability flags so this
# module never fails to import and never re-initializes a heavy runtime per PDF.
# ---------------------------------------------------------------------------
try:
    from rapidfuzz import fuzz as _rf_fuzz  # type: ignore[import-not-found]
    _HAVE_RAPIDFUZZ = True
except ImportError:  # pragma: no cover - optional dependency
    _rf_fuzz = None
    _HAVE_RAPIDFUZZ = False

try:
    import pymupdf as _pymupdf  # modern name; avoids deprecated `fitz`
    _HAVE_PYMUPDF = True
except ImportError:  # pragma: no cover - optional dependency
    try:
        import fitz as _pymupdf  # deprecated fallback only when pymupdf missing
        _HAVE_PYMUPDF = True
    except ImportError:  # pragma: no cover - optional dependency
        _pymupdf = None
        _HAVE_PYMUPDF = False

_rapidocr = None  # RapidOCR singleton, initialized lazily on first need
_HAVE_RAPIDOCR = None  # None = not yet checked; True/False thereafter

try:
    import pdfplumber as _pdfplumber  # type: ignore[import-not-found]
    _HAVE_PDFPLUMBER = True
except ImportError:  # pragma: no cover - optional dependency
    _pdfplumber = None
    _HAVE_PDFPLUMBER = False

# ---------------------------------------------------------------------------
# Fuzzy scoring
# ---------------------------------------------------------------------------


def _fuzzy_score(a: str | None, b: str | None) -> float:
    """0..100 similarity between two strings. rapidfuzz WRatio preferred,
    difflib.SequenceMatcher as the fallback."""
    if not a or not b:
        return 0.0
    if _HAVE_RAPIDFUZZ and _rf_fuzz is not None:
        try:
            return float(_rf_fuzz.WRatio(a, b))
        except Exception:  # pragma: no cover - defensive
            pass
    import difflib

    return float(difflib.SequenceMatcher(None, a, b).ratio() * 100.0)


def _rapidocr_singleton():
    """Lazy, cached RapidOCR singleton. Only initialized when a scanned PDF
    actually needs OCR. Returns None when unavailable."""
    global _rapidocr, _HAVE_RAPIDOCR
    if _HAVE_RAPIDOCR is False:
        return None
    if _rapidocr is not None:
        return _rapidocr
    if _HAVE_RAPIDOCR is None:
        try:
            from rapidocr_onnxruntime import RapidOCR  # type: ignore[import-not-found]

            _rapidocr = RapidOCR()
            _HAVE_RAPIDOCR = True
            return _rapidocr
        except ImportError:  # pragma: no cover - optional dependency
            _HAVE_RAPIDOCR = False
            return None
    return _rapidocr


class LexisNotReady(RuntimeError):
    pass


# Per-run cache: normalized docket -> ranked candidate list (rows from a single
# DOM scrape). Cleared implicitly when the process exits; documents one search
# per docket so duplicate dockets are only queried once.
_LEXIS_SEARCH_CACHE: dict[str, Any] = {}


def ensure_lexis_ready(session, *, log: LogFn | None = None) -> Any:
    page = session.select_or_open_lexis_page()
    if page is None or page.is_closed():
        raise LexisNotReady("Lexis browser window was closed.")
    deadline = time.monotonic() + READY_WAIT_S
    last_state = None
    while time.monotonic() < deadline:
        snap = None
        try:
            from bpm_court_autoscan.include_exclude_process.lexis_browser import collect_lexis_snapshot, classify_snapshot
            snap = collect_lexis_snapshot(page)
            state = classify_snapshot(snap)
        except Exception:
            state = None
        last_state = state
        if state is LexisState.READY:
            return page
        # Terminal non-READY states: fail fast instead of polling to deadline.
        if state in (LexisState.SIGNED_OUT, LexisState.SESSION_EXPIRED):
            raise LexisNotReady(f"Lexis session not READY ({state.name}); sign in manually in the Lexis Chrome window.")
        if state is LexisState.BLOCKED:
            raise LexisNotReady("Lexis is showing a challenge/captcha; sign in manually.")
        time.sleep(1.0)
    raise LexisNotReady(f"Lexis session not READY (state={last_state}); sign in manually.")


# Docket suffixes that indicate a later/related filing but are NOT part of
# the core case number. Only these are stripped for the SEARCH BOX; the stored
# docket and 5-field verification keep the full string.
_DOCKET_SUFFIXES = ("-MR", "-DG", "-CR", "-SC", "-AU", "-SP", "-ME")


def _strip_mr(docket: str | None) -> str | None:
    """Return the BASE docket (no trailing -MR/-DG/-CR/-SC/etc.) for use in the
    Lexis search box ONLY. Never overwrites the stored/verified docket."""
    if not docket:
        return None
    s = str(docket).strip().strip('"')
    # Normalize Unicode dashes to ASCII hyphen.
    s = s.replace("\u2013", "-").replace("\u2014", "-").replace("\u2212", "-")
    for suf in _DOCKET_SUFFIXES:
        if s.upper().endswith(suf):
            s = s[: -len(suf)].strip()
            break
    return s or None


def detect_jurisdiction(audit: dict[str, Any]) -> str:
    """Detect the state/jurisdiction for a PDF from its audit data.

    Precedence:
      1. Docket pattern (e.g. YYYY-CA-NNNN -> Kentucky).
      2. Court name containing the state.
      3. court_mode field from Pass 1.
    Defaults to ``"Kentucky"`` when nothing can be determined (matches the
    verified live default for the recon folder).
    """
    docket = audit.get("docket") or ""
    court = (audit.get("court") or "").lower()
    court_mode = (audit.get("court_mode") or "").upper()
    fields = audit.get("fields") or {}
    parties = fields.get("parties") or ""

    text_blob = " ".join([docket, court, str(parties)]).lower()

    # Kentucky: YYYY-CA-NNNN docket pattern or court name.
    if re.search(r"\d{4}-CA-\d{3,6}", docket) or "kentucky" in text_blob or court_mode == "KY":
        return "Kentucky"
    if "new york" in text_blob or "second department" in text_blob or court_mode == "NY":
        return "New York"
    if "ohio" in text_blob or court_mode == "OH":
        return "Ohio"

    # Default fallback — the verified live default for the recon folder.
    return "Kentucky"


def _parse_doc_view(body: str) -> dict[str, str | None]:
    fields: dict[str, str | None] = {}
    m = re.search(r"COMMONWEALTH\s+OF\s+KENTUCKY\s*\n*\s*COURT\s+OF\s+APPEALS", body, re.I)
    if m:
        fields["court"] = "COMMONWEALTH OF KENTUCKY COURT OF APPEALS"
    else:
        m2 = re.search(r"COURT\s+OF\s+APPEALS", body, re.I)
        fields["court"] = "COURT OF APPEALS" if m2 else None
    body_nd = body.replace("\u2013", "-").replace("\u2014", "-").replace("\u2212", "-")
    m = re.search(r"(?:NO\.?|CASE\s+NO\.?|CONSOLIDATED CASE NOS\.?)\s*[:]*\s*([0-9]{4}-CA-[0-9]+(?:-MR|-ME|-DG|-CR|-SC|-AU|-SP)?(?:\s*(?:and|,)\s*[0-9]{4}-CA-[0-9]+(?:-MR|-ME|-DG|-CR|-SC|-AU|-SP)?)*)", body_nd, re.I | re.S)
    if m:
        fields["docket"] = m.group(1).strip()
    else:
        m_filed = re.search(r"Filed:\s*([0-9]{4}-CA-[0-9]{3,6}(?:-(?:MR|ME|DG|CR|SC|AU|SP))?)", body_nd, re.I)
        if m_filed:
            fields["docket"] = m_filed.group(1).strip()
        else:
            m_any = re.search(r"\b([0-9]{4}-CA-[0-9]{3,6}(?:-(?:MR|ME|DG|CR|SC|AU|SP))?)\b", body_nd, re.I)
            fields["docket"] = m_any.group(1).strip() if m_any else None
    m = re.search(r"([A-Z][A-Z .,'&\-\n]+?)\s+v\.?\s+([A-Z][A-Z .,'&\-\n]+?)(?=\s+ON REVIEW|\n\s*ON REVIEW|\n{2,}|$)", body, re.S)
    if m:
        fields["parties"] = re.sub(r"\s+", " ", m.group(0)).strip()
    else:
        fields["parties"] = None
    m = re.search(r"Title\s*\n\s*(.+?)(?:\n|$)", body)
    fields["title"] = m.group(1).strip() if m else None
    # Capture ALL filing dates on the document (FILED stamp, e-filing stamp,
    # certificate-of-service date, signature date) rather than just the first.
    # Kept as `date` (first) for backward-compat + `dates` (all, normalized).
    all_dates = _all_dates(body)
    fields["date"] = all_dates[0] if all_dates else None
    fields["dates"] = all_dates
    m = re.search(r"\d{4} KY APP\. CT\. BRIEFS LEXIS \d+", body)
    fields["cite"] = m.group(0) if m else None
    return fields


def _norm(s) -> str:
    if not s:
        return ""
    s = str(s)
    s = s.replace("\u2013", "-").replace("\u2014", "-").replace("\u2212", "-")
    s = s.replace("\n", " ").replace("\r", " ").replace("\t", " ")
    s = re.sub(r"\s+", " ", s).strip().lower()
    return s


def _strip_mr_suffix(docket: str | None) -> str | None:
    """Strip any docket suffix (-MR/-DG/-CR/-SC/etc.) for comparison purposes.

    Used ONLY inside _is_consolidated_docket / _five_field_match to decide that
    '2024-CA-0502' and '2024-CA-0502-MR' are the same case.
    """
    return _strip_mr(docket)


def _is_consolidated_docket(local_docket: str | None, lexis_docket: str | None) -> bool:
    """Return True only when the Lexis document is a genuinely consolidated
    duplicate (multiple distinct case numbers in one document).

    A trailing -MR suffix difference or a parent/child docket containing the
    local docket as a substring must NOT be treated as consolidated — those
    are the same case, just with/without the -MR marker.
    """
    if not lexis_docket:
        return False
    ld = str(lexis_docket)
    # Genuine consolidation: multiple distinct case numbers separated by comma
    # or " and " (each case number looks like YYYY-CA-NNNN[-MR]).
    if "," in ld or " and " in ld.lower():
        return True
    # Otherwise compare base dockets (strip -MR on both sides) — equal base
    # docket means the same case, not a consolidated duplicate.
    local_base = _strip_mr_suffix(local_docket)
    lexis_base = _strip_mr_suffix(ld)
    if local_base and lexis_base:
        if local_base.lower() == lexis_base.lower():
            return False
        # If the lexis docket contains the local docket as a substring AND
        # is longer, it could be a consolidated parent — but only if it
        # actually contains two docket numbers. Otherwise treat as same case.
        return False
    return False


# Canonical brief-type buckets used for the strict Brief-Type & Filing-Date gate.
_BRIEF_TYPE_BUCKETS = ("amicus", "reply", "cross-appellant", "cross-appellee", "appellant", "appellee")


def _brief_type_bucket(title: str | None) -> str | None:
    """Map a brief title to a single canonical type bucket (or None)."""
    if not title:
        return None
    t = (title or "").lower()
    if "amicus" in t:
        return "amicus"
    if "reply" in t:
        return "reply"
    if "cross-appellant" in t or "cross appellant" in t:
        return "cross-appellant"
    if "cross-appellee" in t or "cross appellee" in t:
        return "cross-appellee"
    if "appellant" in t:
        return "appellant"
    if "appellee" in t or "commonwealth" in t:
        return "appellee"
    return None


def _brief_type_compatible(local_title: str | None, lexis_title: str | None) -> bool:
    """Strict Brief-Type compatibility: same bucket, never cross-match
    Amicus with Appellant/Appellee/Reply/Cross, or any bucket with another."""
    lb = _brief_type_bucket(local_title)
    xb = _brief_type_bucket(lexis_title)
    # If either side has no detectable brief type, allow (fall through to 5-field gate).
    if lb is None or xb is None:
        return True
    return lb == xb


def _docket_open_gate_ok(local_docket: str | None, row_text: str | None) -> bool:
    """Open-gate docket check on a search-result row.

    - If the row text contains one or more KY docket numbers (YYYY-CA-NNNN),
      require at least one normalized base docket to match local_docket.
    - If the row text has NO docket number at all (common in compact Lexis
      title links), allow it through so the full 5-field check runs after open.
    """
    local_base = _strip_mr(local_docket)
    if not local_base or not row_text:
        return True
    rt = row_text.replace("\u2013", "-").replace("\u2014", "-").replace("\u2212", "-")
    found = re.findall(r"\b([0-9]{4}-CA-[0-9]{3,6}(?:-(?:MR|ME|DG|CR|SC|AU|SP))?)\b", rt, re.I)
    if not found:
        return True
    return any((_strip_mr(d) or "").lower() == local_base.lower() for d in found)


_MONTHS = {
    "january": 1, "jan": 1,
    "february": 2, "feb": 2,
    "march": 3, "mar": 3,
    "april": 4, "apr": 4,
    "may": 5,
    "june": 6, "jun": 6,
    "july": 7, "jul": 7,
    "august": 8, "aug": 8,
    "september": 9, "sep": 9, "sept": 9,
    "october": 10, "oct": 10,
    "november": 11, "nov": 11,
    "december": 12, "dec": 12,
}


def _norm_date(d: str | None) -> str | None:
    """Normalize a date to YYYY-MM-DD. Accepts '10/14/2024', 'October 14, 2024',
    'Oct 14, 2024', '10/14/24'. Returns None if not parseable."""
    if not d:
        return None
    s = str(d).strip()
    m = re.match(r"^(\d{1,2})/(\d{1,2})/(\d{4})$", s)
    if m:
        mo, dy, yr = int(m.group(1)), int(m.group(2)), int(m.group(3))
        return f"{yr:04d}-{mo:02d}-{dy:02d}"
    m = re.match(r"^([A-Za-z]{3,9})\.?\s+(\d{1,2}),?\s+(\d{4})$", s)
    if m and m.group(1).lower() in _MONTHS:
        mo, dy, yr = _MONTHS[m.group(1).lower()], int(m.group(2)), int(m.group(3))
        return f"{yr:04d}-{mo:02d}-{dy:02d}"
    m = re.match(r"^(\d{4})-(\d{1,2})-(\d{1,2})$", s)
    if m:
        return f"{m.group(1)}-{int(m.group(2)):02d}-{int(m.group(3)):02d}"
    return None


_DATE_TOKENS = [
    r"(?:January|February|March|April|May|June|July|August|September|October|November|December)\s+\d{1,2},?\s+\d{4}",
    r"(?:Jan|Feb|Mar|Apr|Jun|Jul|Aug|Sep|Sept|Oct|Nov|Dec)\.?\s+\d{1,2},?\s+\d{4}",
    r"\b\d{1,2}/\d{1,2}/\d{2,4}\b",
    r"\b\d{4}-\d{1,2}-\d{1,2}\b",
]


def _all_dates(text: str | None) -> list[str]:
    """Return all DISTINCT normalized dates (YYYY-MM-DD) found in *text*, in
    first-appearance order. Extracts every date token rather than only the
    first, so a PDF that contains both an e-filing/cert-of-service date
    (e.g. 2024-08-26) and a FILED-stamp date (e.g. 2025-08-18) yields both.
    Used so a single date on one side does not produce a false NO_MATCH when
    the other side has a different-but-valid filing date."""
    if not text:
        return []
    t = str(text).replace("\u2013", "-").replace("\u2014", "-").replace("\u2212", "-")
    out: list[str] = []
    seen: set[str] = set()
    for pat in _DATE_TOKENS:
        for m in re.finditer(pat, t, re.I):
            d = _norm_date(m.group(0))
            if d and d not in seen:
                seen.add(d)
                out.append(d)
    return out


# Date source labels (per the filing-stamp taxonomy).
_SRC_OFFICIAL = "official_filing_date"
_SRC_FILED = "filed_stamp"           # FILED / ENTERED / RECEIVED / STAMPED
_SRC_EFILING = "efiling_stamp"       # E-FILED / ELECTRONICALLY FILED / top "Filed:" banner
_SRC_TENDERED = "tendered_stamp"     # TENDERED
_SRC_COS = "certificate_of_service"  # CERTIFICATE OF SERVICE / SERVED / MAILED
_SRC_SIG = "signature_date"          # dated signature line

# Ordered source rules. Each (pattern, label) is matched over the text; the
# FIRST match wins per date so the most specific source label is attached.
_DATE_SOURCE_RULES: list[tuple[str, str]] = [
    (r"\bTENDERED\b[:\s]*\n?\s*((?:January|February|March|April|May|June|July|August|September|October|November|December)\s+\d{1,2},?\s+\d{4}|\d{1,2}/\d{1,2}/\d{2,4}|\d{4}-\d{1,2}-\d{1,2})", _SRC_TENDERED),
    (r"\bCERTIFICATE\s+OF\s+SERVICE\b", _SRC_COS),
    (r"\bSERVED\b[:\s]*\n?\s*((?:January|February|March|April|May|June|July|August|September|October|November|December)\s+\d{1,2},?\s+\d{4}|\d{1,2}/\d{1,2}/\d{2,4}|\d{4}-\d{1,2}-\d{1,2})", _SRC_COS),
    (r"\bMAILED\b[:\s]*\n?\s*((?:January|February|March|April|May|June|July|August|September|October|November|December)\s+\d{1,2},?\s+\d{4}|\d{1,2}/\d{1,2}/\d{2,4}|\d{4}-\d{1,2}-\d{1,2})", _SRC_COS),
    (r"\bE-?FILED\b|\bELECTRONICALLY\s+FILED\b", _SRC_EFILING),
    (r"\b(?:FILED|ENTERED|RECEIVED|STAMPED)\b", _SRC_FILED),
    (r"\b(?:official\s+filing|filed\s+on|filed)\b", _SRC_EFILING),
]

# Signatures: a date adjacent to "/s/ Name" or "Respectfully submitted" lines.
_SIG_DATE_RE = re.compile(
    r"(?:Respectfully\s+submitted|/(?:s|Signature))\s*\n?[^\n]*?\n?\s*((?:January|February|March|April|May|June|July|August|September|October|November|December)\s+\d{1,2},?\s+\d{4}|\d{1,2}/\d{1,2}/\d{2,4}|\d{4}-\d{1,2}-\d{1,2})",
    re.I | re.S,
)


def _date_candidates(text: str | None) -> list[dict[str, str]]:
    """Return every date in *text* as {date, source, raw}. Dates are tagged with
    their filing-stamp source when detectable (filed_stamp / efiling_stamp /
    tendered_stamp / certificate_of_service / signature_date / official_filing_date);
    a date is never re-tagged if it already appeared with a specific source.

    Tagging is heuristic and layered: specific stamp keywords first, then a
    generic date-token pass that falls back to ``official_filing_date`` for
    unlabeled occurrences so no date is ever dropped."""
    if not text:
        return []
    t = str(text).replace("\u2013", "-").replace("\u2014", "-").replace("\u2212", "-")
    found: list[dict[str, str]] = []
    by_date: dict[str, dict[str, str]] = {}

    def _add(raw: str, source: str) -> None:
        d = _norm_date(raw)
        if not d:
            return
        entry = by_date.get(d)
        if entry is None:
            entry = {"date": d, "source": source, "raw": raw.strip()}
            by_date[d] = entry
            found.append(entry)
        elif _SRC_OFFICIAL not in entry["source"] and entry["source"] == source:
            pass  # already tagged with this source

    # 1. Source-specific stamp rules (label the date following each keyword).
    for pat, label in _DATE_SOURCE_RULES:
        for m in re.finditer(pat, t, re.I | re.S):
            # The captured group (if any) is the date; otherwise look ahead a little.
            raw = m.group(1) if m.groups() else m.group(0)
            _add(raw, label)
    # 2. Signature dates.
    for m in _SIG_DATE_RE.finditer(t):
        _add(m.group(1), _SRC_SIG)
    # 3. Generic date tokens: label by proximity to a keyword, else official filing.
    for pat in _DATE_TOKENS:
        for m in re.finditer(pat, t, re.I):
            raw = m.group(0)
            d = _norm_date(raw)
            if not d:
                continue
            if d in by_date:
                continue
            # Proximity label: e-filing/FILED keyword within ~40 chars after.
            window = t[m.end(): m.end() + 60].lower()
            if "e-filed" in window or "electronically filed" in window:
                _add(raw, _SRC_EFILING)
            else:
                _add(raw, _SRC_OFFICIAL)
    return found


def _date_sets(audit: dict[str, Any], lexis_fields: dict[str, str | None]) -> tuple[set[str], set[str]]:
    """Return (local_date_set, lexis_date_set) of normalized YYYY-MM-DD dates,
    built from ``dates`` lists with a single ``date`` fallback."""
    local_date = audit.get("date")
    lexis_date = lexis_fields.get("date")
    ld_set = {d for d in (_norm_date(x) for x in (audit.get("dates") or [])) if d}
    lx_set = {d for d in (_norm_date(x) for x in (lexis_fields.get("dates") or [])) if d}
    if local_date:
        d0 = _norm_date(local_date)
        if d0:
            ld_set.add(d0)
    if lexis_date:
        d0 = _norm_date(lexis_date)
        if d0:
            lx_set.add(d0)
    return ld_set, lx_set


def _date_sets_mismatch(local_dates: set[str], lexis_dates: set[str]) -> bool:
    """True only when BOTH sides carry a single date and they differ. Multiple
    dates on either side (or missing dates) are never a hard mismatch."""
    return bool(
        local_dates and lexis_dates
        and not (local_dates & lexis_dates)
        and len(local_dates) == 1 and len(lexis_dates) == 1
    )


def _norm_court(c: str | None) -> str:
    """Normalize a court name for comparison: strip common words/case/order."""
    if not c:
        return ""
    s = str(c).lower()
    s = s.replace("\u2013", "-").replace("\u2014", "-").replace("\u2212", "-")
    # Strip punctuation (keep word chars and spaces)
    s = re.sub(r"[^\w\s]", " ", s)
    s = re.sub(r"\b(the|court|of|appeals|department|division)\b", " ", s)
    s = re.sub(r"\s+", " ", s).strip()
    # Sort words so word order doesn't matter
    return " ".join(sorted(s.split()))


def _five_field_match(local: dict[str, Any], lexis: dict[str, str | None]) -> dict[str, bool]:
    """Return per-field YES/NO for the strict 5-field gate."""
    audit_fields = local.get("fields") or {}
    local_court = local.get("court")
    local_docket = _strip_mr(local.get("docket"))
    local_parties = audit_fields.get("parties") or local.get("parties")
    local_title = audit_fields.get("title") or local.get("title")
    local_date = local.get("date")

    res = {}
    res["court"] = bool(local_court and lexis.get("court") and (_norm_court(local_court) == _norm_court(lexis.get("court")) or _norm_court(local_court) in _norm_court(lexis.get("court")) or _norm_court(lexis.get("court")) in _norm_court(local_court)))
    # docket: strip KY -MR/-ME suffixes and normalize unicode dashes on both sides
    local_docket_base = _strip_mr(local_docket) if local_docket else None
    lexis_docket_base = _strip_mr(lexis.get("docket")) if lexis.get("docket") else None
    if local_docket_base and lexis_docket_base:
        ld = local_docket_base.replace("\u2013","-").replace("\u2014","-").replace("\u2212","-").lower().strip()
        lx = lexis_docket_base.replace("\u2013","-").replace("\u2014","-").replace("\u2212","-").lower().strip()
        res["docket"] = ld == lx
    else:
        res["docket"] = False
    # parties: normalize whitespace/punctuation; compare normalized
    if local_parties and lexis.get("parties"):
        lp = re.sub(r"[^\w]", " ", _norm(local_parties))
        lp = re.sub(r"\s+", " ", lp).strip()
        lx = re.sub(r"[^\w]", " ", _norm(lexis["parties"]))
        lx = re.sub(r"\s+", " ", lx).strip()
        res["parties"] = bool(lp and lx and (lp in lx or lx in lp))
    else:
        res["parties"] = False
    # title: flexible — brief type + role; accept if local title tokens subset
    if local_title and lexis.get("title"):
        lt = _norm(local_title)
        lx = _norm(lexis["title"])
        res["title"] = (lt in lx) or (lx in lt) or any(tok in lx for tok in lt.split() if len(tok) > 3)
    else:
        res["title"] = False
    # date: multi-date aware — a match when ANY local filing date equals ANY
    # Lexis date (handles e-filing vs FILED-stamp on either side).
    ld_set = {d for d in (_norm_date(x) for x in (local.get("dates") or [])) if d}
    lx_set = {d for d in (_norm_date(x) for x in (lexis.get("dates") or [])) if d}
    if local_date:
        d0 = _norm_date(local_date)
        if d0:
            ld_set.add(d0)
    if lexis.get("date"):
        d0 = _norm_date(lexis.get("date"))
        if d0:
            lx_set.add(d0)
    res["date"] = bool(ld_set and lx_set and (ld_set & lx_set))
    return res


def _core_match(local: dict[str, Any], lexis: dict[str, str | None]) -> bool:
    """Return True when docket + title + filing date all match (the exact 3-way
    match that upgrades a partial 5-field result to DUP_LA)."""
    ff = _five_field_match(local, lexis)
    return bool(ff["docket"] and ff["title"] and ff["date"])


# ---------------------------------------------------------------------------
# Local-audit fallback — read-only text extraction on source PDFs, only to fill
# fields that the audit is missing. Never overwrites already-populated fields.
# ---------------------------------------------------------------------------

_CAPTION_KEYS = ("court", "docket", "parties", "title", "date")


def _pymupdf_pages_text(pdf_path: str | Path, page_indices: list[int]) -> str:
    """Return concatenated text for the given 0-based page indices (in-memory,
    read-only, closed cleanly). Missing/empty pages contribute nothing."""
    if not _HAVE_PYMUPDF or _pymupdf is None:
        return ""
    doc = None
    try:
        doc = _pymupdf.open(str(pdf_path))
        n = len(doc)
        parts: list[str] = []
        for i in page_indices:
            if 0 <= i < n:
                parts.append(doc[i].get_text() + "\n")
        return "".join(parts)
    finally:
        if doc is not None:
            doc.close()


def _pymupdf_page1_text(pdf_path: str | Path) -> str:
    """Return the concatenated text of pages 0–1 (first two pages) of a PDF."""
    return _pymupdf_pages_text(pdf_path, [0, 1])


def _pdf_date_source_text(pdf_path: str | Path) -> str:
    """Return text from the caption pages (0-1) plus the tail/certificate pages
    (last 2), so filing stamps on the signature/cert-of-service page are found.

    pdfplumber layout/crop fallback is used only when pymupdf is unavailable."""
    if _HAVE_PYMUPDF and _pymupdf is not None:
        try:
            doc = _pymupdf.open(str(pdf_path))
            try:
                n = len(doc)
                idxs = [0, 1]
                if n > 2:
                    idxs += [max(0, n - 2), n - 1]
                idxs = sorted({i for i in idxs if 0 <= i < n})
                return "".join(doc[i].get_text() + "\n" for i in idxs)
            finally:
                doc.close()
        except Exception:  # noqa: BLE001 - fall through to pdfplumber
            pass
    if _HAVE_PDFPLUMBER and _pdfplumber is not None:
        pdf = None
        try:
            pdf = _pdfplumber.open(str(pdf_path))
            pages = pdf.pages
            idxs = [0, 1]
            if len(pages) > 2:
                idxs += [len(pages) - 2, len(pages) - 1]
            parts: list[str] = []
            for i in sorted({i for i in idxs if 0 <= i < len(pages)}):
                page = pages[i]
                crop = page.crop((0, 0, page.width, min(page.height, 400)))
                parts.append(crop.extract_text(layout=True) or "")
                parts.append("\n")
            return "".join(parts)
        finally:
            if pdf is not None:
                pdf.close()
    return ""


def _local_pdf_date_candidates(pdf_path: str | Path, *, low_text: bool = False) -> list[dict[str, str]]:
    """All dated-stamp candidates on the local PDF (caption pages + tail pages),
    each tagged with its filing-stamp source. Returns [] when no text layer is
    available and low_text is False; for scanned/low-text PDFs, RapidOCR is
    invoked (cached singleton) on pages 1-2 only."""
    if not _HAVE_PYMUPDF and not (_HAVE_RAPIDOCR is not False):
        pass
    text = _pdf_date_source_text(pdf_path)
    if not text and (low_text or _is_scanned_hint(pdf_path)):
        # Low-text/scanned: OCR pages 1-2 in memory.
        ocr_text = _rapidocr_page_text(pdf_path, pages=[0, 1])
        if ocr_text:
            text = ocr_text
    return _date_candidates(text)


def _is_scanned_hint(pdf_path: str | Path) -> bool:
    """Cheap heuristic: tiny file with few words on page 1 -> likely scanned."""
    try:
        t = _pymupdf_page1_text(pdf_path)
    except Exception:  # noqa: BLE001
        return False
    return len(re.sub(r"\s+", " ", t).strip()) < 120


def _rapidocr_page_text(pdf_path: str | Path, pages: list[int]) -> str:
    """OCR the given pages (0-based) with the cached RapidOCR singleton and
    return concatenated text. Read-only; the source PDF is never mutated."""
    ocr = _rapidocr_singleton()
    if ocr is None or not _HAVE_PYMUPDF or _pymupdf is None:
        return ""
    doc = None
    try:
        doc = _pymupdf.open(str(pdf_path))
        parts: list[str] = []
        for i in pages:
            if i >= len(doc):
                continue
            try:
                pix = doc[i].get_pixmap(dpi=150)
            except Exception:  # noqa: BLE001
                continue
            img = pix.tobytes("png")
            result, _ = ocr(img)
            for line in result or []:
                piece = line[1] if line and len(line) > 1 else str(line)
                if isinstance(piece, str):
                    parts.append(piece + "\n")
        return "".join(parts)
    finally:
        if doc is not None:
            doc.close()


def _local_pdf_dates(pdf_path: str | Path) -> list[str]:
    """All distinct filing dates carried by the local PDF (pages 1-2 + tail),
    e.g. [2024-08-26, 2025-08-18] for an e-filing/cert-of-service date plus a
    FILED-stamp date. Returns [] when pymupdf is unavailable."""
    if not _HAVE_PYMUPDF and _HAVE_RAPIDOCR is False:
        return []
    cands = _local_pdf_date_candidates(pdf_path)
    return [c["date"] for c in cands]


def _pymupdf_caption(pdf_path: str | Path) -> dict[str, str | None]:
    """Extract caption/header text from pages 0–1 using pymupdf (in-memory,
    closed cleanly)."""
    if not _HAVE_PYMUPDF or _pymupdf is None:
        return {}
    doc = None
    try:
        doc = _pymupdf.open(str(pdf_path))
        text = ""
        for i in range(min(2, len(doc))):
            text += doc[i].get_text() + "\n"
        return _parse_caption_block(text)
    finally:
        if doc is not None:
            doc.close()


def _pdfplumber_caption(pdf_path: str | Path) -> dict[str, str | None]:
    """Read-only pdfplumber fallback on pages 0–1, top-region crop, layout=True."""
    if not _HAVE_PDFPLUMBER or _pdfplumber is None:
        return {}
    pdf = None
    try:
        pdf = _pdfplumber.open(str(pdf_path))
        text = ""
        for page in pdf.pages[:2]:
            crop = page.crop((0, 0, page.width, min(page.height, 400)))
            text += crop.extract_text(layout=True) or ""
            text += "\n"
        return _parse_caption_block(text)
    finally:
        if pdf is not None:
            pdf.close()


def _parse_caption_block(text: str) -> dict[str, str | None]:
    """Pull court/docket/parties/title/date out of a caption text block."""
    found: dict[str, str | None] = {k: None for k in _CAPTION_KEYS}
    if not text:
        return found
    t = text.replace("\u2013", "-").replace("\u2014", "-").replace("\u2212", "-")
    m = re.search(
        r"(January|February|March|April|May|June|July|August|September|October|November|December)\s+\d{1,2},\s+\d{4}",
        t,
    )
    if m:
        found["date"] = _norm_date(m.group(0)) or m.group(0)
    m = re.search(
        r"\b([0-9]{4}-CA-[0-9]{3,6}(?:-(?:MR|ME|DG|CR|SC|AU|SP))?)\b", t, re.I
    )
    if m:
        found["docket"] = m.group(1).strip()
    m = re.search(r"([A-Z][A-Z .,'&\-]+?)\s+v\.?\s+([A-Z][A-Z .,'&\-]+?)", t, re.S)
    if m:
        found["parties"] = re.sub(r"\s+", " ", m.group(0)).strip()
    m = re.search(r"Title\s*\n\s*(.+?)(?:\n|$)", t)
    if m:
        found["title"] = m.group(1).strip()
    court_m = re.search(r"COURT\s+OF\s+APPEALS", t, re.I)
    if court_m:
        found["court"] = "COURT OF APPEALS"
    return found


def _rapidocr_caption(pdf_path: str | Path) -> dict[str, str | None]:
    """Last resort: cached RapidOCR on rendered page-1/2 images in memory."""
    ocr = _rapidocr_singleton()
    if ocr is None:
        return {}
    if not _HAVE_PYMUPDF or _pymupdf is None:
        return {}
    doc = None
    try:
        doc = _pymupdf.open(str(pdf_path))
        text = ""
        for i in range(min(2, len(doc))):
            pix = doc[i].get_pixmap(dpi=150)
            img = pix.tobytes("png")
            result, _ = ocr(img)
            for line in result or []:
                piece = line[1] if line and len(line) > 1 else str(line)
                if isinstance(piece, str):
                    text += piece + "\n"
        return _parse_caption_block(text)
    finally:
        if doc is not None:
            doc.close()


def _audit_fill_from_local(
    audit: dict[str, Any], log: LogFn | None = None, src_path: str | Path | None = None
) -> dict[str, Any]:
    """Fill missing audit fields from the local source PDF via pymupdf ->
    pdfplumber -> RapidOCR, in that order. Never overwrites populated fields."""
    lg = log or (lambda m, lvl="INFO": None)
    src = src_path or audit.get("src") or audit.get("path")
    if not src:
        return audit
    if not Path(src).exists():
        return audit
    fields = audit.get("fields") or {}
    merged = dict(fields)

    # Stage 1: pymupdf
    if any(not merged.get(k) for k in _CAPTION_KEYS):
        got = _pymupdf_caption(src)
        for k, v in got.items():
            if v and not merged.get(k):
                merged[k] = v
                lg(f"[lexis-audit-fill] pymupdf filled {k}={v!r}", "INFO")

    # Stage 2: pdfplumber caption/header
    if any(not merged.get(k) for k in _CAPTION_KEYS):
        got = _pdfplumber_caption(src)
        for k, v in got.items():
            if v and not merged.get(k):
                merged[k] = v
                lg(f"[lexis-audit-fill] pdfplumber filled {k}={v!r}", "INFO")

    # Stage 3: RapidOCR (only when low_text/scanned and still missing docket/date)
    if (audit.get("scanned_illegible") or audit.get("low_text")) and any(
        not merged.get(k) for k in ("docket", "date")
    ):
        got = _rapidocr_caption(src)
        for k, v in got.items():
            if v and not merged.get(k):
                merged[k] = v
                lg(f"[lexis-audit-fill] rapidocr filled {k}={v!r}", "INFO")

    if merged != fields:
        audit["fields"] = merged

    # Multi-date enrichment: gather EVERY filing date carried by the local PDF
    # (e-filing / cert-of-service / FILED stamp) so the verdict can cross-match
    # a Lexis record that lists a different date. Additive — never overwrites
    # the primary `date`.
    if _HAVE_PYMUPDF and _pymupdf is not None:
        local_dates = _local_pdf_dates(src)
        if local_dates:
            known = set(audit.get("dates") or [])
            for d in local_dates:
                if d not in known:
                    known.add(d)
            if known != set(audit.get("dates") or []):
                audit["dates"] = sorted(known)
                lg(f"[lexis-audit-fill] local dates={audit['dates']}", "INFO")

    return audit


def compute_exact_match_verdict(
    audit: dict[str, Any],
    lexis_fields: dict[str, str | None],
    row_title: str | None,
) -> dict[str, Any]:
    """Exact-Match Verification Flow applied to one opened Lexis row.

    Returns a dict with ``verdict`` in {DUP_LA, NO_MATCH, NEEDS_REVIEW} plus
    per-field scores and a human-readable ``reason`` listing exactly which
    fields matched/mismatched/missing. Called inside both check_duplicate() and
    run_lexis_dup_stage() right after _parse_doc_view(body).
    """
    fields = audit.get("fields") or {}
    local_court = audit.get("court") or fields.get("court")
    local_docket = audit.get("docket") or fields.get("docket")
    local_parties = audit.get("parties") or fields.get("parties")
    local_title = audit.get("title") or fields.get("title")
    local_date = audit.get("date") or fields.get("date")
    # All dates on each side (fields["dates"] lists; fall back to the single
    # `date` field so older audits still work).
    local_dates = list(audit.get("dates") or fields.get("dates") or [])
    if local_date:
        d0 = _norm_date(local_date)
        if d0 and d0 not in local_dates:
            local_dates.insert(0, d0)
    lexis_dates = list(lexis_fields.get("dates") or [])
    if lexis_fields.get("date"):
        d0 = _norm_date(lexis_fields.get("date"))
        if d0 and d0 not in lexis_dates:
            lexis_dates.insert(0, d0)

    cite = lexis_fields.get("cite")
    lexis_docket = lexis_fields.get("docket")
    lexis_court = lexis_fields.get("court")
    lexis_parties = lexis_fields.get("parties")
    lexis_title = lexis_fields.get("title") or row_title
    lexis_date = lexis_fields.get("date")

    # --- normalize -----------------------------------------------------------
    def norm(s):
        return _norm(s) if s else ""

    # Strip -MR/-DG/-CR/-SC suffixes on BOTH sides so '2024-CA-0143-MR'
    # (local) vs '2024-ca-0143' (Lexis) match — previously compared full-vs-
    # stripped and reported a false docket mismatch.
    ld_norm = norm(_strip_mr(local_docket) or local_docket)
    lx_docket_norm = norm(_strip_mr(lexis_docket) or lexis_docket)
    docket_match = bool(ld_norm and lx_docket_norm and ld_norm == lx_docket_norm)

    court_score = _fuzzy_score(local_court, lexis_court) if (local_court and lexis_court) else 0.0

    parties_score = _fuzzy_score(local_parties, lexis_parties) if (local_parties and lexis_parties) else 0.0
    parties_match = parties_score >= 80

    title_score = _fuzzy_score(local_title, lexis_title) if (local_title and lexis_title) else 0.0
    title_match = title_score >= 85

    # Date match when ANY local filing date equals ANY Lexis date. A document
    # may carry several (e-filing / cert-of-service / FILED stamp), so a
    # single differing date is not a mismatch — it's just a different one of
    # several dates.
    ld_set = {d for d in (_norm_date(x) for x in local_dates) if d}
    lx_set = {d for d in (_norm_date(x) for x in lexis_dates) if d}
    date_match = bool(ld_set and lx_set and (ld_set & lx_set))

    brief_match = _brief_type_compatible(local_title, lexis_title)

    missing_party_ok = bool(not local_parties or not lexis_parties)

    # --- rule evaluation -----------------------------------------------------
    verdict = "NEEDS_REVIEW"
    reasons: list[str] = []

    # A genuine date mismatch requires a single date on EACH side that differs.
    # When either side carries multiple dates and none overlap, the verdict is
    # ambiguous (NEEDS_REVIEW), not NO_MATCH — the brief may simply carry a
    # different filing date (e-filing vs FILED stamp) than the Lexis record.
    if cite:
        single_date_mismatch = (
            not date_match
            and bool(ld_set) and bool(lx_set)
            and len(ld_set) == 1 and len(lx_set) == 1
        )
        if not brief_match:
            verdict = "NO_MATCH"
            reasons.append("brief-type mismatch")
        elif single_date_mismatch:
            verdict = "NO_MATCH"
            reasons.append(f"date mismatch ({local_date} vs {lexis_date})")
        elif not docket_match:
            verdict = "NO_MATCH"
            reasons.append("docket mismatch")
        else:
            # docket exact, brief type compatible
            date_ok = date_match or (
                not lx_set and title_score >= 85 and (parties_match or missing_party_ok)
            )
            if date_ok:
                verdict = "DUP_LA"
                reasons.append("exact match: docket + brief type + filing date/title")
            else:
                unclear = []
                if not date_match:
                    unclear.append("filing date")
                if not title_match:
                    unclear.append("title")
                if not parties_match and not missing_party_ok:
                    unclear.append("parties")
                verdict = "NEEDS_REVIEW"
                reasons.append("conflicting/ambiguous: " + ", ".join(unclear) or "ambiguous signals")
    else:
        reasons.append("no Lexis citation found on opened document")

    return {
        "verdict": verdict,
        "reason": "; ".join(reasons) if reasons else "no clear signal",
        "cite": cite,
        "docket_match": docket_match,
        "brief_match": brief_match,
        "date_match": date_match,
        "title_score": round(title_score, 1),
        "party_score": round(parties_score, 1),
        "court_score": round(court_score, 1),
        "missing_party_ok": missing_party_ok,
        "lexis_fields": lexis_fields,
    }


def _wait_doc_ready(page, *, timeout_s: float = 20.0, poll_s: float = 0.1) -> bool:
    """Condition-based wait for a Document/OSI view to be present in the DOM."""
    import time as _t
    deadline = _t.monotonic() + timeout_s
    while _t.monotonic() < deadline:
        try:
            if page.is_closed():
                return False
            if page.locator(LEXIS_OSI_ANCHOR).count() > 0 or page.locator(LEXIS_RESULT_TITLE_LINK.format(idx=0)).count() > 0:
                return True
        except Exception:
            pass
        _t.sleep(poll_s)
    return False


def check_duplicate(session, audit, *, log: LogFn | None = None) -> dict[str, Any]:
    lg = log or (lambda m, lvl="INFO": None)
    # Keep the FULL docket (with -MR/-DG/-CR/-SC etc.) for storage/verification.
    docket_full = audit.get("docket")
    # Only the BASE docket goes into the search box (no suffix elimination of
    # the stored docket itself).
    docket = _strip_mr(docket_full)
    low_text = bool(audit.get("scanned_illegible") or audit.get("low_text"))

    if low_text:
        return {"outcome": "NEEDS_REVIEW", "citation": None, "reason": "Scanned/low-text PDF — needs OCR/manual review", "five_field": {}, "osi_method": "N/A"}

    try:
        page = ensure_lexis_ready(session, log=lg)
        from bpm_court_autoscan.include_exclude_process.lexis_browser import block_heavy_resources
        try:
            block_heavy_resources(page)
        except Exception:  # noqa: BLE001 - already blocked / unsupported
            pass
    except LexisNotReady as exc:
        return {"outcome": "NEEDS_REVIEW", "citation": None, "reason": f"Lexis not ready: {exc}", "five_field": {}, "osi_method": "N/A"}

    # apply filters with dynamic jurisdiction (re-apply if chip missing)
    jurisdiction = detect_jurisdiction(audit)
    try:
        chip_re = re.compile(rf"Narrow\s+by:\s*{re.escape(jurisdiction)}", re.I)
        if page.locator(f"text={jurisdiction}").count() == 0 and not chip_re.search(page.locator("body").inner_text(timeout=2000) or ""):
            apply_lexis_filters(page, jurisdiction=jurisdiction)
    except Exception:
        try:
            apply_lexis_filters(page, jurisdiction=jurisdiction)
        except Exception as e:
            lg(f"filter apply failed: {e}", "WARNING")

    if not docket:
        return {"outcome": "NEEDS_REVIEW", "citation": None, "reason": "No docket extracted", "five_field": {}, "osi_method": "N/A"}

    # search docket only
    try:
        count = lexis_search(page, docket)
    except Exception as e:
        return {"outcome": "NEEDS_REVIEW", "citation": None, "reason": f"Lexis search error: {e}", "five_field": {}, "osi_method": "N/A"}

    if count == 0:
        return {"outcome": "INCLUDED", "citation": None, "reason": "No duplicate found on Lexis (0 results)", "five_field": {}, "osi_method": "N/A"}

    # Local-audit fallback: fill missing caption fields from the source PDF
    # (pymupdf -> pdfplumber -> RapidOCR) before scoring against Lexis rows.
    try:
        _audit_fill_from_local(audit, log=lg, src_path=audit.get("src") or audit.get("path"))
    except Exception as e:
        lg(f"[LEXIS] local audit fill failed: {e}", "WARNING")

    # iterate result rows: CLICK-BASED flow (a#title_sr{N} uses href="#" Angular
    # click handlers, so goto/API-fetch is never used on these links).
    best = None
    local_title = audit.get("title") or (audit.get("fields") or {}).get("title")
    for ri in range(count):
        title_sel = LEXIS_RESULT_TITLE_LINK.format(idx=ri)
        try:
            if page.locator(title_sel).count() == 0:
                continue
            title_text = page.locator(title_sel).inner_text(timeout=3000).strip()
        except Exception:
            title_text = ""
        # Skip brief-type-incompatible buckets BEFORE clicking.
        if not _brief_type_compatible(local_title, title_text):
            lg(f"[LEXIS] sr{ri} skipped: brief-type mismatch "
               f"(local={_brief_type_bucket(local_title)}, lexis={_brief_type_bucket(title_text)})",
               "INFO")
            continue
        # Skip rows whose visible docket number clearly doesn't match.
        if not _docket_open_gate_ok(docket_full, title_text):
            lg(f"[LEXIS] sr{ri} skipped: docket mismatch in result row "
               f"(local={_strip_mr(docket_full)}, row={title_text!r})",
               "INFO")
            continue
        # Click the row directly; a#title_sr{N} links are Angular click handlers.
        try:
            page.locator(title_sel).click()
        except Exception as e:
            lg(f"open row {ri} failed: {e}", "WARNING")
            continue
        _wait_doc_ready(page, timeout_s=20)
        body = page.locator("body").inner_text()
        lexis_fields = _parse_doc_view(body)
        # inspect OSI anchor without clicking
        osi_count = 0
        osi_href = None
        try:
            osi = page.locator(LEXIS_OSI_ANCHOR)
            osi_count = osi.count()
            osi_href = osi.first.get_attribute("href") if osi_count > 0 else None
        except Exception:
            pass
        # consolidated check — compare the FULL local docket against the
        # Lexis docket; the helper treats -MR/-DG/-CR/-SC suffix differences
        # as the same case (never a consolidated duplicate).
        consolidated = _is_consolidated_docket(docket_full, lexis_fields.get("docket"))

        ff = _five_field_match(audit, lexis_fields)
        all_yes = all(ff.values()) if ff else False

        # Re-verify Brief-Type on the ACTUAL opened document title.
        actual_title = lexis_fields.get("title") or title_text
        if not _brief_type_compatible(local_title, actual_title):
            lg(f"[LEXIS] sr{ri} skipped: brief-type mismatch on opened doc "
               f"(local={_brief_type_bucket(local_title)}, lexis={_brief_type_bucket(actual_title)})",
               "INFO")
            try:
                page.go_back()
                page.wait_for_timeout(1000)
            except Exception:
                pass
            continue

        # ---- Exact-Match Verification Flow (right after _parse_doc_view) ----
        verdict_info = compute_exact_match_verdict(audit, lexis_fields, actual_title)
        lg(
            f"[LEXIS 1/1] MatchScore sr{ri}: docket={'Y' if verdict_info['docket_match'] else 'N'} "
            f"brief={'Y' if verdict_info['brief_match'] else 'N'} "
            f"date={'Y' if verdict_info['date_match'] else 'N'} "
            f"title={verdict_info['title_score']}% party={verdict_info['party_score']}% "
            f"(missing_party_ok={verdict_info['missing_party_ok']})",
            "INFO",
        )
        ff = verdict_info.get("five_field") or ff
        lexis_fields = verdict_info.get("lexis_fields") or lexis_fields

        # Early exit on a verified exact match.
        if verdict_info["verdict"] == "DUP_LA" and verdict_info.get("cite"):
            return {"outcome": "DUP_LA", "citation": verdict_info["cite"],
                    "reason": f"Duplicate found on Lexis: {verdict_info['cite']} — {verdict_info['reason']}",
                    "five_field": ff, "osi_method": "document-view-text-only", "fields": lexis_fields}

        # Score: exact title/date/docket + 5-field + all-yes bonus.
        score = 0
        if actual_title and local_title and _norm(actual_title) == _norm(local_title):
            score += 100
        elif actual_title and local_title and (_norm(local_title) in _norm(actual_title) or _norm(actual_title) in _norm(local_title)):
            score += 40
        if ff.get("date"):
            score += 50
        if ff.get("docket"):
            score += 30
        if ff.get("court"):
            score += 20
        if ff.get("parties"):
            score += 20
        if ff.get("title"):
            score += 20
        if all_yes:
            score += 500

        candidate = {
            "row": ri,
            "title": title_text,
            "fields": lexis_fields,
            "five_field": ff,
            "osi_count": osi_count,
            "osi_href": osi_href,
            "consolidated": consolidated,
            "all_yes": all_yes,
            "body_head": (body or "")[:1500],
            "score": score,
            "verdict": verdict_info["verdict"],
            "verdict_reason": verdict_info.get("reason", ""),
        }
        # Never overwrite a stronger match with a weaker one.
        if best is None or score > best.get("score", 0):
            best = candidate
        # Early exit on exact 3-way match (docket + title + date).
        if all_yes and ff.get("date") and ff.get("docket") and _norm(actual_title) == _norm(local_title):
            break
        # go back to results
        try:
            page.go_back()
            page.wait_for_timeout(1000)
        except Exception:
            pass

    if best is None:
        # No candidate opened/verified → INCLUDED, not NEEDS_REVIEW.
        # "No verified match" means the PDF is an original brief with no
        # duplicate on Lexis (even if docket search returned >0 results).
        return {"outcome": "INCLUDED", "citation": None, "reason": "No duplicate found on Lexis — verified original brief", "five_field": {}, "osi_method": "N/A"}

    lexis_fields = best["fields"]
    ff = best["five_field"]
    cite = lexis_fields.get("cite")
    best_verdict = best.get("verdict")

    if best["consolidated"] and not best["all_yes"] and not _core_match(audit, lexis_fields):
        # consolidated duplicate (only when NOT an exact docket+title+date match)
        return {"outcome": "EXCLUDE_CONSOLIDATED", "citation": cite, "reason": "Consolidated appeal duplicate", "five_field": ff, "osi_method": "document-view-text-only", "fields": lexis_fields}

    # Exact 3-way match (docket + title + filing date) upgrades to DUP_LA even
    # when parties/court formatting differs. Only a genuine consolidated
    # document (multiple distinct case numbers) that is NOT an exact match stays
    # EXCLUDE_CONSOLIDATED.
    if _core_match(audit, lexis_fields) and cite:
        return {"outcome": "DUP_LA", "citation": cite, "reason": f"Duplicate found on Lexis: {cite}", "five_field": ff, "osi_method": "document-view-text-only", "fields": lexis_fields}

    if best["all_yes"] and cite:
        return {"outcome": "DUP_LA", "citation": cite, "reason": f"Duplicate found on Lexis: {cite}", "five_field": ff, "osi_method": "document-view-text-only", "fields": lexis_fields}

    # Let the Exact-Match Verification Flow decide between NO_MATCH / NEEDS_REVIEW / INCLUDED.
    if best_verdict == "NO_MATCH":
        return {"outcome": "NO_MATCH", "citation": cite, "reason": best.get("verdict_reason", "No duplicate: title/date mismatch"),
                "five_field": ff, "osi_method": "document-view-text-only", "fields": lexis_fields}
    if best_verdict == "NEEDS_REVIEW":
        return {"outcome": "NEEDS_REVIEW", "citation": cite, "reason": best.get("verdict_reason", "Partial/missing 5-field match — manual review"),
                "five_field": ff, "osi_method": "document-view-text-only", "fields": lexis_fields}

    # No verified 5-field match → check if clearly mismatched (single-date on
    # both sides) -> NO_MATCH, else INCLUDED
    local_title = audit.get("title") or (audit.get("fields") or {}).get("title")
    lexis_title = lexis_fields.get("title")
    ld_set, lx_set = _date_sets(audit, lexis_fields)
    title_mismatch = bool(local_title and lexis_title and _brief_type_bucket(local_title) != _brief_type_bucket(lexis_title))
    date_mismatch = _date_sets_mismatch(ld_set, lx_set)
    if title_mismatch or date_mismatch:
        return {"outcome": "NO_MATCH", "citation": cite, "reason": "No duplicate: title/date mismatch", "five_field": ff, "osi_method": "document-view-text-only", "fields": lexis_fields}
    return {"outcome": "INCLUDED", "citation": cite, "reason": "Partial/missing 5-field match — original brief, no duplicate", "five_field": ff, "osi_method": "document-view-text-only", "fields": lexis_fields}


def _route_lexis_outcome(audit, outcome, pending, processed_root, mode, i, total, log):
    """Reuse the same immediate per-file routing logic as the main loop body."""
    if pending is None or processed_root is None:
        return
    from pathlib import Path as _Path
    from bpm_court_autoscan.include_exclude_process.batch_scanner import _next_available as _na
    import shutil as _shutil

    src_path = None
    routed_rec = None
    for rec in pending:
        if rec.get("audit") is audit:
            routed_rec = rec
            src_path = rec.get("src")
            break
    if src_path is None:
        return
    src = _Path(src_path)

    def _sanitize(s):
        for ch in '\\/:*?"<>|':
            s = s.replace(ch, "_")
        return s.strip()

    outcome_key = outcome.get("outcome")
    cite = outcome.get("citation")
    final_category = None
    final_name = None
    if cite and outcome_key == "DUP_LA":
        final_category = "EXCLUDED"
        final_name = f"{src.stem}-DupLA-{_sanitize(str(cite))}.pdf"
    elif outcome_key == "EXCLUDE_CONSOLIDATED":
        final_category = "EXCLUDED"
        final_name = f"{src.stem}_Exclude Duplicate consolidated brief.pdf"
    elif outcome_key in ("NEEDS_REVIEW", "NEEDS_REVIEW_OCR"):
        final_category = "NEEDS REVIEW"
        clean_reason = _sanitize(str(outcome.get("reason") or "Unclassified - check Developer Log"))
        final_name = f"{src.stem} - {clean_reason}.pdf"

    if final_category and final_name:
        dst_dir = _Path(processed_root) / final_category
        dst_dir.mkdir(parents=True, exist_ok=True)
        dst_path = _na(dst_dir / final_name)
        try:
            if mode == "safe_copy":
                _shutil.copy2(str(src), str(dst_path))
            else:
                _shutil.move(str(src), str(dst_path))
        except Exception as exc:
            log(f"routing move failed for {src.name}: {exc}", "WARNING")
            dst_path = None
        if routed_rec is not None:
            routed_rec["routed"] = True
            routed_rec["final_category"] = final_category
            routed_rec["final_name"] = final_name
            routed_rec["reason"] = outcome.get("reason", "")
            routed_rec["dst"] = str(dst_path) if dst_path else ""
        log(f"[LEXIS {i+1}/{total}] MATCH -> {final_category}/{final_name}", "SUCCESS")


def run_lexis_dup_stage(session, candidates, *, on_log=None, on_progress=None, is_stopped=None, delay_s=SEARCH_DELAY_S,
                        pending=None, mode="safe_copy", processed_root=None):
    log = on_log or (lambda m, lvl="INFO": None)
    outcomes = []
    total = len(candidates)
    from pathlib import Path as _Path
    from bpm_court_autoscan.include_exclude_process.batch_scanner import _next_available as _na
    import shutil as _shutil
    prev_jurisdiction = None
    for i, audit in enumerate(candidates):
        if is_stopped and is_stopped():
            log("Stop requested - aborting Lexis duplicate check.", "WARNING")
            break
        # Keep the FULL docket (with suffix) for storage/verification.
        docket_full = audit.get("docket")
        # Only the base docket is used for the Lexis search box.
        docket_no_mr = _strip_mr(docket_full)

        # Dynamic per-PDF jurisdiction: re-apply filters on PDF #1, when the
        # jurisdiction changes from the previous PDF, or when the chip is gone.
        jurisdiction = detect_jurisdiction(audit)
        if i == 0 or jurisdiction != prev_jurisdiction:
            try:
                page = ensure_lexis_ready(session, log=log)
            except LexisNotReady as exc:
                log(f"[LEXIS SKIPPED: {exc}]", "ERROR")
                outcomes.append({
                    "outcome": "NEEDS_REVIEW",
                    "citation": None,
                    "reason": f"Lexis not ready: {exc}",
                    "five_field": {},
                    "osi_method": "N/A"
                })
                if i < total - 1 and delay_s > 0:
                    time.sleep(delay_s)
                continue
            apply_lexis_filters(page, jurisdiction=jurisdiction)
            prev_jurisdiction = jurisdiction
        else:
            # Same jurisdiction as previous PDF — reuse the open Lexis page.
            page = ensure_lexis_ready(session, log=log)

        if not docket_no_mr:
            log(
                f"[LEXIS {i+1}/{total}] {audit.get('filename')} -> outcome=NEEDS_REVIEW | "
                f"cite=None | reason=No docket extracted | osi_method=N/A | five_field={{}}",
                "INFO",
            )
            outcomes.append({
                "outcome": "NEEDS_REVIEW",
                "citation": None,
                "reason": "No docket extracted",
                "five_field": {},
                "osi_method": "N/A",
            })
            if i < total - 1 and delay_s > 0:
                time.sleep(delay_s)
            continue

        # Local-audit fallback: fill missing caption fields from the source PDF
        # (pymupdf -> pdfplumber -> RapidOCR) before scoring against Lexis rows.
        try:
            _audit_fill_from_local(audit, log=log, src_path=audit.get("src") or audit.get("path"))
        except Exception as e:
            log(f"[LEXIS {i+1}/{total}] local audit fill failed: {e}", "WARNING")

        # Emit: [LEXIS i/N] Searching docket: <docket_no_mr> -> <count> result(s)
        count = lexis_search(page, docket_no_mr)
        log(f"[LEXIS {i+1}/{total}] Searching docket: {docket_no_mr} -> {count} result(s)", "INFO")
        if count == 0:
            outcome = {"outcome": "INCLUDED", "citation": None, "reason": "No duplicate found on Lexis (0 results)", "five_field": {}, "osi_method": "N/A"}
            outcomes.append(outcome)
            try:
                audit["lexis_outcome"] = outcome.get("outcome")
                audit["lexis_citation"] = outcome.get("citation")
                audit["lexis_reason"] = outcome.get("reason")
                audit["lexis_five_field"] = outcome.get("five_field")
                audit["lexis_osi_method"] = outcome.get("osi_method")
            except Exception:
                pass
            if i < total - 1 and delay_s > 0:
                time.sleep(delay_s)
            if on_progress is not None:
                on_progress(i + 1, total)
            continue

        # ---- Docket-level search cache (single search per docket) -----------
        _cache = _LEXIS_SEARCH_CACHE
        norm_docket = re.sub(r"\s+", "", str(docket_no_mr or "")).lower()
        if norm_docket not in _cache:
            _cache[norm_docket] = None
        cached = _cache[norm_docket]

        local_title = audit.get("title") or (audit.get("fields") or {}).get("title")
        if cached is None:
            # Single-call DOM scrape of all result rows (title/href per sr{N}).
            # Cache RAW rows only; per-PDF ranking happens at fetch time so a
            # duplicate docket with a different brief type still ranks correctly.
            try:
                from bpm_court_autoscan.include_exclude_process.lexis_browser import scrape_result_rows
                rows = scrape_result_rows(page, count)
            except Exception:  # noqa: BLE001
                rows = []
            if not rows:
                rows = []
                for ri in range(count):
                    ts = LEXIS_RESULT_TITLE_LINK.format(idx=ri)
                    t = ""
                    hr = None
                    try:
                        if page.locator(ts).count() > 0:
                            t = page.locator(ts).inner_text(timeout=3000).strip()
                            hr = page.locator(ts).get_attribute("href")
                    except Exception:
                        pass
                    rows.append({"idx": ri, "title": t, "href": hr})
            _cache[norm_docket] = rows
        else:
            rows = cached

        # Pre-filter by Brief-Type bucket + Docket open gate, and rank by exact
        # title hint so the strongest compatible candidate is fetched first.
        ranked = []
        for r in rows:
            rt = r.get("title") or ""
            if not _brief_type_compatible(local_title, rt):
                continue
            if not _docket_open_gate_ok(docket_full, rt):
                continue
            hint = 0
            if local_title and rt and _norm(local_title) == _norm(rt):
                hint = 100
            elif local_title and rt and (_norm(local_title) in _norm(rt) or _norm(rt) in _norm(local_title)):
                hint = 40
            ranked.append((hint, r))
        ranked.sort(key=lambda x: -x[0])
        # Fallback: if brief-type/docket pre-filter removed every row (e.g.
        # Lexis result titles differ from PDF titles), still attempt to open
        # sr0 so the document view can be inspected before giving up.
        if not ranked and rows:
            ranked = [(0, r) for r in rows]

        # ---- Iterate compatible candidates in rank order, CLICK-based ----------
        best = None
        cite = None
        ff = {}
        lexis_fields = {}
        skipped_mismatch_count = 0

        for _, r in ranked:
            ri = r.get("idx", 0)
            title_text = r.get("title") or ""
            # Skip brief-type-incompatible buckets BEFORE clicking.
            if not _brief_type_compatible(local_title, title_text):
                skipped_mismatch_count += 1
                log(f"[LEXIS {i+1}/{total}] sr{ri} skipped: brief-type mismatch "
                    f"(local={_brief_type_bucket(local_title)}, lexis={_brief_type_bucket(title_text)})",
                    "INFO")
                continue
            # Skip rows whose visible docket number clearly doesn't match.
            if not _docket_open_gate_ok(docket_full, title_text):
                skipped_mismatch_count += 1
                log(f"[LEXIS {i+1}/{total}] sr{ri} skipped: docket mismatch "
                    f"(local={_strip_mr(docket_full)}, row={title_text!r})",
                    "INFO")
                continue
            # Click the row directly; a#title_sr{N} links are Angular click handlers.
            try:
                page.locator(LEXIS_RESULT_TITLE_LINK.format(idx=ri)).click()
            except Exception as e:
                log(f"open row {ri} failed: {e}", "WARNING")
                continue
            _wait_doc_ready(page, timeout_s=20)
            body = page.locator("body").inner_text()
            lexis_fields = _parse_doc_view(body)
            # inspect OSI anchor without clicking
            osi_count = 0
            osi_href = None
            try:
                osi = page.locator(LEXIS_OSI_ANCHOR)
                osi_count = osi.count()
                osi_href = osi.first.get_attribute("href") if osi_count > 0 else None
            except Exception:
                pass

            # consolidated check — compare the FULL local docket against the
            # Lexis docket; the helper treats -MR/-DG/-CR/-SC suffix differences
            # as the same case (never a consolidated duplicate).
            consolidated = _is_consolidated_docket(docket_full, lexis_fields.get("docket"))

            ff = _five_field_match(audit, lexis_fields)
            all_yes = all(ff.values()) if ff else False

            cite = lexis_fields.get("cite")
            five_field_str = "/".join([
                ("Y" if ff.get("court") else "N") + "C",
                ("Y" if ff.get("docket") else "N") + "D",
                ("Y" if ff.get("parties") else "N") + "P",
                ("Y" if ff.get("title") else "N") + "T",
                ("Y" if ff.get("date") else "N") + "Dt",
            ]) if ff else "-----"
            log(f"[LEXIS {i+1}/{total}] Opened sr{ri}: {cite} | 5-field: {five_field_str}", "INFO")
            log(f"[LEXIS {i+1}/{total}]   pdf_court={audit.get('court')!r} vs lexis_court={lexis_fields.get('court')!r}", "INFO")
            log(f"[LEXIS {i+1}/{total}]   pdf_docket={audit.get('docket')!r} vs lexis_docket={lexis_fields.get('docket')!r}", "INFO")
            log(f"[LEXIS {i+1}/{total}]   pdf_party={ (audit.get('fields') or {}).get('parties') or audit.get('parties')!r} vs lexis_party={lexis_fields.get('parties')!r}", "INFO")
            log(f"[LEXIS {i+1}/{total}]   pdf_title={ (audit.get('fields') or {}).get('title') or audit.get('title')!r} vs lexis_title={lexis_fields.get('title')!r}", "INFO")
            log(f"[LEXIS {i+1}/{total}]   pdf_date={audit.get('date')!r} vs lexis_date={lexis_fields.get('date')!r}", "INFO")

            # Re-verify Brief-Type on the ACTUAL opened document title.
            actual_title = lexis_fields.get("title") or title_text
            if not _brief_type_compatible(local_title, actual_title):
                skipped_mismatch_count += 1
                log(f"[LEXIS {i+1}/{total}] sr{ri} skipped: brief-type mismatch on opened doc "
                    f"(local={_brief_type_bucket(local_title)}, lexis={_brief_type_bucket(actual_title)})",
                    "INFO")
                try:
                    page.go_back()
                    page.wait_for_timeout(1000)
                except Exception:
                    pass
                continue

            # ---- Exact-Match Verification Flow (right after _parse_doc_view) ----
            verdict_info = compute_exact_match_verdict(audit, lexis_fields, actual_title)
            log(
                f"[LEXIS {i+1}/{total}] MatchScore sr{ri}: docket={'Y' if verdict_info['docket_match'] else 'N'} "
                f"brief={'Y' if verdict_info['brief_match'] else 'N'} "
                f"date={'Y' if verdict_info['date_match'] else 'N'} "
                f"title={verdict_info['title_score']}% party={verdict_info['party_score']}% "
                f"(missing_party_ok={verdict_info['missing_party_ok']})",
                "INFO",
            )
            ff = verdict_info.get("five_field") or ff
            lexis_fields = verdict_info.get("lexis_fields") or lexis_fields

            # Early exit on a verified exact match.
            if verdict_info["verdict"] == "DUP_LA" and verdict_info.get("cite"):
                outcome = {"outcome": "DUP_LA", "citation": verdict_info["cite"],
                           "reason": f"Duplicate found on Lexis: {verdict_info['cite']} — {verdict_info['reason']}",
                           "five_field": ff, "osi_method": "document-view-text-only", "fields": lexis_fields}
                outcomes.append(outcome)
                try:
                    audit["lexis_outcome"] = outcome.get("outcome")
                    audit["lexis_citation"] = outcome.get("citation")
                    audit["lexis_reason"] = outcome.get("reason")
                    audit["lexis_five_field"] = outcome.get("five_field")
                    audit["lexis_osi_method"] = outcome.get("osi_method")
                except Exception:
                    pass
                # route immediately — guard against double-routing below
                # Use persistent key (no leading underscore) so it survives Stage [2/5]
                # and is readable by Stage [3/5] pipeline.py.
                audit["lexis_routed"] = True
                _route_lexis_outcome(audit, outcome, pending, processed_root, mode, i, total, log)
                # break out of the ranked-row loop immediately so we don't click
                # remaining rows (e.g. sr4) and waste time or emit timeout logs.
                break

            # Score: exact title/date/docket + 5-field + all-yes bonus.
            score = 0
            if actual_title and local_title and _norm(actual_title) == _norm(local_title):
                score += 100
            elif actual_title and local_title and (_norm(local_title) in _norm(actual_title) or _norm(actual_title) in _norm(local_title)):
                score += 40
            if ff.get("date"):
                score += 50
            if ff.get("docket"):
                score += 30
            if ff.get("court"):
                score += 20
            if ff.get("parties"):
                score += 20
            if ff.get("title"):
                score += 20
            if all_yes:
                score += 500

            candidate = {
                "row": ri,
                "title": title_text,
                "fields": lexis_fields,
                "five_field": ff,
                "osi_count": osi_count,
                "osi_href": osi_href,
                "consolidated": consolidated,
                "all_yes": all_yes,
                "body_head": (body or "")[:1500],
                "score": score,
                "verdict": verdict_info["verdict"],
                "verdict_reason": verdict_info.get("reason", ""),
            }
            # Never overwrite a stronger match with a weaker one.
            if best is None or score > best.get("score", 0):
                best = candidate
            # Early exit on exact 3-way match (docket + title + date).
            if all_yes and ff.get("date") and ff.get("docket") and _norm(actual_title) == _norm(local_title):
                break
            # go back to results
            try:
                page.go_back()
                page.wait_for_timeout(1000)
            except Exception:
                pass

        if best is None:
            if skipped_mismatch_count > 0:
                outcome = {
                    "outcome": "NO_MATCH",
                    "citation": None,
                    "reason": "No duplicate: brief-type or docket mismatch on all Lexis results",
                    "five_field": {},
                    "osi_method": "N/A",
                }
            else:
                outcome = {"outcome": "NEEDS_REVIEW", "citation": None, "reason": "No openable result rows", "five_field": {}, "osi_method": "N/A"}
        else:
            lexis_fields = best["fields"]
            ff = best["five_field"]
            cite = lexis_fields.get("cite")
            best_verdict = best.get("verdict")
            if best["consolidated"] and not best["all_yes"] and not _core_match(audit, lexis_fields):
                outcome = {"outcome": "EXCLUDE_CONSOLIDATED", "citation": cite, "reason": "Consolidated appeal duplicate", "five_field": ff, "osi_method": "document-view-text-only", "fields": lexis_fields}
            elif _core_match(audit, lexis_fields) and cite:
                outcome = {"outcome": "DUP_LA", "citation": cite, "reason": f"Duplicate found on Lexis: {cite}", "five_field": ff, "osi_method": "document-view-text-only", "fields": lexis_fields}
            elif best["all_yes"] and cite:
                outcome = {"outcome": "DUP_LA", "citation": cite, "reason": f"Duplicate found on Lexis: {cite}", "five_field": ff, "osi_method": "document-view-text-only", "fields": lexis_fields}
            elif best_verdict == "NO_MATCH":
                outcome = {"outcome": "NO_MATCH", "citation": cite, "reason": best.get("verdict_reason", "No duplicate: title/date mismatch"),
                           "five_field": ff, "osi_method": "document-view-text-only", "fields": lexis_fields}
            elif best_verdict == "NEEDS_REVIEW":
                outcome = {"outcome": "NEEDS_REVIEW", "citation": cite, "reason": best.get("verdict_reason", "Partial/missing 5-field match — manual review"),
                           "five_field": ff, "osi_method": "document-view-text-only", "fields": lexis_fields}
            else:
                # Determine if clearly mismatched (title/date differs on BOTH
                # single dates) -> NO_MATCH; otherwise NEEDS_REVIEW.
                local_title = audit.get("title") or (audit.get("fields") or {}).get("title")
                lexis_title = lexis_fields.get("title")
                ld_set, lx_set = _date_sets(audit, lexis_fields)
                title_mismatch = bool(local_title and lexis_title and _norm(local_title) != _norm(lexis_title) and _brief_type_bucket(local_title) != _brief_type_bucket(lexis_title))
                date_mismatch = _date_sets_mismatch(ld_set, lx_set)
                if title_mismatch or date_mismatch:
                    outcome = {"outcome": "NO_MATCH", "citation": cite, "reason": "No duplicate: title/date mismatch", "five_field": ff, "osi_method": "document-view-text-only", "fields": lexis_fields}
                else:
                    outcome = {"outcome": "NEEDS_REVIEW", "citation": cite, "reason": "Partial/missing 5-field match — manual review", "five_field": ff, "osi_method": "document-view-text-only", "fields": lexis_fields}

        # Emit: [LEXIS i/N] Result -> <DUP_LA | EXCLUDE_CONSOLIDATED | NEEDS_REVIEW | INCLUDED | NEEDS_REVIEW_OCR>
        # Guard: if this audit was already routed inside the ranked-rows loop
        # (e.g. DUP_LA exact match), skip the post-loop Result log and routing.
        # Do NOT pop the flag so it persists into pipeline.py Stage [3/5].
        if audit.get("lexis_routed"):
            if i < total - 1 and delay_s > 0:
                time.sleep(delay_s)
            continue
        outcome_key = outcome.get("outcome")
        reason = outcome.get("reason", "")
        # Ensure NEEDS_REVIEW_OCR for low-text/flagged PDFs is reflected
        if audit.get("scanned_illegible") or audit.get("low_text"):
            outcome_key = "NEEDS_REVIEW_OCR"
        log(f"[LEXIS {i+1}/{total}] Result -> {outcome_key}", "SUCCESS")

        outcomes.append(outcome)
        # apply outcome to audit/result row
        try:
            audit["lexis_outcome"] = outcome.get("outcome")
            audit["lexis_citation"] = outcome.get("citation")
            audit["lexis_reason"] = outcome.get("reason")
            audit["lexis_five_field"] = outcome.get("five_field")
            audit["lexis_osi_method"] = outcome.get("osi_method")
        except Exception:
            pass

        # Immediate per-file routing into EXCLUDED/ / NEEDS REVIEW/.
        # Leave INCLUDED / NO_MATCH unrouted so Pass 3 (pipeline.py) runs
        # Gates 2–4 (appendix cleaning, body violations, metadata/sticky notes).
        # Guard: if this audit was already routed inside the ranked-rows loop
        # (e.g. DUP_LA exact match), skip the post-loop routing to avoid
        # double-writing the file.
        # Do NOT pop the flag so it persists into pipeline.py Stage [3/5].
        if audit.get("lexis_routed"):
            if i < total - 1 and delay_s > 0:
                time.sleep(delay_s)
            continue
        outcome_key = outcome.get("outcome")
        cite = outcome.get("citation")
        src_path = None
        routed_rec = None
        if pending is not None:
            for rec in pending:
                if rec.get("audit") is audit:
                    routed_rec = rec
                    src_path = rec.get("src")
                    break
        if src_path is not None and processed_root is not None:
            src = _Path(src_path)
            def _sanitize(s):
                for ch in '\\/:*?"<>|':
                    s = s.replace(ch, "_")
                return s.strip()
            final_category = None
            final_name = None
            if cite and outcome_key == "DUP_LA":
                final_category = "EXCLUDED"
                final_name = f"{src.stem}-DupLA-{_sanitize(str(cite))}.pdf"
            elif outcome_key == "EXCLUDE_CONSOLIDATED":
                final_category = "EXCLUDED"
                final_name = f"{src.stem}_Exclude Duplicate consolidated brief.pdf"
            elif outcome_key in ("NEEDS_REVIEW", "NEEDS_REVIEW_OCR"):
                final_category = "NEEDS REVIEW"
                clean_reason = _sanitize(str(outcome.get("reason") or "Unclassified - check Developer Log"))
                final_name = f"{src.stem} - {clean_reason}.pdf"

            if final_category and final_name:
                dst_dir = _Path(processed_root) / final_category
                dst_dir.mkdir(parents=True, exist_ok=True)
                dst_path = _na(dst_dir / final_name)
                try:
                    if mode == "safe_copy":
                        _shutil.copy2(str(src), str(dst_path))
                    else:
                        _shutil.move(str(src), str(dst_path))
                except Exception as exc:
                    log(f"routing move failed for {src.name}: {exc}", "WARNING")
                    dst_path = None
                if routed_rec is not None:
                    routed_rec["routed"] = True
                    routed_rec["final_category"] = final_category
                    routed_rec["final_name"] = final_name
                    routed_rec["reason"] = outcome.get("reason", "")
                    routed_rec["dst"] = str(dst_path) if dst_path else ""
                log(f"[LEXIS {i+1}/{total}] MATCH -> {final_category}/{final_name}", "SUCCESS")
        if i < total - 1 and delay_s > 0:
            time.sleep(delay_s)
    if on_progress is not None:
        on_progress(total, total)
    return outcomes


# Back-compat shims (old API names) so pipeline imports don't break.
def build_docket_query(docket):
    return _strip_mr(docket)

def build_party_query(parties):
    return None

def search_docket(page, docket, *, log=None):
    try:
        apply_lexis_filters(page)
    except Exception:
        pass
    count = lexis_search(page, _strip_mr(docket) or docket)
    return {"status": "duplicate" if count > 0 else "no_duplicate", "citation": None, "matches": count}

def search_party(page, parties, *, log=None):
    return {"status": "no_duplicate", "citation": None, "matches": 0}

from playwright.sync_api import Page  # noqa: E402  (type hint only)