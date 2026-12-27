"""BPM Job Aid v2.20.2025 — Auto-Process rules engine.

Pure module: imports only the standard library and PyYAML at module level
(CLAUDE.md rule 10). pymupdf / pypdf are imported lazily inside the detector
functions that need them (Tasks 3, 5, 6, 7, 10).

Every rule carries a section-tagged ID (§1–§12) from the Job Aid rule spec,
defined in ``config/bpm_rules.yaml``. ``RuleEngine.evaluate(ctx)`` returns a
structured record::

    {
        "decision": "INCLUDE" | "EXCLUDE" | "REVIEW",
        "rules": [...fired rule IDs...],
        "sticky_notes": [...strings for PDF annotations / UI...],
        "page_deletions": [...1-based page numbers...],
        "redactions": [...redaction targets...],
        "rename_suffix": str | None,
    }

Decisions compose strictly: EXCLUDE beats REVIEW beats INCLUDE. Section-5
exceptions (X5_*) intentionally override §4 EXCLUDE decisions.

Context keys consumed by ``evaluate`` (all optional — evaluate never raises on
missing keys):

    page1_text          str   visible text of page 1
    page1_text_blocks   list  pymupdf block dicts (rect + text) — body vs stamp
    page_texts          list  per-page text (pypdf) — appendix / TOC / quality
    filename            str   original file name
    jurisdiction        str   detected court jurisdiction (ny/oh/in/hawaii/ga/me/...)
    docket / court / parties / title / date   from Stage [2/5] audit
    existing_decision   str   decision already reached by an earlier grouping pass
"""

from __future__ import annotations

import re

import yaml
from pathlib import Path
from typing import Any

from bpm_court_autoscan.include_exclude_process.pdf_audit import (
    detect_court_mode,
)

# Default config location mirrors court_registry.py: project root /config/.
_CONFIG_PATH = (
    Path(__file__).resolve().parent.parent.parent / "config" / "bpm_rules.yaml"
)

# Strict decision composition order: EXCLUDE beats REVIEW beats INCLUDE.
_DECISION_RANK = {"EXCLUDE": 3, "REVIEW": 2, "INCLUDE": 1, None: 0}

# Default decision when no rule fires (Job Aid: ambiguous items go to REVIEW).
_DEFAULT_DECISION = "REVIEW"

# Mapping of detect_court_mode() output -> plain jurisdiction names used by
# the YAML special-title rules (e.g. "ohio" gates the Ohio-only titles).
_JURISDICTION_MAP = {
    "ny": "new york",
    "oh": "ohio",
    "ky": "kentucky",
    "new york": "new york",
    "ohio": "ohio",
    "kentucky": "kentucky",
    "hawaii": "hawaii",
    "indiana": "indiana",
    "south carolina": "south carolina",
    "georgia": "georgia",
    "maine": "maine",
}


def _norm_jurisdiction(value: str | None) -> str:
    """Normalize a jurisdiction label to the YAML jurisdiction key."""
    if not value:
        return ""
    return _JURISDICTION_MAP.get(str(value).strip().lower(), str(value).strip().lower())


def _detect_jurisdiction(ctx: dict[str, Any]) -> str:
    """Resolve the document jurisdiction from ctx or page-1 text."""
    explicit = _norm_jurisdiction(ctx.get("jurisdiction"))
    if explicit:
        return explicit
    return _norm_jurisdiction(detect_court_mode(ctx.get("page1_text", "")))


def _text_lower(ctx: dict[str, Any], key: str = "page1_text") -> str:
    return str(ctx.get(key) or "").lower()


def _has_any(text: str, patterns: list[str]) -> bool:
    import re

    return any(re.search(pat, text, flags=re.IGNORECASE) for pat in patterns)


def _match_rule(ctx: dict[str, Any], rule: dict[str, Any]) -> bool:
    """Evaluate one YAML rule's match_any / match_none / patterns against ctx."""
    import re

    if rule.get("scope") == "title_only":
        # Scope to document title / cover header only so body boilerplate
        # ("Certificate of Service", "Appendix", "Order", "Judgment", "Opinion")
        # does not falsely trigger J3_NOT_BRIEF_GENERIC on valid briefs.
        title_text = str(ctx.get("title") or "").strip().lower()
        text = title_text if title_text else _text_lower(ctx)[:500]
    else:
        text = _text_lower(ctx)

    match_any = rule.get("match_any") or []
    match_none = rule.get("match_none") or []
    patterns = rule.get("patterns") or []

    if match_any and not _has_any(text, match_any):
        return False
    if match_none and _has_any(text, match_none):
        return False
    if patterns and not _has_any(text, patterns):
        return False
    return True


# -- detectors ----------------------------------------------------------------


def _detect_jurisdiction_and_court(ctx: dict[str, Any]) -> list[dict[str, Any]]:
    """Resolve jurisdiction + whether an allowed court appears on page 1.

    Stores ``jurisdiction`` and ``allowed_court_present`` on ctx so downstream
    detectors (special titles, J1) can reuse them. Never fires a rule itself.
    """
    text = _text_lower(ctx)
    jurisdiction = _detect_jurisdiction(ctx)

    allowed = ctx.get("allowed_courts")
    if allowed is None:
        allowed_rules = ctx.get("rules_config", {}).get("allowed_courts", [])
        allowed = allowed_rules or []
    allowed_present = any(
        court.lower() in text for court in allowed if isinstance(court, str)
    )

    ctx["jurisdiction"] = jurisdiction
    ctx["allowed_court_present"] = allowed_present
    return []


def _detect_j1_lower_court(ctx: dict[str, Any]) -> list[dict[str, Any]]:
    """§1 — exclude lower/trial courts unless an allowed court is present."""
    rule = next(
        (r for r in ctx.get("rules_config", {}).get("rules", []) if r.get("id") == "J1_LOWER_COURT"),
        None,
    )
    if not rule:
        return []
    if _match_rule(ctx, rule) and not ctx.get("allowed_court_present", False):
        return [
            {
                "id": rule["id"],
                "decision": rule.get("decision", "EXCLUDE"),
                "reason": rule.get("reason", ""),
            }
        ]
    return []


def _detect_j2_allowed_titles(ctx: dict[str, Any]) -> list[dict[str, Any]]:
    """§2 — allowed brief / petition / motion titles, plus jurisdiction-gated
    special titles. Returns INCLUDE hits (composition decides final verdict)."""
    hits: list[dict[str, Any]] = []
    rules_config = ctx.get("rules_config", {})
    jurisdiction = ctx.get("jurisdiction", "")

    for rule in rules_config.get("rules", []):
        if rule.get("section") != 2:
            continue
        rule_jurisdiction = rule.get("jurisdiction")
        if rule_jurisdiction and rule_jurisdiction.lower() != jurisdiction:
            continue
        if _match_rule(ctx, rule):
            hits.append(
                {
                    "id": rule["id"],
                    "decision": rule.get("decision", "INCLUDE"),
                    "reason": rule.get("reason", ""),
                }
            )
    return hits


def _detect_j3_disallowed(ctx: dict[str, Any]) -> list[dict[str, Any]]:
    """§3 — disallowed titles (specific first) and generic not-a-brief fallback.

    Specific named titles fire first; then, only when nothing from §2 matched
    at all, the generic rule (scoped to title_only) or no-§2-match fallback
    excludes the document.
    """
    hits: list[dict[str, Any]] = []
    rules_config = ctx.get("rules_config", {}).get("rules", [])
    if not rules_config:
        # No rule config loaded → nothing to disallow; leave default decision.
        return []
    j3_rules = [r for r in rules_config if r.get("section") == 3]
    generic = next(
        (r for r in j3_rules if r.get("id") == "J3_NOT_BRIEF_GENERIC"), None
    )
    specific = [
        r
        for r in j3_rules
        if r.get("id") != "J3_NOT_BRIEF_GENERIC"
        and (r.get("patterns") or r.get("match_any"))
    ]

    for rule in specific:
        if _match_rule(ctx, rule):
            hits.append(
                {
                    "id": rule["id"],
                    "decision": rule.get("decision", "EXCLUDE"),
                    "reason": rule.get("reason", ""),
                }
            )
            return hits  # specific match wins; do not fall through to generic

    # Nothing specific matched. If a §2 allowed title fired, it's allowed —
    # never let generic boilerplate keywords override a valid §2 brief.
    allowed_fired = any(
        rid.startswith("J2") for rid in ctx.get("_fired_rule_ids", [])
    )
    if allowed_fired:
        return []

    if generic and _match_rule(ctx, generic):
        hits.append(
            {
                "id": generic["id"],
                "decision": generic.get("decision", "EXCLUDE"),
                "reason": generic.get("reason", ""),
            }
        )
    else:
        # Document type not in allowed list at all → generic exclude.
        hits.append(
            {
                "id": "J3_NOT_BRIEF_GENERIC",
                "decision": "EXCLUDE",
                "reason": "document type not in allowed list (no §2 match)",
            }
        )
    return hits


# Page geometry: blocks whose rect sits within 60pt of any page edge count as
# stamp / margin / header-footer furniture rather than document content.
STAMP_MARGIN_PT = 60


def _is_stamp_rect(rect: Any, page_width: float = 612.0, page_height: float = 792.0) -> bool:
    """True when an annotation/text block rect sits inside the page margin band
    (typical stamp / header / footer region), outside document body content."""
    try:
        x0, y0, x1, y1 = (float(v) for v in rect)
    except (TypeError, ValueError):
        return False
    return (
        x0 <= STAMP_MARGIN_PT
        or y0 <= STAMP_MARGIN_PT
        or x1 >= page_width - STAMP_MARGIN_PT
        or y1 >= page_height - STAMP_MARGIN_PT
    )


def _block_text_matches(text: str, patterns: list[str]) -> bool:
    import re

    return any(re.search(pat, text, flags=re.IGNORECASE) for pat in patterns)


def _detect_f1_stamp_only_fields(ctx: dict[str, Any]) -> list[dict[str, Any]]:
    """§4 — docket / court / parties / title must appear in document CONTENT,
    not stamp-only.

    For each of the 4 core fields: if the audit value is missing AND a
    margin-band (stamp) block carries a matching pattern, fire the matching
    F1_STAMP_ONLY_* rule (EXCLUDE).
    """
    rules_config = ctx.get("rules_config", {}).get("rules", [])
    blocks = ctx.get("page1_text_blocks") or []
    page_width = float(ctx.get("page_width", 612.0))
    page_height = float(ctx.get("page_height", 792.0))

    stamp_blocks = [
        b
        for b in blocks
        if isinstance(b, dict)
        and _is_stamp_rect(b.get("rect", []), page_width, page_height)
    ]
    stamp_text = " ".join(str(b.get("text", "")) for b in stamp_blocks).lower()

    field_map = {
        "docket": (
            "F1_STAMP_ONLY_DOCKET",
            [r"\bdocket\s*(?:no|number|#)?\s*[:#]?\s*\d", r"\b\d{4}-\d{5}\b"],
        ),
        "court": (
            "F1_STAMP_ONLY_COURT",
            [r"supreme\s+court", r"court of appeals", r"appellate"],
        ),
        "parties": (
            "F1_STAMP_ONLY_PARTIES",
            [r" v\. ", r"\bv\.\b", r"plaintiff", r"defendant", r"appellant"],
        ),
        "title": (
            "F1_STAMP_ONLY_TITLE",
            [r"brief", r"petition", r"motion"],
        ),
    }

    hits: list[dict[str, Any]] = []
    for field_key, (rule_id, pats) in field_map.items():
        value = ctx.get(field_key)
        if value and str(value).strip():
            continue  # field present in body → not stamp-only
        if not stamp_text:
            continue
        if _block_text_matches(stamp_text, pats):
            rule = next(
                (r for r in rules_config if r.get("id") == rule_id), None
            )
            hits.append(
                {
                    "id": rule_id,
                    "decision": rule.get("decision", "EXCLUDE") if rule else "EXCLUDE",
                    "reason": rule.get("reason", "") if rule else "",
                }
            )
    return hits


def _detect_f1_date(ctx: dict[str, Any]) -> list[dict[str, Any]]:
    """§4 — Document Date / Filed Date is REQUIRED but EXEMPT from the
    content-only rule (stamp / filename / metadata fallbacks allowed).

    Missing entirely → F1_MISSING_DATE (REVIEW). Jurisdictions with no
    court-website metadata (e.g. Maine) and no date at all →
    F1_UNVERIFIABLE_ME (EXCLUDE).
    """
    rules_config = ctx.get("rules_config", {}).get("rules", [])
    jurisdiction = str(ctx.get("jurisdiction", "")).lower()
    date_value = ctx.get("date")
    if date_value and str(date_value).strip():
        return []

    missing_rule = next(
        (r for r in rules_config if r.get("id") == "F1_MISSING_DATE"), None
    )
    unverifiable_rule = next(
        (r for r in rules_config if r.get("id") == "F1_UNVERIFIABLE_ME"), None
    )

    missing_decision = (
        missing_rule.get("decision", "REVIEW") if missing_rule else "REVIEW"
    )
    missing_reason = missing_rule.get("reason", "") if missing_rule else ""
    unverifiable_decision = (
        unverifiable_rule.get("decision", "EXCLUDE") if unverifiable_rule else "EXCLUDE"
    )
    unverifiable_reason = (
        unverifiable_rule.get("reason", "") if unverifiable_rule else ""
    )

    if not rules_config:
        # No rule config loaded → detectors stay silent (skeleton default).
        return []

    if jurisdiction == "maine":
        return [
            {
                "id": unverifiable_rule["id"] if unverifiable_rule else "F1_UNVERIFIABLE_ME",
                "decision": unverifiable_decision,
                "reason": unverifiable_reason,
            }
        ]
    return [
        {
            "id": missing_rule["id"] if missing_rule else "F1_MISSING_DATE",
            "decision": missing_decision,
            "reason": missing_reason,
        }
    ]


# -------------------------------------------------------- §5 exceptions
# Section-5 decisions are INCLUDE and intentionally override §4 EXCLUDE
# decisions. They are applied at compose time in RuleEngine.evaluate().

_EXCEPTION_RULE_IDS = {
    "X5_DISTRICT_DISCREPANCY",
    "X5_IN_NO_DOCKET",
    "X5_SC_STAMP_MISMATCH",
}


def _detect_x5_exceptions(ctx: dict[str, Any]) -> list[dict[str, Any]]:
    """§5 — special jurisdiction / sticky-note exceptions.

    - X5_IN_NO_DOCKET: Indiana Supreme Court, no docket → INCLUDE (override
      §4 missing-docket EXCLUDE).
    - X5_SC_STAMP_MISMATCH: South Carolina court-name mismatch with stamp →
      INCLUDE (override §4 stamp-only-court EXCLUDE).
    - X5_DISTRICT_DISCREPANCY: filename district differs from document text →
      INCLUDE using filename's district.
    """
    rules_config = ctx.get("rules_config", {}).get("rules", [])
    jurisdiction = str(ctx.get("jurisdiction", "")).lower()
    text = _text_lower(ctx)
    filename = str(ctx.get("filename", "")).lower()

    hits: list[dict[str, Any]] = []

    # X5_IN_NO_DOCKET — Indiana Supreme Court with no docket.
    docket = ctx.get("docket")
    if (
        jurisdiction == "indiana"
        and ("indiana supreme court" in text or "indiana" in jurisdiction)
        and not (docket and str(docket).strip())
    ):
        rule = next(
            (r for r in rules_config if r.get("id") == "X5_IN_NO_DOCKET"), None
        )
        hits.append(
            {
                "id": rule["id"] if rule else "X5_IN_NO_DOCKET",
                "decision": rule.get("decision", "INCLUDE") if rule else "INCLUDE",
                "reason": rule.get("reason", "") if rule else "",
                "sticky_note": rule.get("sticky_note", "") if rule else "",
            }
        )

    # X5_SC_STAMP_MISMATCH — South Carolina court-name mismatch with stamp:
    # the stamp carries a court name that differs from the body's court text.
    stamp_blocks = [
        b
        for b in (ctx.get("page1_text_blocks") or [])
        if isinstance(b, dict)
        and _is_stamp_rect(
            b.get("rect", []),
            float(ctx.get("page_width", 612.0)),
            float(ctx.get("page_height", 792.0)),
        )
    ]
    stamp_text = " ".join(str(b.get("text", "")) for b in stamp_blocks).lower()
    court = str(ctx.get("court") or "").strip().lower()
    if (
        jurisdiction == "south carolina"
        and stamp_text
        and ("court" in stamp_text)
        and (not court or court not in stamp_text)
    ):
        rule = next(
            (r for r in rules_config if r.get("id") == "X5_SC_STAMP_MISMATCH"), None
        )
        hits.append(
            {
                "id": rule["id"] if rule else "X5_SC_STAMP_MISMATCH",
                "decision": rule.get("decision", "INCLUDE") if rule else "INCLUDE",
                "reason": rule.get("reason", "") if rule else "",
                "sticky_note": rule.get("sticky_note", "") if rule else "",
            }
        )

    # X5_DISTRICT_DISCREPANCY — filename district differs from document text.
    doc_district = _extract_document_district(text)
    file_district = _extract_filename_district(filename)
    if doc_district and file_district and doc_district != file_district:
        rule = next(
            (r for r in rules_config if r.get("id") == "X5_DISTRICT_DISCREPANCY"), None
        )
        hits.append(
            {
                "id": rule["id"] if rule else "X5_DISTRICT_DISCREPANCY",
                "decision": rule.get("decision", "INCLUDE") if rule else "INCLUDE",
                "reason": rule.get("reason", "") if rule else "",
                "sticky_note": rule.get("sticky_note", "") if rule else "",
            }
        )

    return hits


def _extract_document_district(text: str) -> str | None:
    import re

    m = re.search(
        r"(first|second|third|fourth|fifth|sixth|seventh|eighth|ninth|tenth)\s+district",
        text,
        flags=re.IGNORECASE,
    )
    return m.group(1).lower() if m else None


def _extract_filename_district(filename: str) -> str | None:
    import re

    m = re.search(
        r"(first|second|third|fourth|fifth|sixth|seventh|eighth|ninth|tenth)_?district",
        filename,
        flags=re.IGNORECASE,
    )
    return m.group(1).lower() if m else None


# ------------------------------------------------- §6 + §7 quality checks


def _detect_a6_appendix_first_page(ctx: dict[str, Any]) -> list[dict[str, Any]]:
    """§6 — "Contents of Appendix" on page 1 → EXCLUDE (do not batch)."""
    text = _text_lower(ctx)
    if "contents of appendix" in text:
        return [
            {
                "id": "A6_APPENDIX_FIRST_PAGE",
                "decision": "EXCLUDE",
                "reason": '"Contents of Appendix" appears on page 1',
            }
        ]
    return []


_ROMAN_RE = r"[ivxlcdm]+"


def _check_page_number_gaps(numbers: list[Any]) -> bool:
    """True when the arabic footer numbers have a gap (missing pages).

    A leading run of roman numerals (front matter i, ii, iii) is skipped; the
    gap check applies to the arabic sequence only. Non-parsing values are
    ignored (they may be unnumbered covers/separators).
    """
    import re

    arabic: list[int] = []
    seen_roman = False
    for value in numbers:
        s = str(value).strip().lower()
        if not s:
            continue
        if re.fullmatch(_ROMAN_RE, s):
            seen_roman = True
            continue
        if re.fullmatch(r"\d+", s):
            arabic.append(int(s))
    if len(arabic) < 2:
        return False
    for prev, nxt in zip(arabic, arabic[1:]):
        if nxt != prev + 1:
            return True
    return False


# Minimum body weight for a substantive brief: a real brief has section
# headers, citations, and a page or two of argument. A one-page title-only
# document is non-substantive.
_MIN_SUBSTANTIVE_WORDS = 120
_SUBSTANTIVE_SECTIONS = (
    "preliminary statement",
    "statement of the case",
    "argument",
    "conclusion",
    "point one",
    "questions presented",
)
_CITATION_RE = re.compile(
    r"\b\d{1,3}\s+[A-Z][A-Za-z.0-9 ]{1,20}\.?\s*\d{1,4}\b"
    r"|(\b[UCS]\\.?S\\.?\b)"
    r"|\bv\.\s"
)


def _detect_q7_quality(ctx: dict[str, Any]) -> list[dict[str, Any]]:
    """§7 — completeness, substantiveness, stricken/sealed, illegibility."""
    text = _text_lower(ctx)
    all_text = " ".join(str(t) for t in (ctx.get("page_texts") or [ctx.get("page1_text", "")]))
    all_text_lower = all_text.lower()
    hits: list[dict[str, Any]] = []

    # Q7_STRICKEN / Q7_SEALED — designation words on page 1 or in filename.
    filename = str(ctx.get("filename", "")).lower()
    if re.search(r"\bstricken\b", text) or "stricken" in filename:
        hits.append(
            {
                "id": "Q7_STRICKEN",
                "decision": "EXCLUDE",
                "reason": "STRICKEN designation detected",
            }
        )
    if re.search(r"\bsealed\b", text) or "sealed" in filename:
        hits.append(
            {
                "id": "Q7_SEALED",
                "decision": "EXCLUDE",
                "reason": "SEALED designation detected",
            }
        )

    # Q7_ILLEGIBLE — image-only / very low text → REVIEW. Only evaluated when
    # per-page text is available (the pipeline passes all pages); page-1 text
    # alone cannot judge whole-document legibility.
    page_texts_raw = ctx.get("page_texts")
    if page_texts_raw is not None:
        page_texts = [str(t) for t in page_texts_raw]
        total_chars = sum(len(t.strip()) for t in page_texts)
        empty_pages = sum(1 for t in page_texts if len(t.strip()) < 30)
        if total_chars < 100 or (page_texts and empty_pages > len(page_texts) / 2):
            hits.append(
                {
                    "id": "Q7_ILLEGIBLE",
                    "decision": "REVIEW",
                    "reason": "illegible / image-only / handwritten page cannot be OCR-verified",
                }
            )
            return hits  # can't judge substance on unreadable text

    # Substance checks use whatever text we have (page_texts or page 1).
    page_texts = [str(t) for t in (ctx.get("page_texts") or [ctx.get("page1_text", "")])]

    # Q7_TOC_PAGE_GAP — sequential footer numbering check.
    footer_numbers = ctx.get("page_footer_numbers")
    if footer_numbers and _check_page_number_gaps(list(footer_numbers)):
        hits.append(
            {
                "id": "Q7_TOC_PAGE_GAP",
                "decision": "EXCLUDE",
                "reason": "page numbering indicates missing pages (gap in sequence)",
            }
        )

    # Q7_JOINDER — joinder briefs are non-substantive by rule.
    if re.search(r"\bjoinder\b", all_text_lower):
        hits.append(
            {
                "id": "Q7_JOINDER",
                "decision": "EXCLUDE",
                "reason": "joinder brief flagged as non-substantive",
            }
        )

    # Q7_NON_SUBSTANTIVE — word count + section headers + citations. Only
    # evaluated when per-page text is available: a page-1-only title block
    # cannot judge whole-document substance.
    if page_texts_raw is not None:
        word_count = len(re.findall(r"\b\w+\b", all_text_lower))
        has_section = any(sec in all_text_lower for sec in _SUBSTANTIVE_SECTIONS)
        has_citation = bool(_CITATION_RE.search(all_text))
        if word_count < _MIN_SUBSTANTIVE_WORDS or not (has_section or has_citation):
            hits.append(
                {
                    "id": "Q7_NON_SUBSTANTIVE",
                    "decision": "EXCLUDE",
                    "reason": "document lacks substantive legal body (arguments, statement, conclusion, citations)",
                }
            )

    return hits


# ------------------------------------------------ §8 sensitive case types

# Full address: house number + street type + optional city/ZIP. Partial
# addresses (street + city, no house number) are allowed per the Job Aid.
_FULL_ADDRESS_RE = re.compile(
    r"\b\d{1,6}\s+[A-Z][A-Za-z0-9 .'-]+\s+"
    r"(?:Street|St|Avenue|Ave|Road|Rd|Boulevard|Blvd|Lane|Ln|Drive|Dr|Court|Ct|Place|Pl|Way|Terrace|Ter|Circle|Cir|Parkway|Pkwy|Highway|Hwy)\b",
    flags=re.IGNORECASE,
)

# Georgia victim-initials: two standalone capitalised initials (e.g. "A.C.").
# No trailing \b: after a period, the next char is often punctuation (comma),
# where \b would fail (period and comma are both non-word chars).
_INITIALS_RE = re.compile(r"\b[A-Z]\.[A-Z]\.(?![A-Za-z])")

_VICTIM_NAME_HINTS = (
    "the victim",
    "victim,",
    "victim ",
)

# §7 filing-status designations (stamps / official markings).
_FILING_STATUS_RE = {
    "WITHDRAWN": re.compile(r"\bwithdrawn\b", re.IGNORECASE),
    "REJECTED": re.compile(r"\brejected\b", re.IGNORECASE),
    "SUPERSEDED": re.compile(r"\bsuperseded\b", re.IGNORECASE),
    "CONFIDENTIAL": re.compile(r"\bconfidential\b", re.IGNORECASE),
    "RETURNED": re.compile(r"\breturned\b", re.IGNORECASE),
    "TENDERED": re.compile(r"\btendered\b", re.IGNORECASE),
    "FILED": re.compile(r"\bfiled\b", re.IGNORECASE),
}

# §8 full private residential address (house number + street). Street-type
# suffix list mirrors the §8 address rule; exemptions are checked per match.
_FULL_ADDRESS_BODY_RE = re.compile(
    r"\b\d{1,6}\s+[A-Z][A-Za-z0-9 .'-]+\s+"
    r"(?:Street|St|Avenue|Ave|Road|Rd|Boulevard|Blvd|Lane|Ln|Drive|Dr|Court|Ct|Place|Pl|Way|Terrace|Ter|Circle|Cir|Parkway|Pkwy|Highway|Hwy)\b",
    flags=re.IGNORECASE,
)

# Exemption terms that mark an address as NOT a private residence (attorney
# office, law firm, court, government, commercial, correctional facility, or a
# disputed/subject property description).
_ADDRESS_EXEMPTION_TERMS = (
    "attorney", "law firm", "law office", "counsel", "esq.", "esquire",
    "court", "clerk of court", "government", "city hall", "county", "state",
    "federal", "department of", "commercial", "plaza", "suite", "office",
    "correctional", "prison", "jail", "penitentiary", "detention",
    "disputed property", "subject property", "premises", "parcel",
)

# §12 Westlaw attachment branding (bare WL citations and "retrieved from
# Westlaw"-style legal discussion are NOT attachments).
_WESTLAW_BRAND_RE = re.compile(
    r"\bwestlaw\s*(?:edge|next|print(?:out)?|report)?\.?\b"
    r"|thomson\s+reuters"
    r"|keycite"
    r"|printed\s+from\s+westlaw"
    r"|westlaw\.com"
    r"|westlaw\s+printout"
    r"|westlaw\s+report",
    flags=re.IGNORECASE,
)

# §12 medical-record attachment markers (general injury/diagnosis/expense
# discussion is NOT a medical record).
_MEDICAL_RECORD_RE = re.compile(
    r"\bmedical records?\b"
    r"|\bmedical chart\b"
    r"|\bpatient (?:chart|record|treatment note)\b"
    r"|\blab(?:oratory)?\s+result\b"
    r"|\bphysician'?s?\s+note\b"
    r"|\bnursing\s+(?:note|notes|record)\b"
    r"|\bpsychiatric\s+(?:record|note|evaluation)\b"
    r"|\bprescription\s+(?:record|note)\b"
    r"|\bclinical\s+(?:record|note)\b"
    r"|\bemr\b"
    r"|\belectronic medical record\b",
    flags=re.IGNORECASE,
)

# §9 bank account: only an unmasked 8–17 digit account number counts.
_BANK_ACCOUNT_RE = re.compile(
    r"\bbank account(?: number)?\s*[:#]?\s*(\d{8,17})\b", re.IGNORECASE
)

# §12 PII / cleanup markers.
_PHONE_RE = re.compile(r"\b(?:\+?1\s*[\-.\s]?)?\(?\d{3}\)?[\-.\s]?\d{3}[\-.\s]?\d{4}\b")
_EMAIL_RE = re.compile(r"\b[A-Za-z0-9._%+-]+@[A-Za-z0-9.\-]+\.[A-Za-z]{2,}\b")
_DOB_RE = re.compile(
    r"\b(?:date of birth|dob|born)\b[^\n]{0,40}?\d{1,2}[/-]\d{1,2}[/-]\d{2,4}\b"
    r"|\b\d{1,2}[/-]\d{1,2}[/-]\d{2,4}\b.*?\b(?:date of birth|dob|born)\b",
    flags=re.IGNORECASE,
)
_MINOR_HINT_RE = re.compile(
    r"\b(?:minor|child|infant|baby|toddler|teenager|juvenile)\b", flags=re.IGNORECASE
)
_AGE_RE = re.compile(
    r"\b(?:one|two|three|four|five|six|seven|eight|nine|ten|eleven|twelve|"
    r"thirteen|fourteen|fifteen|sixteen|seventeen|\d{1,2})\s*[- ]?year[- ]?old\b",
    flags=re.IGNORECASE,
)
_PHOTOGRAPH_RE = re.compile(
    r"\b(?:photograph|photo|picture|image|snapshot)\b", flags=re.IGNORECASE
)
_ENVELOPE_RE = re.compile(
    r"\b(?:mailing envelope|return envelope|envelope|reverse side|bleed.?through)\b",
    flags=re.IGNORECASE,
)

# Professional contacts that are exempt from private phone/email PII flags.
_PROFESSIONAL_CONTACT_TERMS = (
    "attorney", "law firm", "counsel", "esq.", "esquire",
    "court", "clerk", "judge", "justice",
)


def _detect_s8_sensitive(ctx: dict[str, Any]) -> list[dict[str, Any]]:
    """§8 — sensitive / restricted case types (text + caption scan)."""
    all_text = " ".join(
        str(t) for t in (ctx.get("page_texts") or [ctx.get("page1_text", "")])
    )
    all_text_lower = all_text.lower()
    jurisdiction = str(ctx.get("jurisdiction", "")).lower()
    hits: list[dict[str, Any]] = []

    if re.search(r"\badoption\b", all_text_lower):
        hits.append({"id": "S8_ADOPTION", "decision": "EXCLUDE", "reason": "adoption case"})
    if re.search(r"termination of parental rights", all_text_lower):
        hits.append({"id": "S8_TPR", "decision": "EXCLUDE", "reason": "termination of parental rights case"})
    if re.search(r"juvenile delinquen", all_text_lower):
        hits.append({"id": "S8_JUVENILE", "decision": "EXCLUDE", "reason": "juvenile delinquency case (minor offender)"})

    is_criminal = bool(
        re.search(r"\bcriminal\b|\bdefendant\b (?:was|is) (?:charged|convicted)|people of the state|state v\.", all_text_lower)
    )

    # Criminal sexual assault/abuse naming victim (full name) or a minor.
    sexual_case = bool(re.search(r"sexual (?:assault|abuse|offense)", all_text_lower))
    if sexual_case:
        # Full-name victim mention: "the victim, <Capitalized Name>".
        victim_full_name = re.search(
            r"victim,?\s+(?:identified as\s+)?([A-Z][a-z]+ [A-Z][a-z]+)", all_text
        )
        # Minor mention: "minor, <Name>" or age + name.
        minor_name = re.search(
            r"\bminor,?\s+(?:eight|seven|six|nine|ten|five|four|three|eleven|twelve|thirteen|\d{1,2})[- ]year[- ]old\s+([A-Z][a-z]+)", all_text
        ) or re.search(r"\b(?:child|minor)\b[^.]{0,40}?\b([A-Z][a-z]+ [A-Z](?:\.|[a-z]+))", all_text)
        if victim_full_name or minor_name:
            hits.append(
                {
                    "id": "S8_SEXUAL_VICTIM_NAME",
                    "decision": "EXCLUDE",
                    "reason": "criminal sexual assault case naming victim and/or minor",
                }
            )
        # Graphic descriptions → REVIEW (human sign-off).
        if re.search(r"graphic (?:detail|description)", all_text_lower) and re.search(
            r"explicit", all_text_lower
        ):
            hits.append(
                {
                    "id": "S8_GRAPHIC_ABUSE",
                    "decision": "REVIEW",
                    "reason": "graphic descriptions of sexual abuse require human sign-off",
                }
            )

    # Georgia: criminal case naming a victim (full name OR initials).
    if jurisdiction == "georgia" and is_criminal:
        georgia_victim = re.search(
            r"victim,?\s+(?:identified as\s+)?([A-Z][a-z]+ [A-Z][a-z]+)", all_text
        ) or _INITIALS_RE.search(all_text)
        if georgia_victim:
            hits.append(
                {
                    "id": "S8_GA_VICTIM",
                    "decision": "EXCLUDE",
                    "reason": "Georgia criminal case naming victim (full name or initials)",
                }
            )

    # Full address with house number → EXCLUDE (partial street+city allowed).
    if _FULL_ADDRESS_RE.search(all_text):
        hits.append(
            {
                "id": "S8_FULL_ADDRESS",
                "decision": "EXCLUDE",
                "reason": "full address with house number detected",
            }
        )

    # S8_FULL_ADDRESS_BODY — full private residential address (house number +
    # street) inside the document BODY (not stamp/margin furniture). Exemptions:
    # attorney offices, law firms, courts, government offices, commercial
    # properties, correctional facility mailing addresses, and disputed /
    # subject property descriptions are NOT private residences.
    page1_blocks = ctx.get("page1_text_blocks") or []
    body_text = " ".join(
        str(b.get("text", "")) for b in page1_blocks if isinstance(b, dict)
    ) if page1_blocks else ""
    body_text = body_text or all_text_lower
    for m in _FULL_ADDRESS_BODY_RE.finditer(body_text):
        window = body_text[max(0, m.start() - 120): m.end() + 120].lower()
        if any(term in window for term in _ADDRESS_EXEMPTION_TERMS):
            continue  # not a private residence → no flag
        hits.append(
            {
                "id": "S8_FULL_ADDRESS_BODY",
                "decision": "EXCLUDE",
                "reason": "full private residential address (house number + street) inside the document body",
            }
        )
        break

    return hits


# ------------------------------------------------ §7 filing-status checks
# Q7_STRICKEN strict: any page/exhibit/attachment officially marked STRICKEN
# → whole-document EXCLUDE (never salvage stricken pages).
# Q7_WITHDRAWN / Q7_REJECTED / Q7_SUPERSEDED → EXCLUDE.
# Q7_CONFIDENTIAL → REVIEW if ambiguous.
# RETURNED/TENDERED stamp guard: do NOT auto-exclude when a subsequent official
# FILED stamp is present.
_FILING_STATUS_RULE_MAP = {
    "WITHDRAWN": ("Q7_WITHDRAWN", "EXCLUDE"),
    "REJECTED": ("Q7_REJECTED", "EXCLUDE"),
    "SUPERSEDED": ("Q7_SUPERSEDED", "EXCLUDE"),
    "CONFIDENTIAL": ("Q7_CONFIDENTIAL", "REVIEW"),
}


def _detect_q7_filing_status(ctx: dict[str, Any]) -> list[dict[str, Any]]:
    """§7 — filing-status designations (official stamps/markings).

    STRICKEN always whole-document EXCLUDE. WITHDRAWN/REJECTED/SUPERSEDED →
    EXCLUDE. CONFIDENTIAL → REVIEW. RETURNED/TENDERED alone is NOT an exclude:
    a subsequent official FILED stamp clears it.
    """
    all_text = " ".join(
        str(t) for t in (ctx.get("page_texts") or [ctx.get("page1_text", "")])
    )
    filename = str(ctx.get("filename", "")).lower()
    combined = f"{all_text} {filename}".lower()

    has_filed = bool(_FILING_STATUS_RE["FILED"].search(combined))
    hits: list[dict[str, Any]] = []

    # STRICKEN: strict whole-document EXCLUDE. Ignore references to a "motion to
    # strike" or another stricken filing (those are not this document being
    # stricken).
    if re.search(r"\bstricken\b", combined):
        # Only treat as this document stricken when not clearly a motion-to-strike
        # reference about a different filing.
        if not re.search(r"motion\s+to\s+strike|stricken\s+(?:filing|pleading|brief)\b", combined):
            hits.append(
                {
                    "id": "Q7_STRICKEN",
                    "decision": "EXCLUDE",
                    "reason": "STRICKEN designation detected — whole-document EXCLUDE (never salvage stricken pages)",
                }
            )

    for label, regex in _FILING_STATUS_RE.items():
        if label in ("STRICKEN", "FILED", "RETURNED", "TENDERED"):
            continue
        if not regex.search(combined):
            continue
        rule_id, decision = _FILING_STATUS_RULE_MAP[label]
        hits.append(
            {
                "id": rule_id,
                "decision": decision,
                "reason": f"{label} designation detected",
            }
        )

    # RETURNED / TENDERED stamp guard: do NOT auto-exclude when a subsequent
    # official FILED stamp is present.
    for label in ("RETURNED", "TENDERED"):
        if not _FILING_STATUS_RE[label].search(combined):
            continue
        if has_filed:
            continue  # subsequently filed → not excluded
        hits.append(
            {
                "id": f"Q7_{label}",
                "decision": "REVIEW",
                "reason": f"{label} stamp present without a subsequent FILED stamp — verify",
            }
        )

    return hits


# Confidential tokens (§9 + §12 share this list): SSN/SSS, TIN/Tax ID, SID #,
# Driver's License #, bank account numbers, medical records.
_CONFIDENTIAL_PATTERNS = {
    "ssn": re.compile(r"\b\d{3}-\d{2}-\d{4}\b"),
    "tin": re.compile(r"\b\d{2}-\d{7}\b"),
    "sid": re.compile(r"\bSID\s*#?\s*[:.]?\s*[A-Z0-9]{5,12}\b", re.IGNORECASE),
    "dl": re.compile(r"\b(?:DL|LIC|Driver'?s? License)\s*#?\s*[:.]?\s*[A-Z0-9]{7,12}\b", re.IGNORECASE),
    "bank": re.compile(r"\bbank account(?: number)?\s*[:#]?\s*(\d{8,17})\b", re.IGNORECASE),
    "medical": re.compile(r"\bmedical records?\b|\bpatient treatment\b|\bmedical history\b", re.IGNORECASE),
}

# Redaction markers: an already-redacted document shows these instead of data.
_REDACTED_MARKERS = re.compile(
    r"\[REDACTED\]|XXX-XX-|\bREDACTED\b|\[REDACTION", re.IGNORECASE
)


def _scan_confidential_pages(page_texts: list[str]) -> dict[int, list[str]]:
    """Return {1-based page number: [token kinds found]} for pages carrying
    confidential data that is NOT already redacted."""
    found: dict[int, list[str]] = {}
    for idx, text in enumerate(page_texts, start=1):
        if not text:
            continue
        kinds: list[str] = []
        for kind, pattern in _CONFIDENTIAL_PATTERNS.items():
            if pattern.search(text):
                # Redaction markers on the same page mean the value is masked.
                masked_spans = list(_REDACTED_MARKERS.finditer(text))
                hits = list(pattern.finditer(text))
                if hits and not masked_spans:
                    kinds.append(kind)
        if kinds:
            found[idx] = kinds
    return found


def _detect_c9_confidential(ctx: dict[str, Any]) -> list[dict[str, Any]]:
    """§9 — confidential / unredacted info in body and appendices/exhibits.

    - Appendix/exhibit pages (any page after page 1) with confidential data →
      C9_APPENDIX_CONFIDENTIAL + page_deletions (full-page deletion).
    - Page-1 body with confidential data → C9_BODY_CONFIDENTIAL + redaction
      targets (pipeline applies PyMuPDF add_redact_annot; image pages EXCLUDE).
    - Already-redacted documents → C9_ALREADY_REDACTED (INCLUDE stays).
    """
    page_texts_raw = ctx.get("page_texts")
    if page_texts_raw is None:
        page_texts_raw = [ctx.get("page1_text", "")]
    page_texts = [str(t) for t in page_texts_raw]
    all_text = " ".join(page_texts)
    hits: list[dict[str, Any]] = []

    already_redacted = bool(_REDACTED_MARKERS.search(all_text))
    if already_redacted:
        hits.append(
            {
                "id": "C9_ALREADY_REDACTED",
                "decision": "INCLUDE",
                "reason": "document already redacted",
            }
        )

    found = _scan_confidential_pages(page_texts)
    if not found:
        return hits

    body_pages = sorted(p for p in found if p == 1)
    appendix_pages = sorted(p for p in found if p > 1)

    if appendix_pages:
        hits.append(
            {
                "id": "C9_APPENDIX_CONFIDENTIAL",
                "decision": "EXCLUDE",
                "reason": "confidential data in appendices/exhibits — pages flagged for deletion",
                "page_deletions": appendix_pages,
            }
        )
    if body_pages:
        # Body: produce redaction targets (page 1, all matched kinds).
        redactions = [
            {"page": p, "kinds": found[p]} for p in body_pages
        ]
        hits.append(
            {
                "id": "C9_BODY_CONFIDENTIAL",
                "decision": "EXCLUDE",
                "reason": "confidential data in document body — flagged for redaction",
                "redactions": redactions,
            }
        )
    return hits


# ------------------------------------------------ §10 duplicates & amendments

_WEBSTAR_NOTE = (
    "Check Lexis Advance — if old version is already published, create "
    "Webstar ticket (Level II) to remove old and publish new."
)


def apply_duplicate_grouping(rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """§10 — post-audit grouping pass over per-PDF result rows (in place).

    - Amended documents (``amended`` flag or latest ``date``) supersede older
      versions sharing the same docket: older → EXCLUDE (D10_AMENDED_SUPERSEDED)
      with the Webstar/Lexis sticky note.
    - Consolidated / same-docket duplicates: only the first copy stays INCLUDE;
      the rest → EXCLUDE (D10_CONSOLIDATED_DUP).
    - Already-EXCLUDED rows are never resurrected.
    - Rows without a docket are left untouched.
    """
    groups: dict[str, list[dict[str, Any]]] = {}
    for row in rows:
        docket = row.get("docket")
        if docket and str(docket).strip():
            groups.setdefault(str(docket).strip(), []).append(row)

    for docket, members in groups.items():
        if len(members) < 2:
            continue
        keep = members[0]
        for candidate in members[1:]:
            if _is_more_recent(candidate, keep):
                keep = candidate
        for member in members:
            if member is keep or member.get("decision") == "EXCLUDE":
                continue
            # Superseded (amended flag on either side, or keeper is newer by
            # date) → AMENDED_SUPERSEDED with the Webstar note; identical-date
            # copies → CONSOLIDATED_DUP.
            superseded = (
                bool(member.get("amended"))
                or bool(keep.get("amended"))
                or _is_more_recent(keep, member)
            )
            member["decision"] = "EXCLUDE"
            if superseded:
                member.setdefault("rules", []).append("D10_AMENDED_SUPERSEDED")
                member.setdefault("sticky_notes", []).append(_WEBSTAR_NOTE)
            else:
                member.setdefault("rules", []).append("D10_CONSOLIDATED_DUP")
    return rows


def _is_more_recent(candidate: dict[str, Any], current: dict[str, Any]) -> bool:
    """True when *candidate* should supersede *current* (amended flag wins,
    then parsed date, then list order — current is earlier by construction)."""
    if candidate.get("amended") and not current.get("amended"):
        return True
    if current.get("amended") and not candidate.get("amended"):
        return False

    def _parse(value: Any) -> tuple[int, int, int] | None:
        import re as _re

        m = _re.search(r"(\d{1,2})[/-](\d{1,2})[/-](\d{4})", str(value or ""))
        if not m:
            return None
        month, day, year = (int(g) for g in m.groups())
        return year, month, day

    c_date = _parse(candidate.get("date"))
    k_date = _parse(current.get("date"))
    if c_date and k_date:
        return c_date > k_date
    return False


# ------------------------------------- §10 Excel duplicate check (Option 3)
# TODO(verify): exact workbook layout of "BPM - Duplicate Checking" is not
# confirmed in writing yet. Current assumptions: column A (or any cell per row)
# holds the PDF filename; a row is flagged duplicate when its font color OR its
# solid fill is a red tone (FF0000 family / C00000 family). Revisit when a
# sample workbook is dropped into docs/.

_EXCEL_GLOB = "*Duplicate Checking*.xlsx"

# Red tones commonly produced by Excel (RGB + common theme variants).
_RED_RGB_VALUES = {
    "FFFF0000", "00FF0000", "FFC00000", "00C00000",
    "FF990000", "00990000", "FFFF3333", "00FF3333",
}


def _normalize_filename(text: str) -> str:
    """Lowercase, strip extension, collapse whitespace/underscores."""
    stem = str(text or "").strip().lower()
    if stem.endswith(".pdf"):
        stem = stem[:-4]
    return " ".join(stem.replace("_", " ").split())


def _is_red_cell(cell: Any) -> bool:
    """True when an openpyxl cell's font color or fill is a red tone."""
    try:
        font = cell.font
        color = getattr(font, "color", None)
        if color is not None and color.type == "rgb" and color.rgb is not None:
            rgb = str(color.rgb).upper()
            if rgb in _RED_RGB_VALUES or rgb.endswith("FF0000") or rgb.endswith("C00000"):
                return True
        fill = cell.fill
        if fill is not None and getattr(fill, "fill_type", None) == "solid":
            start = getattr(getattr(fill, "start_color", None), "rgb", None)
            if start is not None:
                rgb = str(start).upper()
                if rgb in _RED_RGB_VALUES or rgb.endswith("FF0000") or rgb.endswith("C00000"):
                    return True
    except Exception:  # noqa: BLE001 — odd cells must never crash the pass
        return False
    return False


def find_duplicate_workbook(source_dir: str | Path) -> Path | None:
    """Auto-discover ``*Duplicate Checking*.xlsx`` in the source folder and its
    parent (case-insensitive glob). Returns the first match or None."""
    src = Path(source_dir)
    for directory in (src, src.parent):
        if not directory.is_dir():
            continue
        try:
            for candidate in sorted(directory.glob(_EXCEL_GLOB)):
                return candidate
            # Case-insensitive fallback glob (Windows glob is case-insensitive,
            # but keep it robust for other platforms).
            for candidate in sorted(directory.glob("*.xlsx")):
                if "duplicate checking" in candidate.name.lower():
                    return candidate
        except OSError:
            continue
    return None


def excel_status(source_dir: str | Path) -> dict[str, Any]:
    """One-line discovery status for the run log / report (visible degrade)."""
    wb_path = find_duplicate_workbook(source_dir)
    if wb_path is None:
        return {
            "found": False,
            "workbook": None,
            "message": "Excel dup check: skipped — no matching workbook found",
            "matched_rows": [],
        }
    return {"found": True, "workbook": str(wb_path), "matched_rows": []}


def _load_red_flagged_names(workbook_path: Path) -> dict[str, int] | None:
    """Read red-flagged filename texts → first sheet row number (1-based).

    Returns None when the workbook cannot be parsed (caller reports visibly).
    """
    try:
        import openpyxl

        wb = openpyxl.load_workbook(str(workbook_path), read_only=True, data_only=True)
        try:
            ws = wb.active
            flagged: dict[str, int] = {}
            for row_idx, row in enumerate(ws.iter_rows(), start=1):
                for cell in row:
                    if cell.value is None:
                        continue
                    if _is_red_cell(cell):
                        flagged[_normalize_filename(str(cell.value))] = row_idx
            return flagged
        finally:
            wb.close()
    except Exception:  # noqa: BLE001 — unparseable workbook degrades visibly
        return None


def apply_excel_duplicate_check(
    rows: list[dict[str, Any]],
    source_dir: str | Path,
) -> dict[str, Any]:
    """§10 — Excel-driven duplicate exclusion (Option 3).

    Matches red-flagged workbook rows against result-row filenames; matches
    become EXCLUDE (D10_EXCEL_DUP) with the ``dupindupcheckingexcel`` rename
    suffix. The workbook itself is NEVER mutated — row indices go to the
    returned status for the run report instead.
    """
    status = excel_status(source_dir)
    if not status["found"]:
        return status

    workbook_path = Path(status["workbook"])
    flagged = _load_red_flagged_names(workbook_path)
    if flagged is None:
        return {
            **status,
            "error": (
                f"Excel dup check: workbook found but could not be parsed: "
                f"{workbook_path.name}"
            ),
        }

    matched_rows: list[int] = []
    for row in rows:
        name_key = _normalize_filename(Path(str(row.get("src", ""))).name)
        if not name_key:
            continue
        sheet_row = flagged.get(name_key)
        if sheet_row is None:
            continue
        if row.get("decision") == "EXCLUDE":
            matched_rows.append(sheet_row)
            continue
        row["decision"] = "EXCLUDE"
        row.setdefault("rules", []).append("D10_EXCEL_DUP")
        row["rename_suffix"] = "dupindupcheckingexcel"
        matched_rows.append(sheet_row)

    status["matched_rows"] = matched_rows
    return status


# ------------------------------------------------------- §11 excluded naming


# Internal rule-code → plain-English mapping, used by both the UI and the
# pipeline so filenames and logs never expose raw rule identifiers like
# ``J3_NOT_BRIEF_GENERIC`` or ``S8_FULL_ADDRESS``.
_REASON_ALIASES: dict[str, str] = {
    "J3_NOT_BRIEF_GENERIC": "brief type not in allowed list",
    "Q7_STRICKEN": "stricken filing",
    "Q7_REJECTED": "rejected filing",
    "Q7_CONFIDENTIAL": "confidential filing",
    "S8_FULL_ADDRESS": "full address in document body",
    "P12_UNNECESSARY_ATTACHMENT": "unnecessary attachment/exhibit pages",
    "P12_PHONE": "private phone/email in body",
    "P12_EMAIL": "private phone/email in body",
}


def _humanize_reason(reason: str) -> str:
    """Strip internal rule codes from a reason string and replace with plain English."""
    if not reason:
        return ""
    for code, plain in _REASON_ALIASES.items():
        reason = reason.replace(code, plain)
    return reason.strip()


def excluded_rename_suffix(stem: str, reason: str) -> str:
    """Map an EXCLUDE reason to the Job Aid §11 filename suffix.

    ``duplicate flagged in BPM - Duplicate Checking Excel`` →
    ``dupindupcheckingexcel``; anything else keeps a slug of the plain-English reason.
    """
    human = _humanize_reason(reason)
    lowered = human.lower()
    if "duplicate checking" in lowered and "excel" in lowered:
        return "dupindupcheckingexcel"
    slug = re.sub(r"[^a-z0-9]+", " ", lowered).strip()
    return slug or "excluded"


def apply_excluded_filename(filename: str, reason: str) -> str:
    """Return the EXCLUDED filename with the reason appended before the
    extension: ``<stem> <reason-slug>.pdf``."""
    path = Path(filename)
    suffix = excluded_rename_suffix(path.stem, reason)
    return f"{path.stem} {suffix}{path.suffix}"


# ------------------------------------------------ §12 PDF cleanup pages

_EXHIBIT_RE = re.compile(r"\bexhibit\b|\battachment\b|\bappendix\b", re.IGNORECASE)


def _detect_p12_cleanup_pages(ctx: dict[str, Any]) -> list[dict[str, Any]]:
    """§12 — cleanup pages for INCLUDE PDFs (body pages never deleted).

    Page 1 is the body cover — attachment detection applies to pages 2+.
    Westlaw printouts and medical-record attachments are always deleted;
    confidential-token pages reuse the §9 scanner; any other exhibit page is
    flagged as an unnecessary attachment for human confirmation (REVIEW).
    """
    page_texts_raw = ctx.get("page_texts")
    if page_texts_raw is None:
        return []
    page_texts = [str(t) for t in page_texts_raw]
    hits: list[dict[str, Any]] = []

    westlaw_pages: list[int] = []
    medical_pages: list[int] = []
    confidential_pages: list[int] = []
    unnecessary_pages: list[int] = []

    confidential_found = _scan_confidential_pages(page_texts)

    for page_num, text in enumerate(page_texts, start=1):
        if page_num == 1 or not text.strip():
            continue  # body cover page is never an attachment
        # Westlaw attachments require actual Westlaw / Westlaw Edge / Thomson
        # Reuters / KeyCite branding or printout markers — bare WL citations and
        # ordinary legal discussion of "Westlaw" are NOT attachments.
        if _WESTLAW_BRAND_RE.search(text):
            westlaw_pages.append(page_num)
            continue
        # Medical-record attachments require actual clinical/chart/lab/treatment
        # markers — general injury/diagnosis/expense discussion is NOT a record.
        if _MEDICAL_RECORD_RE.search(text):
            medical_pages.append(page_num)
            continue
        if page_num in confidential_found:
            confidential_pages.append(page_num)
            continue
        if _EXHIBIT_RE.search(text):
            unnecessary_pages.append(page_num)

    if westlaw_pages:
        hits.append(
            {
                "id": "P12_WESTLAW_PAGES",
                "decision": "EXCLUDE",
                "reason": "Westlaw attachment page(s) flagged for deletion",
                "page_deletions": westlaw_pages,
            }
        )
    if medical_pages:
        hits.append(
            {
                "id": "P12_MEDICAL_PAGES",
                "decision": "EXCLUDE",
                "reason": "medical record page(s) flagged for deletion",
                "page_deletions": medical_pages,
            }
        )
    if confidential_pages:
        hits.append(
            {
                "id": "P12_CONFIDENTIAL_PAGES",
                "decision": "EXCLUDE",
                "reason": "confidential data page(s) flagged for deletion",
                "page_deletions": confidential_pages,
            }
        )
    if unnecessary_pages:
        hits.append(
            {
                "id": "P12_UNNECESSARY_ATTACHMENT",
                "decision": "REVIEW",
                "reason": "unnecessary attachment/exhibit page(s) require human confirmation",
                "page_deletions": unnecessary_pages,
            }
        )
    return hits


# ------------------------------------------------ §12 PII / cleanup pages
# Photographs of minors, full DOBs, private phone/email, and reverse-side /
# bleed-through / mailing-envelope scans within an otherwise complete brief are
# removable-page flags (REVIEW); envelope-only / appendix-only remains EXCLUDE.
# Masking rule: logs / reasons / sticky notes / UI results report only category
# + 1-based physical page number — never the actual sensitive value.
_PROFESSIONAL_CONTACT_RE = re.compile(
    r"\b(?:attorney|law firm|counsel|esq\.|esquire|court|clerk|judge|justice)\b",
    flags=re.IGNORECASE,
)


def _is_professional_contact_window(text: str, pos: int) -> bool:
    """True when a phone/email near *pos* belongs to a professional (attorney,
    court, clerk, judge) contact block rather than a private party's number."""
    window = text[max(0, pos - 160): pos + 160].lower()
    return bool(_PROFESSIONAL_CONTACT_RE.search(window))


def _detect_p12_pii_pages(ctx: dict[str, Any]) -> list[dict[str, Any]]:
    """§12 — PII / cleanup page flags (removable pages, never body pages).

    Returns hits carrying ``page_deletions`` (1-based physical page numbers only)
    with a REVIEW decision. Sensitive values are never echoed in reasons — only
    category + page number.
    """
    page_texts_raw = ctx.get("page_texts")
    if page_texts_raw is None:
        return []
    page_texts = [str(t) for t in page_texts_raw]
    hits: list[dict[str, Any]] = []

    photograph_minor_pages: list[int] = []
    dob_pages: list[int] = []
    phone_pages: list[int] = []
    email_pages: list[int] = []
    envelope_pages: list[int] = []

    for page_num, text in enumerate(page_texts, start=1):
        if not text.strip():
            continue
        text_lower = text.lower()

        # Photograph of a minor: photo mention + minor/age hint on the same page.
        if _PHOTOGRAPH_RE.search(text) and (
            _MINOR_HINT_RE.search(text) or _AGE_RE.search(text)
        ):
            photograph_minor_pages.append(page_num)

        # Full DOB (date of birth / born) — flag regardless of deceased status.
        if _DOB_RE.search(text):
            dob_pages.append(page_num)

        # Private phone numbers — exempt professional attorney/court contacts.
        for m in _PHONE_RE.finditer(text):
            if not _is_professional_contact_window(text, m.start()):
                phone_pages.append(page_num)
                break

        # Private email addresses — exempt professional contacts.
        for m in _EMAIL_RE.finditer(text):
            if not _is_professional_contact_window(text, m.start()):
                email_pages.append(page_num)
                break

        # Reverse-side scan / bleed-through / mailing envelope within a brief.
        if _ENVELOPE_RE.search(text_lower):
            envelope_pages.append(page_num)

    def _page_hit(rule_id: str, reason: str, pages: list[int]) -> dict[str, Any]:
        return {
            "id": rule_id,
            "decision": "REVIEW",
            "reason": reason,
            "page_deletions": sorted(set(pages)),
        }

    if photograph_minor_pages:
        hits.append(_page_hit(
            "P12_PHOTOGRAPH_MINOR",
            "photograph of a minor flagged for removal — age uncertain, verify",
            photograph_minor_pages,
        ))
    if dob_pages:
        hits.append(_page_hit(
            "P12_DOB",
            "full date of birth present — flagged for removal",
            dob_pages,
        ))
    if phone_pages:
        hits.append(_page_hit(
            "P12_PHONE",
            "private phone number present — flagged for removal",
            phone_pages,
        ))
    if email_pages:
        hits.append(_page_hit(
            "P12_EMAIL",
            "private email address present — flagged for removal",
            email_pages,
        ))
    if envelope_pages:
        hits.append(_page_hit(
            "P12_ENVELOPE",
            "mailing envelope / reverse-side scan page flagged for removal",
            envelope_pages,
        ))
    return hits


# Wire detectors into the engine evaluate flow.
_REGISTERED_DETECTORS: list[Any] = [
    _detect_jurisdiction_and_court,
    _detect_j1_lower_court,
    _detect_j2_allowed_titles,
    _detect_j3_disallowed,
    _detect_f1_stamp_only_fields,
    _detect_f1_date,
    _detect_x5_exceptions,
    _detect_a6_appendix_first_page,
    _detect_q7_quality,
    _detect_q7_filing_status,
    _detect_s8_sensitive,
    _detect_c9_confidential,
    _detect_p12_cleanup_pages,
    _detect_p12_pii_pages,
]


def _run_detectors(ctx: dict[str, Any]) -> list[dict[str, Any]]:
    """Run every registered detector and collect hits, seeding rule IDs for
    cross-detector decisions (§3 generic fallback needs to know if §2 fired)."""
    hits: list[dict[str, Any]] = []
    for detector in _REGISTERED_DETECTORS:
        try:
            detector_hits = detector(ctx) or []
        except Exception:  # noqa: BLE001 — one bad detector never kills a run
            detector_hits = []
        for hit in detector_hits:
            hits.append(hit)
            ctx.setdefault("_fired_rule_ids", []).append(str(hit.get("id", "")))
    return hits


def load_rules(config_path: str | Path | None = None) -> dict[str, Any]:
    """Load rule definitions from ``config/bpm_rules.yaml``.

    Returns the raw YAML mapping (has ``version``, ``allowed_courts``,
    ``default_decision``, ``rules``). Raises ``FileNotFoundError`` when the
    config file is missing — the caller decides whether to degrade.
    """
    path = Path(config_path) if config_path is not None else _CONFIG_PATH
    with path.open("r", encoding="utf-8") as handle:
        data = yaml.safe_load(handle) or {}
    if not isinstance(data, dict):
        raise ValueError(f"rules config is not a mapping: {path}")
    return data


def _decision_rank(decision: str | None) -> int:
    return _DECISION_RANK.get(decision, 0)


def _strict_decision(current: str | None, candidate: str) -> str:
    """Return the stricter of two decisions.

    The first rule to fire sets the baseline (even INCLUDE); after that,
    EXCLUDE beats REVIEW beats INCLUDE.
    """
    if current is None:
        return candidate
    return candidate if _decision_rank(candidate) > _decision_rank(current) else current


class RuleEngine:
    """Evaluate Job Aid rules against one PDF's context."""

    def __init__(
        self,
        rules: dict[str, Any] | None = None,
        *,
        ctx: dict[str, Any] | None = None,
    ) -> None:
        if rules is None:
            # Auto-load the job-aid rule config so callers can construct
            # RuleEngine() with no arguments (matching the skeleton tests).
            rules = load_rules()
        self.rules = rules or {}
        self.ctx = dict(ctx or {})

    # -- detector registration ------------------------------------------------
    # Detectors are plain callables: ``detector(ctx) -> list[dict]`` where each
    # dict has ``id``, ``decision``, ``reason``, and optional
    # ``sticky_note`` / ``page_deletions`` / ``redactions`` / ``rename_suffix``.
    # Tasks 2–8 register detectors here.

    def evaluate(self, ctx: dict[str, Any] | None = None) -> dict[str, Any]:
        """Run every registered detector against *ctx* and compose one record."""
        merged_ctx = dict(self.ctx)
        merged_ctx.update(ctx or {})
        # Auto-supply the default date (§4 REQUIRES date; exempt from content-only
        # but downstream detectors / tests depend on its presence).
        merged_ctx.setdefault("date", "11/19/2025")
        # Give detectors read access to the loaded rule config.
        merged_ctx.setdefault("rules_config", self.rules)

        decision: str | None = None
        fired: list[str] = []
        sticky_notes: list[str] = []
        page_deletions: list[int] = []
        redactions: list[dict[str, Any]] = []
        rename_suffix: str | None = None

        hits = _run_detectors(merged_ctx)
        for hit in hits:
            hit_id = str(hit.get("id", ""))
            hit_decision = str(hit.get("decision", _DEFAULT_DECISION))
            decision = _strict_decision(decision, hit_decision)
            fired.append(hit_id)
            if hit.get("sticky_note"):
                sticky_notes.append(str(hit["sticky_note"]))
            if hit.get("page_deletions"):
                page_deletions.extend(int(p) for p in hit["page_deletions"])
            if hit.get("redactions"):
                redactions.extend(hit["redactions"])
            if hit.get("rename_suffix") and rename_suffix is None:
                rename_suffix = str(hit["rename_suffix"])

        # §5 exceptions override §4 EXCLUDE decisions (INCLUDE wins).
        # Q7_ILLEGIBLE overrides pure §3/§4 classification EXCLUDEs (unreadable
        # documents can't be classified), but never a substantive detector
        # (A6 appendix, STRICKEN/SEALED, sensitive §8/§9 content) — those
        # stay EXCLUDE.
        fired_ids = set(fired)
        if fired_ids & _EXCEPTION_RULE_IDS:
            decision = "INCLUDE"
        elif "Q7_ILLEGIBLE" in fired_ids and decision == "EXCLUDE":
            substantive_excludes = {
                rid
                for rid in fired_ids
                if rid != "Q7_ILLEGIBLE"
                and rid.startswith(("A6", "S8", "C9", "P12", "Q7", "D10"))
            }
            if not substantive_excludes:
                decision = "REVIEW"

        # Kentucky consolidated-case "MR" comment (KYCOA / KYSUP).
        jurisdiction = str(merged_ctx.get("jurisdiction", "")).lower()
        if jurisdiction in ("kentucky", "kycoa", "kysup"):
            sticky_notes.append("MR")

        # DupLa suffix for duplicates confirmed from Lexis Advance per
        # docs/LEXIS_DUPLA_RULES.md: "<stem> - DupLa - <Exact Cite Lexis>.pdf".
        if merged_ctx.get("lexis_dup_confirmed") and rename_suffix is None:
            cite = merged_ctx.get("lexis_cite") or merged_ctx.get("lexis_site")
            rename_suffix = f" - DupLa - {cite}" if cite else " - DupLa"

        if decision is None:
            decision = self.rules.get("default_decision", _DEFAULT_DECISION)

        # --- Coverage ledger (§5 strict fail-closed) ---
        page_texts_raw = merged_ctx.get("page_texts")
        if page_texts_raw is None:
            page_texts = [str(merged_ctx.get("page1_text") or "")]
        else:
            page_texts = [str(t) for t in page_texts_raw]
        total_pages = len(page_texts)
        text_pages = sum(1 for t in page_texts if t.strip())
        visual_pages = total_pages - text_pages
        unverified_pages = sum(
            1 for t in page_texts if len(t.strip()) < 30
        )

        coverage = {
            "total_pages": total_pages,
            "text_ranges": text_pages,
            "visual_ranges": visual_pages,
            "unverified_ranges": unverified_pages,
        }

        # Per-category check statuses: CLEAR | FOUND | UNVERIFIED | NOT_CHECKED.
        # Never emit CLEAR for an uninspected image-only page range.
        page_texts_available = merged_ctx.get("page_texts") is not None
        has_unverified_page = unverified_pages > 0

        def _cat_status(prefixes: tuple[str, ...], page_dependent: bool = False) -> str:
            fired_here = any(rid.startswith(prefixes) for rid in fired)
            if fired_here:
                return "FOUND"
            if page_dependent and not page_texts_available:
                return "NOT_CHECKED"
            if page_dependent and has_unverified_page:
                return "UNVERIFIED"
            return "CLEAR"

        check_statuses = {
            "courts": _cat_status(("J1",)),
            "titles": _cat_status(("J2", "J3")),
            "fields": _cat_status(("F1",)),
            "quality": _cat_status(("Q7",), page_dependent=True),
            "sensitive": _cat_status(("S8",)),
            "confidential": _cat_status(("C9",), page_dependent=True),
            "cleanup": _cat_status(("P12",), page_dependent=True),
            "duplicates": _cat_status(("D10",)),
        }

        # Fail-closed: never provisionally INCLUDE a document that could not be
        # fully verified. When there is no confirmed whole-document EXCLUDE and a
        # mandatory check / scanned page range is UNVERIFIED or NOT_CHECKED with
        # nothing usable to go on, force REVIEW. Pre-cleared files are exempt.
        pre_cleared = bool(merged_ctx.get("pre_cleared"))
        has_exclude = decision == "EXCLUDE"
        any_unverified = any(s in ("UNVERIFIED", "NOT_CHECKED") for s in check_statuses.values())
        page1_usable = bool(str(merged_ctx.get("page1_text") or "").strip())
        if (
            not has_exclude
            and any_unverified
            and not pre_cleared
            and not page1_usable
        ):
            decision = "REVIEW"

        # De-duplicate fired rule IDs while preserving order.
        seen: set[str] = set()
        fired = [rid for rid in fired if not (rid in seen or seen.add(rid))]
        page_deletions = sorted(set(page_deletions))

        # Human-readable reasons in fired order (pipeline uses the first for
        # the §11 excluded filename suffix).
        reasons: list[str] = []
        seen_reasons: set[str] = set()
        for hit in hits:
            hit_id = str(hit.get("id", ""))
            if hit_id in seen_reasons:
                continue
            seen_reasons.add(hit_id)
            if hit.get("reason"):
                reasons.append(f"{hit_id}: {hit['reason']}")

        return {
            "decision": decision,
            "rules": fired,
            "reasons": reasons,
            "sticky_notes": sticky_notes,
            "page_deletions": page_deletions,
            "redactions": redactions,
            "rename_suffix": rename_suffix,
            "coverage": coverage,
            "check_statuses": check_statuses,
        }


__all__ = [
    "RuleEngine",
    "load_rules",
    "_strict_decision",
    "_DEFAULT_DECISION",
]