"""Pure month/date parsing and docket extraction from source PDFs."""

from __future__ import annotations

import calendar
import re
from dataclasses import dataclass, field
from datetime import date
from pathlib import Path

from bpm_court_autoscan.docket_list import DOCKET_PATTERN

MONTH_NAME_TO_NUM: dict[str, int] = {
    calendar.month_name[m].upper(): m for m in range(1, 13)
}
MONTH_ABBR_TO_NUM: dict[str, int] = {
    calendar.month_abbr[m].upper(): m for m in range(1, 13)
}

_MONTH_LABEL_RE = re.compile(r"^\s*([A-Za-z]+)\s+(\d{4})\s*$")
_MOTION_LIST_FILENAME_RE = re.compile(
    r"(\d{2})-(\d{2})-(\d{4})_(?:MOTION|HANDDOWN)_LIST\.pdf$", re.IGNORECASE
)

# Row pattern for per-entry extraction. Ground truth (12-04-2026_MOTION_LIST.pdf,
# 12-02-2026_HANDDOWN_LIST.pdf): each case row is
# "<Title> <YYYY-NNNNN>[ +N] [OPN] <document>.pdf", e.g.
#   "Barnes v City of New York 2023-09789 M318404.pdf"
#   "256 Pacific Development LLC v Territo 2026-00721 +1 M318363.pdf"
#   "U.S. Bank Trust National Association v Khan 2025-01776 OPN D82168.pdf"
# Rows without a docket ("Mtr of Applications to Withdraw Appeals ...") do not
# match and are skipped. Titles may contain digit runs that are NOT dockets
# ("63-37 MET Ave. Corp.", "256 Pacific Development LLC", "128 Robinson
# Avenue"), so the docket is anchored to the trailing ".pdf" document name.
# The title and document are optional so docket-only lines (no case title, no
# document name) still yield an entry instead of being dropped.
_CASE_ROW_RE = re.compile(
    r"^(?:(?P<title>.+?)\s+)?(?P<docket>\d{4}-\d{4,6})"
    r"(?:\s+\+\d+)?(?:\s+OPN)?"
    r"(?:\s+(?P<document>\S+\.pdf))?\s*$",
    re.IGNORECASE | re.MULTILINE,
)
_CASE_ROW_RE_DOCKET = re.compile(r"\d{4}-\d{4,6}$")
_TEXT_MONTH_DAY_YEAR_RE = re.compile(
    r"\b([A-Za-z]+)\s+(\d{1,2}),?\s+(\d{4})\b"
)
_TEXT_NUMERIC_DATE_RE = re.compile(r"\b(\d{1,2})[/-](\d{1,2})[/-](\d{4})\b")
_ISO_DATE_RE = re.compile(r"\b(\d{4})-(\d{2})-(\d{2})\b")

KIND_MOTION_LIST = "MOTION_LIST"
KIND_DECISION = "DECISION"


@dataclass
class MonthOption:
    """Represents an available month on the handdowns page."""

    label: str
    year: int
    month: int
    url: str = ""
    form_data: dict[str, str] | None = None

    @property
    def month_key(self) -> str:
        return f"{self.year:04d}-{self.month:02d}"


@dataclass
class HandDown:
    """Represents one motion list or decision PDF listed for a month."""

    kind: str  # KIND_MOTION_LIST or KIND_DECISION
    date: str  # Display date, e.g. "DECEMBER 11, 2026"
    filename: str
    url: str
    status: str = "Not scanned"
    date_iso: str = ""
    dockets: list[str] = field(default_factory=list)


@dataclass
class CaseEntry:
    """One case row from a motion/handdown list PDF.

    Preserves the Title <-> Case Number <-> Document association for a single
    entry, unlike extract_dockets_from_text which flattens dockets across the
    whole document.
    """

    title: str
    docket: str
    document: str  # Server's suggested document filename, e.g. "D82445.pdf"


def parse_month_label(label: str) -> tuple[int, int]:
    """Parse a month label like 'DECEMBER 2026' into (year, month). Raises ValueError on bad input."""
    if not isinstance(label, str) or not label.strip():
        raise ValueError(f"Invalid month label: {label!r}")

    match = _MONTH_LABEL_RE.match(label)
    if not match:
        raise ValueError(f"Invalid month label format: {label!r}")

    month_token = match.group(1).upper()
    year = int(match.group(2))
    if year < 1900 or year > 2100:
        raise ValueError(f"Year out of range in month label: {label!r}")

    month = MONTH_NAME_TO_NUM.get(month_token) or MONTH_ABBR_TO_NUM.get(month_token)
    if month is None:
        raise ValueError(f"Unknown month name in label: {label!r}")

    return (year, month)


def format_month_label(year: int, month: int) -> str:
    """Format (year, month) into 'DECEMBER 2026'."""
    if month < 1 or month > 12:
        raise ValueError(f"Invalid month number: {month}")
    return f"{calendar.month_name[month].upper()} {year:04d}"


def format_display_date(d: date) -> str:
    """Format a date object into 'DECEMBER 11, 2026'."""
    return f"{calendar.month_name[d.month].upper()} {d.day}, {d.year:04d}"


def parse_motion_list_date(filename_or_path: str) -> date:
    """Parse date from a list filename like '12-11-2026_MOTION_LIST.pdf'
    or '12-02-2026_HANDDOWN_LIST.pdf'."""
    if not isinstance(filename_or_path, str) or not filename_or_path.strip():
        raise ValueError(f"Invalid motion list filename: {filename_or_path!r}")

    basename = Path(filename_or_path.strip()).name
    match = _MOTION_LIST_FILENAME_RE.search(basename)
    if not match:
        raise ValueError(
            f"Filename does not match MM-DD-YYYY_(MOTION|HANDDOWN)_LIST.pdf: {filename_or_path!r}"
        )
    month, day, year = int(match.group(1)), int(match.group(2)), int(match.group(3))
    return date(year, month, day)


def parse_date_from_text(text: str) -> date:
    """Parse a calendar date from page text such as 'December 11, 2026' or '12/11/2026'."""
    if not isinstance(text, str) or not text.strip():
        raise ValueError("Empty date text")

    for match in _TEXT_MONTH_DAY_YEAR_RE.finditer(text):
        month_token = match.group(1).upper()
        month = MONTH_NAME_TO_NUM.get(month_token) or MONTH_ABBR_TO_NUM.get(month_token)
        if month is not None:
            return date(int(match.group(3)), month, int(match.group(2)))

    iso_match = _ISO_DATE_RE.search(text)
    if iso_match:
        return date(int(iso_match.group(1)), int(iso_match.group(2)), int(iso_match.group(3)))

    num_match = _TEXT_NUMERIC_DATE_RE.search(text)
    if num_match:
        return date(int(num_match.group(3)), int(num_match.group(1)), int(num_match.group(2)))

    raise ValueError(f"Could not parse date from text: {text!r}")


def parse_decision_date(link_text: str, url: str = "") -> date:
    """Parse a decision's date from link text or URL.

    TODO(verify): Confirm decision filename pattern and calendar layout on the live handdowns page.
    """
    for candidate in (link_text, url):
        if not candidate:
            continue
        try:
            return parse_date_from_text(candidate)
        except ValueError:
            continue
    raise ValueError(
        f"Could not parse decision date from link_text={link_text!r} url={url!r}"
    )


def extract_case_entries(text: str) -> list[CaseEntry]:
    """Extract per-entry case rows from motion/handdown list PDF text.

    TODO(verify): Confirm row format against additional real motion and handdown PDFs.

    Anchors each row on the trailing "<docket> [+N] [OPN] <document>.pdf"
    pattern so digit runs inside case titles are never misread as dockets.
    Rows with no docket number (e.g. "Mtr of Applications to Withdraw
    Appeals...", "Mtr of Scheduling Orders...") are skipped. Docket-only
    lines without a title or document name still yield an entry.
    """
    if not isinstance(text, str) or not text:
        return []
    entries: list[CaseEntry] = []
    seen_documents: set[str] = set()
    seen_dockets: set[str] = set()
    for match in _CASE_ROW_RE.finditer(text):
        docket = f"{match.group('docket')}"
        document = match.group("document") or ""
        title = (match.group("title") or "").strip()
        if document:
            if document in seen_documents:
                continue
            seen_documents.add(document)
        elif _CASE_ROW_RE_DOCKET.fullmatch(title):
            # Docket-only line: the optional-title match swallowed the
            # preceding bare docket; emit both as separate entries.
            for part in (title, docket):
                if part in seen_dockets:
                    continue
                seen_dockets.add(part)
                entries.append(CaseEntry(title="", docket=part, document=""))
            continue
        elif docket in seen_dockets:
            continue
        seen_dockets.add(docket)
        entries.append(CaseEntry(title=title, docket=docket, document=document))
    return entries


def extract_dockets_from_text(text: str) -> list[str]:
    """Extract and deduplicate normalized docket numbers from PDF text.

    TODO(verify): Confirm docket number pattern against a real motion list and a real decision PDF.
    """
    if not isinstance(text, str) or not text:
        return []
    dockets: list[str] = []
    seen: set[str] = set()
    for match in DOCKET_PATTERN.finditer(text):
        normalized = f"{match.group(1)}-{match.group(2)}"
        if normalized not in seen:
            seen.add(normalized)
            dockets.append(normalized)
    return dockets


def read_pdf_text(pdf_path: Path | str) -> str:
    """Read text from all pages of a PDF file using pypdf (imported lazily)."""
    from pypdf import PdfReader

    reader = PdfReader(str(pdf_path))
    pages_text: list[str] = []
    for page in reader.pages:
        pages_text.append(page.extract_text() or "")
    return "\n".join(pages_text)
