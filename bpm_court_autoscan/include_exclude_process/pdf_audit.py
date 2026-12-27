"""Stage [2/5] — Local PDF Metadata & BPM Rule Audit.

Extract Page 1 cover text (and detect scanned/illegible PDFs with low/empty text).
Extract the 5 key BPM fields: Docket Number, Court Name, Party Names,
Document Title, Document Date / Filed Date.

Respect ``self.court_mode_combo`` (AUTO, NY, KY, OH, and other jurisdictions when
detected). Apply initial local classification rules (never guess).

Exported symbols (pure — no Playwright, PySide6, or pypdf at module level).
"""

from __future__ import annotations

import re
from pathlib import Path
from typing import Any

# ---------------------------------------------------------------------------
# Text extraction & low-text detection
# ---------------------------------------------------------------------------

def _extract_page1_text(pdf_path: Path) -> str:
    """Extract the visible text of Page 1 of *pdf_path* using pypdf.

    pypdf is imported lazily inside the function so the module import graph
    stays pure (rule 10: no pypdf at module level).

    Returns the text string (possibly empty). Never raises; returns ``''`` on
    any error (missing file, encrypted, etc.).
    """
    try:
        from pypdf import PdfReader

        reader = PdfReader(str(pdf_path))
        if not reader.pages:
            return ""
        page = reader.pages[0]
        return (page.extract_text() or "").strip()
    except Exception:  # noqa: BLE001 — any error means "no text"
        return ""


def _is_scanned_illegible(text: str, *, min_chars: int = 30) -> bool:
    """Heuristic: treat the PDF as scanned / illegible when the visible text is
    very short (below *min_chars*). This is a necessary but *not sufficient*
    check — a real determination requires operator review (Stage [3/5])."""
    return len(text.strip()) < min_chars


# ---------------------------------------------------------------------------
# 5 key BPM field extractors (pure regex / string heuristics)
# ---------------------------------------------------------------------------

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
    m = re.match(r"^(\d{1,2})[/-](\d{1,2})[/-](\d{4})$", s)
    if m:
        mo, dy, yr = int(m.group(1)), int(m.group(2)), int(m.group(3))
        return f"{yr:04d}-{mo:02d}-{dy:02d}"
    m = re.match(r"^(\d{1,2})[/-](\d{1,2})[/-](\d{2})$", s)
    if m:
        mo, dy, yr = int(m.group(1)), int(m.group(2)), int(m.group(3))
        # assume 20xx
        return f"{2000+yr:04d}-{mo:02d}-{dy:02d}"
    m = re.match(r"^([A-Za-z]{3,9})\.?\s+(\d{1,2}),?\s+(\d{4})$", s)
    if m and m.group(1).lower() in _MONTHS:
        mo, dy, yr = _MONTHS[m.group(1).lower()], int(m.group(2)), int(m.group(3))
        return f"{yr:04d}-{mo:02d}-{dy:02d}"
    m = re.match(r"^(\d{4})-(\d{1,2})-(\d{1,2})$", s)
    if m:
        return f"{m.group(1)}-{int(m.group(2)):02d}-{int(m.group(3)):02d}"
    return None


def _extract_docket_number(text: str) -> str | None:
    """Look for a docket number pattern like ``YYYY-NNNNN`` or ``Case No. NNNNN``.

    Recognised patterns:
      - AD2: ``2023-09789`` (YYYY-NNNNN)
      - Kentucky Court of Appeals: ``2024-CA-0123`` (YYYY-CA-NNNN, with or
        without the -MR/-ME suffix)
      - Generic ``Case No.`` / ``Docket No.`` prefixes

    Returns the first match found or ``None``.
    """
    patterns = [
        r"\b\d{4}-\d{5}\b",  # e.g. 2023-12345 (AD2 pattern)
        r"\b\d{4}-CA-\d{3,6}(?:-(?:MR|ME))?\b",  # Kentucky: 2024-CA-0123(-MR/-ME)
        r"\b\d{4}\s+CA\s+\d{3,6}(?:\s+(?:MR|ME))?\b",  # Kentucky spaced: 2024 CA 0143 MR
        r"\bCase\s+No\.\s*[:#]?\s*\d{2,6}\b",
        r"\bDocket\s*[:#]?\s*\d{2,8}\b",
    ]
    for pat in patterns:
        m = re.search(pat, text, flags=re.IGNORECASE)
        if m:
            raw = m.group(0).strip().upper()
            # Normalize spaced KY dockets: "2024 CA 0143 MR" -> "2024-CA-0143-MR"
            m2 = re.match(r"(\d{4})\s+CA\s+(\d{3,6})(?:\s+(MR|ME))?", raw)
            if m2:
                d = f"{m2.group(1)}-CA-{m2.group(2)}"
                if m2.group(3):
                    d += f"-{m2.group(3)}"
                return d
            return raw
    return None


def _extract_court_name(text: str) -> str | None:
    """Look for a court name in the first page text.

    Returns the court name or ``None``.
    """
    patterns = [
        r"New York Supreme Court, Appellate Division, Second Department",
        r"Supreme Court of the State of New York[, ]*Appellate Division[: ]*\w+ Department",
        r"[A-Z][a-z]+\s+(?:Supreme|Circuit|District|Appellate)\s+Court",
        r"Supreme Court",
    ]
    for pat in patterns:
        m = re.search(pat, text, flags=re.IGNORECASE)
        if m:
            return m.group(0).strip()
    return None


def _extract_parties(text: str) -> str | None:
    """Extract party names from the first page.

    Returns a concise string or ``None``.
    """
    # "X v. Y" pattern: name-ish tokens on both sides.
    m = re.search(
        r"^([A-Z][A-Za-z0-9 .,'&\-]{2,60}?)\s+v(?:s?)\.\s+([A-Z][A-Za-z0-9 .,'&\-]{2,60})",
        text,
        flags=re.MULTILINE,
    )
    if m:
        return f"{m.group(1).strip()} v. {m.group(2).strip()}"
    return None


def _extract_document_title(text: str) -> str | None:
    """Look for a document title in the first page text.

    Returns the title or ``None``.
    """
    lines = [ln.strip() for ln in text.splitlines() if ln.strip()]
    for ln in lines[:12]:
        # All-caps short lines look like titles.
        if ln.isupper() and 3 <= len(ln.split()) <= 10:
            return ln
        if "Brief" in ln or "BRIEF" in ln:
            return ln
    return None


def _extract_document_date(text: str) -> str | None:
    """Look for a date in the first page text.

    Checks 5 sources in priority order, normalizes through ``_norm_date()``:
      1. Official filing date (``Filed`` / ``Dated`` stamp)
      2. ``FILED`` stamp
      3. Electronic filing stamp
      4. Certificate of service date
      5. Signature date
    Returns ``YYYY-MM-DD`` or ``None``.
    """
    patterns = [
        # 1. Official filing date / Filed stamp
        r"\b(?:Filed|Dated|Filed Stamp)[:\s]+([A-Z][a-z]+ \d{1,2},? \d{4})",
        # 1a. Specific case: "FILED" followed by date
        r"\bFILED\s*[\n\r]*\s*(\d{1,2}[/-]\d{1,2}[/-]\d{2,4})",
        r"\bFILED[:\s]+([A-Z][a-z]+ \d{1,2},? \d{4})",
        # 2. Stand-alone Month Day, Year
        r"\b([A-Z][a-z]+ \d{1,2},? \d{4})\b",
        # 3. MM/DD/YYYY or MM/DD/YY
        r"\b\d{1,2}/\d{1,2}/\d{2,4}\b",
        # 4. YYYY-MM-DD ISO format
        r"\b\d{4}-\d{2}-\d{2}\b",
        # 5. Certificate of service date
        r"\bCertificate[:\s]+of[:\s]+Service[:\s]+([A-Z][a-z]+ \d{1,2},? \d{4})",
        # 6. Signature date
        r"\bSignature[:\s]+([A-Z][a-z]+ \d{1,2},? \d{4})",
    ]
    for pat in patterns:
        m = re.search(pat, text, flags=re.IGNORECASE)
        if m:
            return _norm_date(m.group(1) if m.groups() else m.group(0))
    return None


# ---------------------------------------------------------------------------
# Court mode detection (respect self.court_mode_combo)
# ---------------------------------------------------------------------------

def detect_court_mode(text: str, court_mode: str | None = None) -> str:
    """Return the effective court mode.

    ``court_mode`` comes from the UI combo: ``"AUTO"``, ``"NY"``, ``"KY"``,
    ``"OH"``. When ``"AUTO"`` (or None), look for jurisdiction hints in the text;
    otherwise return the explicitly chosen mode.
    """
    if court_mode and court_mode != "AUTO":
        return court_mode

    lowered = (text or "").lower()
    if "new york" in lowered or "second department" in lowered or "ad2" in lowered:
        return "NY"
    if "kentucky" in lowered or "kentucky court of appeals" in lowered:
        return "KY"
    if "ohio" in lowered or "second district court of appeals" in lowered:
        return "OH"
    return "AUTO"


# ---------------------------------------------------------------------------
# Initial local classification rules (same semantic categories as batch_scanner)
# ---------------------------------------------------------------------------

# Filename-based title fallback for garbled / missing PDF text extraction.
# Keys are lowercased substrings of the PDF stem; value is the canonical brief title.
FILENAME_TITLE_FALLBACK = {
    "amicus": "Amicus Brief",
    "appellantreply": "Reply Brief",
    "replybrief": "Reply Brief",
    "appelleebrief": "Brief for Appellee",
    "appellantbrief": "Brief for Appellant",
    "crossappellant": "Brief for Cross-Appellant",
    "crossappellee": "Brief for Cross-Appellee",
}


def _title_from_filename(stem: str) -> str | None:
    """Map a PDF filename stem to a canonical brief title when PDF text extraction
    misses the docket or produces a garbled header-only title."""
    low = stem.lower()
    for key, title in FILENAME_TITLE_FALLBACK.items():
        if key in low:
            return title
    return None


def classify_pdf_local(pdf_path: Path, court_mode: str | None = None) -> dict[str, Any]:
    """Run the initial local classification on *pdf_path*.

    Returns a dict with:
      - ``category``: INCLUDED / EXCLUDED / NEEDS_REVIEW / AI_REVIEW
      - ``reason``: short human-readable reason
      - ``docket``: extracted docket or None
      - ``court``: detected court name or None
      - ``date``: extracted document date or None
      - ``fields``: dict of the 5 BPM fields (docket/court/parties/title/date)
      - ``scanned_illegible``: True when Page 1 has very little readable text
      - ``court_mode``: effective court mode (AUTO/NY/KY/OH)

    This is the *initial* classifier — the final classification after Live Lexis
    duplicate checking happens in Stage [3/5].
    """
    text = _extract_page1_text(pdf_path)
    scanned_illegible = _is_scanned_illegible(text)

    docket = _extract_docket_number(text)
    court = _extract_court_name(text)
    parties = _extract_parties(text)
    title = _extract_document_title(text)
    date = _extract_document_date(text)
    mode = detect_court_mode(text, court_mode)

    # Filename fallback for garbled/missing title extraction.
    title_source = "pdf-text"
    if not title or title.startswith("COURT OF APPEALS COURT OF"):
        fb = _title_from_filename(pdf_path.stem)
        if fb:
            title = fb
            title_source = "filename-fallback"
    # Court fallback for Kentucky recon PDFs (header often garbled).
    court_source = "pdf-text"
    if not court:
        low_text = (text or "").lower()
        if "kentucky" in low_text or "ky" in pdf_path.name.lower():
            court = "Kentucky Court of Appeals"
            court_source = "filename-fallback"
    # Log which fields came from PDF text vs filename fallback.
    print(
        f"[PDF EXTRACT] {pdf_path.name} -> docket={docket!r} court={court!r} "
        f"parties={parties!r} title={title!r} (source={title_source}) "
        f"date={date!r} court_source={court_source}"
    )

    stem = pdf_path.stem.lower()
    path_str = (pdf_path.parent.as_posix() + "/" + pdf_path.name).lower()

    reason_parts: list[str] = []

    if any(kw in stem for kw in ("consolidated", "duplicate")):
        category = "EXCLUDED"
        reason_parts.append("consolidated appeal / exact duplicate")
    elif any(kw in path_str for kw in ("adoption", "tpr", "juvenile", "sexual offense", "sexual_offense")):
        category = "EXCLUDED"
        reason_parts.append("ineligible document type (Adoption/TPR/Juvenile/Sexual Offense)")
    elif scanned_illegible:
        category = "NEEDS_REVIEW"
        reason_parts.append("unreadable / blurred scan (low text)")
    elif not docket:
        category = "NEEDS_REVIEW"
        reason_parts.append("missing required docket")
    elif any(kw in stem for kw in ("order", "notice", "opinion")):
        category = "EXCLUDED"
        reason_parts.append("non-brief document type (order/notice/opinion)")
    elif stem.startswith("ai_") or stem.startswith("ocr_"):
        category = "AI_REVIEW"
        reason_parts.append("AI review candidate")
    else:
        category = "INCLUDED"
        reason_parts.append("valid candidate brief")

    return {
        "category": category,
        "reason": " | ".join(reason_parts),
        "docket": docket,
        "court": court,
        "date": date,
        "fields": {
            "docket": docket,
            "court": court,
            "parties": parties,
            "title": title,
            "date": date,
        },
        "scanned_illegible": scanned_illegible,
        "court_mode": mode,
    }


__all__ = [
    "classify_pdf_local",
    "detect_court_mode",
    "_extract_page1_text",
    "_is_scanned_illegible",
]
