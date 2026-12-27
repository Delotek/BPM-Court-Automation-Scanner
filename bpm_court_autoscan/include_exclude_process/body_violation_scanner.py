"""Body Violation Scanner — scans substantive pages 1..body_end_page for
exclude-worthy content. Pure module; PyMuPDF imported lazily."""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

STREET_SUFFIXES = ("ST", "ST.", "AVE", "AVENUE", "RD", "ROAD", "BLVD", "BOULEVARD",
                   "LN", "LANE", "DR", "DRIVE", "CT", "COURT", "WAY", "PKWY", "PARKWAY",
                   "APT", "UNIT", "SUITE")
EXEMPT_TERMS = ("LLP", "PLLC", "LLC", "P.C.", "ESQ.", "ATTORNEY", "COUNSEL",
                "LAW OFFICE", "LAW FIRM", "COURTHOUSE", "COURT", "CLERK", "JUSTICE",
                "DEPT.", "DEPARTMENT", "ATTORNEY GENERAL", "PUBLIC DEFENDER",
                "INC.", "CORP.", "PO BOX")
SSN_RE = re.compile(r"\b\d{3}-\d{2}-\d{4}\b")
DOB_RE = re.compile(r"\b(?:DOB|DATE OF BIRTH)\b", re.I)
BANK_RE = re.compile(r"\b(?:ROUTING|ACCOUNT)\s*(?:NO\.?|NUMBER|#)?\s*[:.]?\s*\d{8,17}\b", re.I)
CARD_RE = re.compile(r"\b(?:\d[ -]*?){13,16}\b")
PHONE_RE = re.compile(r"\b\(?\d{3}\)?[-.\s]\d{3}[-.\s]\d{4}\b")
EMAIL_RE = re.compile(r"\b[\w.+-]+@[\w-]+\.[\w.-]+\b")
SEXUAL_TERMS = ("RAPE", "SEXUAL ASSAULT", "SEXUAL ABUSE", "SODOMY", "SEXUAL EXPLOITATION")
GRAPHIC_TERMS = ("GRAPHIC", "DETAILED", "EXPLICIT", "PENETRATION", "FORCIBLE")
FULL_NAME_RE = re.compile(r"\b[A-Z][a-z]+\s+[A-Z][a-z]+\b")
NONQUALIFYING = ("RECEIPT NOTICE", "FILING NOTICE", "COURT ORDER", "JUDGMENT",
                 "COURT OPINION", "CERTIFICATE", "COMPLAINT", "TRANSCRIPT")
RESTRICTED_CASE_TYPES = ("ADOPTION", "TERMINATION OF PARENTAL RIGHTS", "JUVENILE DELINQUENCY")
STATUS_STAMPS = ("STRICKEN", "WITHDRAWN", "REJECTED", "SEALED", "CONFIDENTIAL", "SUPERSEDED")


@dataclass
class BodyViolationResult:
    should_exclude: bool = False
    reasons: list[str] = field(default_factory=list)
    pages_by_reason: dict[str, list[int]] = field(default_factory=dict)
    pages_to_verify: list[int] = field(default_factory=list)


def _is_exempt(line: str) -> bool:
    up = line.upper()
    return any(t in up for t in EXEMPT_TERMS)


def _has_full_address(text: str) -> bool:
    up = text.upper()
    # house number + street suffix
    if re.search(r"\b\d{1,6}\s+[A-Z][A-Z ]{2,40}\s+(STREET|ST\.?|AVE(?:NUE)?|RD|ROAD|BLVD|BOULEVARD|LN|LANE|DR(?:IVE)?|CT|COURT|WAY|PKWY|PARKWAY)\b", up):
        # check exemption
        for line in text.splitlines():
            if re.search(r"\b\d{1,6}\s+[A-Za-z]", line) and any(s in line.upper() for s in STREET_SUFFIXES):
                if _is_exempt(line):
                    return False
        return True
    return False


def _page_text(doc, i):
    try:
        return doc[i].get_text() or ""
    except Exception:
        return ""


def _page_has_images(page) -> bool:
    try:
        return len(page.get_images()) > 0
    except Exception:
        return False


def scan_body_violations(pdf_path, body_end_page=None) -> BodyViolationResult:
    import pymupdf

    res = BodyViolationResult()
    doc = pymupdf.open(str(pdf_path))
    try:
        total = doc.page_count
        if body_end_page is None or body_end_page <= 0:
            body_end_page = total
        body_end_page = min(body_end_page, total)
        # substantive pages 1..body_end_page
        pages = list(range(1, body_end_page + 1))

        # full address
        addr_pages = []
        for p in pages:
            t = _page_text(doc, p - 1)
            if _has_full_address(t):
                # exempt check per page
                exempt = False
                for line in t.splitlines():
                    if re.search(r"\b\d{1,6}\s+[A-Za-z]", line) and any(s in line.upper() for s in STREET_SUFFIXES):
                        if _is_exempt(line):
                            exempt = True
                            break
                if not exempt:
                    addr_pages.append(p)
        if addr_pages:
            res.should_exclude = True
            res.reasons.append(f"Full address in document body (p. {', '.join(map(str, addr_pages))})")
            res.pages_by_reason["full_address"] = addr_pages

        # unredacted PII
        pii_pages = []
        for p in pages:
            t = _page_text(doc, p - 1)
            if SSN_RE.search(t) or DOB_RE.search(t) or BANK_RE.search(t) or CARD_RE.search(t):
                pii_pages.append(p)
            else:
                # phone/email only if not exempt contact info
                if PHONE_RE.search(t) or EMAIL_RE.search(t):
                    if not _is_exempt(t):
                        pii_pages.append(p)
        # dedupe
        pii_pages = sorted(set(pii_pages))
        if pii_pages:
            res.should_exclude = True
            res.reasons.append(f"Unredacted PII (p. {', '.join(map(str, pii_pages))})")
            res.pages_by_reason["pii"] = pii_pages

        # protected victim
        victim_pages = []
        for p in pages:
            t = _page_text(doc, p - 1).upper()
            if any(term in t for term in SEXUAL_TERMS):
                if FULL_NAME_RE.search(t) or any(g in t for g in GRAPHIC_TERMS):
                    victim_pages.append(p)
                else:
                    # ambiguous -> verify
                    if p not in res.pages_to_verify:
                        res.pages_to_verify.append(p)
        victim_pages = sorted(set(victim_pages))
        if victim_pages:
            res.should_exclude = True
            res.reasons.append(f"Protected victim disclosure (p. {', '.join(map(str, victim_pages))})")
            res.pages_by_reason["victim"] = victim_pages

        # illegible / handwritten
        for p in pages:
            t = _page_text(doc, p - 1)
            page = doc[p - 1]
            if len(t.strip()) < 40 and _page_has_images(page):
                if p not in res.pages_to_verify:
                    res.pages_to_verify.append(p)
            # garbled OCR: high non-ascii ratio
            if t:
                nonascii = sum(1 for c in t if ord(c) > 127)
                if len(t) > 20 and nonascii / len(t) > 0.3:
                    if p not in res.pages_to_verify:
                        res.pages_to_verify.append(p)

        # missing substantive pages / incomplete brief
        if total <= 2:
            # only flag if no headings
            all_text = "".join(_page_text(doc, i) for i in range(total)).upper()
            if not any(h in all_text for h in ("ARGUMENT", "CONCLUSION", "POINT")):
                res.should_exclude = True
                res.reasons.append("Incomplete brief (p. 1-{})".format(total))
                res.pages_by_reason["incomplete"] = list(range(1, total + 1))

        # standalone nonqualifying docs (first page)
        first_text = _page_text(doc, 0).upper() if total > 0 else ""
        for term in NONQUALIFYING:
            if term in first_text[:500]:
                # ensure it's a standalone doc (short)
                if len(first_text.strip()) < 1500:
                    res.should_exclude = True
                    res.reasons.append(f"Standalone nonqualifying document: {term} (p. 1)")
                    res.pages_by_reason.setdefault("nonqualifying", []).append(1)
                    break

        # restricted case types in caption/header area
        header_text = first_text[:800]
        for ct in RESTRICTED_CASE_TYPES:
            if ct.upper() in header_text:
                res.should_exclude = True
                res.reasons.append(f"Restricted case type: {ct} (p. 1)")
                res.pages_by_reason.setdefault("restricted_case", []).append(1)

        # filing status stamps in header
        for stamp in STATUS_STAMPS:
            if stamp in header_text:
                res.should_exclude = True
                res.reasons.append(f"Filing status: {stamp} (p. 1)")
                res.pages_by_reason.setdefault("status_stamp", []).append(1)
    finally:
        doc.close()
    # dedupe pages_to_verify
    res.pages_to_verify = sorted(set(res.pages_to_verify))
    return res


__all__ = ["BodyViolationResult", "scan_body_violations"]
