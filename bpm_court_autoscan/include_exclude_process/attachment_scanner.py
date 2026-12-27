"""Auto-Delete Removable Attachment Pages scanner.

Detects the appendix/attachment boundary in a PDF and scans only pages
AFTER that boundary for removable content (Westlaw attachments, medical
records, bank/financial records, confidential PII, divider/cover pages).
Pure module — no PySide6/Playwright imports; PyMuPDF imported lazily.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from pathlib import Path

BOUNDARY_TOKENS = ("APPENDIX", "EXHIBIT", "ATTACHMENT", "TAB")
WESTLAW_TOKENS = ("WESTLAW", "WESTLAW EDGE", "THOMSON REUTERS", "KEYCITE")
MEDICAL_TOKENS = (
    "MEDICAL RECORD", "HOSPITAL", "PATIENT", "DISCHARGE SUMMARY",
    "LAB REPORT", "DIAGNOSTIC REPORT", "NURSING NOTE", "CLINICAL NOTE",
    "PSYCHIATRIC EVALUATION", "PSYCHOLOGICAL EVALUATION", "PRESCRIPTION",
)
FINANCIAL_TOKENS = (
    "BANK STATEMENT", "ROUTING NUMBER", "ACCOUNT NUMBER",
    "CHECKING ACCOUNT", "SAVINGS ACCOUNT", "LOAN ACCOUNT",
    "MORTGAGE ACCOUNT", "DEPOSIT SLIP", "WIRE TRANSFER",
)
FILING_STAMP_RE = re.compile(
    r"\b(?:FILED|ENTERED|RECEIVED|STAMPED|CLERK\s+OF\s+COURT|E-?FILED)\b",
    re.I,
)
SSN_RE = re.compile(r"\b\d{3}-\d{2}-\d{4}\b")
DOB_RE = re.compile(r"\b(?:DOB|DATE OF BIRTH)\s*[:.]?\s*\d{1,2}[/-]\d{1,2}[/-]\d{2,4}\b", re.I)

PROTECTED_FRONT_PAGES = 2


@dataclass
class AttachmentScanResult:
    body_end_page: int = 0
    pages_to_delete: list[int] = field(default_factory=list)
    reasons_by_page: dict[int, str] = field(default_factory=dict)
    pages_to_verify: list[int] = field(default_factory=list)


def _page_text(page) -> str:
    try:
        return (page.get_text() or "").strip()
    except Exception:
        return ""


def _is_filed_stamp_only(text: str) -> bool:
    """Return True if a short/header page is primarily a filing/date stamp."""
    if not text:
        return False
    lines = [ln.strip() for ln in text.splitlines() if ln.strip()]
    if not lines or len(lines) > 6:
        return False
    joined = " ".join(lines)
    return bool(FILING_STAMP_RE.search(joined)) and len(joined) < 220


def _find_boundary(texts: list[str]) -> int:
    """Return 1-based page number of first sparse divider page after front matter,
    or 0 if none. Never treats pages 1-2 or filing stamps as a boundary."""
    for i, t in enumerate(texts, start=1):
        if i <= PROTECTED_FRONT_PAGES:
            continue
        if _is_filed_stamp_only(t):
            continue
        up = t.upper()
        if len(t) < 120 and any(tok in up for tok in BOUNDARY_TOKENS):
            return i
    return 0


def scan_removable_attachments(pdf_path: Path | str) -> AttachmentScanResult:
    import pymupdf

    result = AttachmentScanResult()
    doc = pymupdf.open(str(pdf_path))
    try:
        texts = [_page_text(doc[i]) for i in range(doc.page_count)]
        boundary = _find_boundary(texts)
        if boundary == 0 or boundary <= PROTECTED_FRONT_PAGES:
            result.body_end_page = doc.page_count
            return result
        result.body_end_page = boundary - 1

        page_reasons: dict[int, list[str]] = {}
        divider_candidates: set[int] = set()

        for i in range(boundary, doc.page_count + 1):
            if i <= PROTECTED_FRONT_PAGES:
                continue
            text = texts[i - 1]
            if _is_filed_stamp_only(text):
                continue

            up = text.upper()
            reasons: list[str] = []

            # Westlaw-generated attachments (not inline WL citations)
            has_westlaw_brand = any(tok in up for tok in WESTLAW_TOKENS)
            has_inline_wl_only = bool(re.search(r"\b\d{4}\s+WL\s+\d+\b", up)) and not (
                "WESTLAW EDGE" in up or "THOMSON REUTERS" in up or "KEYCITE" in up
            )
            if has_westlaw_brand and not has_inline_wl_only:
                reasons.append("Westlaw-generated attachment")

            # Lexis opinions must NOT be misclassified as Westlaw
            if "LEXIS" in up and "WESTLAW" not in up:
                reasons = [r for r in reasons if "Westlaw" not in r]

            # Medical records
            if any(tok in up for tok in MEDICAL_TOKENS):
                reasons.append("Medical record attachment")

            # Financial records
            if any(tok in up for tok in FINANCIAL_TOKENS):
                reasons.append("Bank/financial record attachment")

            # Confidential PII (ignore standalone filing/date stamps)
            if SSN_RE.search(text) or DOB_RE.search(text):
                reasons.append("Confidential PII")

            # Track sparse divider pages for conditional removal if adjacent to a deleted page
            if len(text) < 120 and any(tok in up for tok in BOUNDARY_TOKENS):
                divider_candidates.add(i)

            if reasons:
                page_reasons[i] = reasons
            elif len(text) < 40:
                result.pages_to_verify.append(i)

        # Include divider pages only when immediately preceding a removed attachment
        for div_page in sorted(divider_candidates):
            if (div_page + 1) in page_reasons:
                page_reasons.setdefault(div_page, []).append("Appendix divider/cover page")

        for pno in sorted(page_reasons):
            result.pages_to_delete.append(pno)
            result.reasons_by_page[pno] = "; ".join(dict.fromkeys(page_reasons[pno]))
    finally:
        doc.close()
    return result


def detect_westlaw_page(text: str) -> bool:
    up = (text or "").upper()
    if "LEXIS" in up and "WESTLAW" not in up:
        return False
    if re.search(r"\b\d{4}\s+WL\s+\d+\b", up) and "WESTLAW EDGE" not in up and "THOMSON REUTERS" not in up and "KEYCITE" not in up:
        if "WESTLAW" not in up.replace("WL", ""):
            return False
    return any(tok in up for tok in WESTLAW_TOKENS)


__all__ = ["AttachmentScanResult", "scan_removable_attachments", "detect_westlaw_page"]