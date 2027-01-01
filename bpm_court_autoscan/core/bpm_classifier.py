"""Shared BPM (Briefs, Pleadings, Motions) document classifier.

Single source of truth for identifying BPM documents across all court and
county scrapers. Pure Python — no Playwright / PySide6 / pypdf imports.

Baseline rules are built from the two existing production rule sets:

* Ohio 2nd District — ``TARGET_DOCUMENTS`` and the negative-exclusion /
  doc-type prefix lists in
  ``bpm_court_autoscan/courts/Ohio/county/montgomery_download.py``
  (AppellantBrief, AppelleeReplyBrief, PetitionForWritOf*, MotionFor*,
  MemorandumIn*, plus NOTICE/ORDER/JUDGMENT/TRANSCRIPT/RECORD/etc.
  exclusions).
* New York AD2 — ``config/bpm_rules.yaml`` §2 INCLUDE / §3 EXCLUDE rules
  (appellant/appellee/reply/cross-appellant/supplemental/amicus/
  intervenor/letter/response/pro se briefs, petitions for review /
  rehearing / mandamus / certiorari / habeas corpus, motions for
  rehearing/review/reconsideration, and notice/order/judgment/opinion/
  certificate/declaration/appendix/request/report exclusions).

Rules are matched in ``priority`` order (lower = checked first = more
specific). The first rule whose patterns match wins.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Iterable

# Valid rule categories.
BPM_CATEGORIES = ("briefs", "pleadings", "motions", "exclude")


@dataclass(frozen=True)
class BpmRule:
    """One classification rule.

    Attributes:
        category: "briefs" | "pleadings" | "motions" | "exclude".
        label: Human-readable rule name (used as the fallback normalized
            label when no better text is available).
        patterns: Raw regex strings matched case-insensitively against the
            normalized document text.
        priority: Lower numbers are checked first (more specific first).
    """

    category: str
    label: str
    patterns: tuple[str, ...]
    priority: int


def _rule(category: str, label: str, priority: int, *patterns: str) -> BpmRule:
    assert category in BPM_CATEGORIES, f"bad category: {category}"
    return BpmRule(category, label, patterns, priority)


# --------------------------------------------------------------------------
# DEFAULT_BPM_RULES — ordered by priority (most specific first).
#
# Priority bands:
#   10–49  specific INCLUDES that must beat broad exclusions
#          (e.g. "Response to Petition to Transfer" before generic
#          response/order exclusions; "Order to Show Cause" before
#          the generic ORDER exclusion)
#   50–69  exclusions (administrative / non-party-filing documents)
#   70–89  remaining specific pleadings & brief patterns
#   90–99  generic fallback patterns (generic motion/memorandum/response)
# --------------------------------------------------------------------------
_RAW_RULES: tuple[BpmRule, ...] = (
    # -- Specific includes that must win over generic exclusions ----------
    _rule("pleadings", "ResponseToPetitionToTransfer", 10,
          r"\bRESPONSE\s+TO\s+PETITION\s+TO\s+TRANSFER\b"),
    _rule("pleadings", "ResponseToCertiorariApplication", 11,
          r"\bRESPONSE\s+TO\s+(?:\S+\s+)*CERTIORARI\b"),
    _rule("motions", "OrderToShowCause", 12,
          r"\bORDER\s+TO\s+SHOW\s+CAUSE\b"),
    # -- Briefs (most specific → most general) -----------------------------
    _rule("briefs", "ReplyBrief", 20,
          r"\b(?:REPLY|REBUTTAL)\s+BRIEF\b"),
    _rule("briefs", "CrossAppellantBrief", 21,
          r"\bCROSS[-\s]?APPEL(?:L?EE|ANT)(?:'S)?\s+(?:REPLY\s+)?BRIEF\b"),
    _rule("briefs", "AppellantBrief", 22,
          r"\bAPPELLANT(?:'S)?\s+BRIEF\b"),
    _rule("briefs", "AppelleeRespondentBrief", 23,
          r"\b(?:APPELLEE|RESPONDENT)(?:'S)?\s+BRIEF\b"),
    _rule("briefs", "ProSeBrief", 24,
          r"\bPRO\s+SE\s+BRIEF\b"),
    _rule("briefs", "SupplementalBrief", 25,
          r"\bSUPPLEMENTAL\s+BRIEF\b"),
    _rule("briefs", "AmicusBrief", 25,
          r"\bAMICUS\s+BRIEF\b"),
    _rule("briefs", "AndersBrief", 25,
          r"\bANDERS\s+BRIEF\b"),
    _rule("briefs", "IntervenorBrief", 25,
          r"\bINTERVENOR\s+BRIEF\b"),
    _rule("briefs", "LetterBrief", 25,
          r"\bLETTER\s+BRIEF\b"),
    _rule("briefs", "ResponseBrief", 26,
          r"\bRESPONSE\s+BRIEF\b"),
    _rule("briefs", "OpeningBrief", 26,
          r"\bOPENING\s+BRIEF\b"),
    _rule("briefs", "AnswerBrief", 26,
          r"\bANSWER\s+BRIEF\b"),
    # Generic BRIEF only when the title STARTS with a brief prefix — a
    # stray "brief" inside order body text must never match (mirrors
    # Ohio _GENERIC_BRIEF_STARTS).
    _rule("briefs", "GenericBrief", 27,
          r"^(?:MERIT\s+|INITIAL\s+|OPENING\s+|ANSWER\s+)?BRIEF\b"),
    # -- Specific motions that must win over generic exclusions ------------
    _rule("motions", "MemorandumInSupportOfJurisdiction", 30,
          r"\bMEMORANDUM\s+IN\s+SUPPORT\s+OF\s+JURISDICTION\b"),
    _rule("motions", "MemorandumInResponse", 31,
          r"\bMEMORANDUM\s+IN\s+RESPONSE\b"),
    _rule("motions", "ApplicationForWritOfCertiorari", 32,
          r"\bAPPLICATION\s+FOR\s+WRIT\s+OF\s+CERTIORARI\b"),
    _rule("motions", "MotionForRehearing", 33,
          r"\b(?:MOTION|APPLICATION)\s+FOR\s+REHEARING\b"),
    _rule("motions", "MotionForReview", 34,
          r"\b(?:MOTION|APPLICATION)\s+FOR\s+REVIEW\b"),
    _rule("motions", "MotionForReconsideration", 35,
          r"\b(?:MOTION|APPLICATION)\s+(?:FOR|TO)\s+RECONSIDER(?:ATION)?\b"),
    _rule("motions", "AffirmationInSupportOrOpposition", 36,
          r"\bAFFIRMATION\s+IN\s+(?:SUPPORT|OPPOSITION)\b"),
    # -- Pleadings ----------------------------------------------------------
    _rule("pleadings", "PetitionForWrit", 40,
          r"\bPETITION\s+FOR\s+WRIT\s+OF\s+"
          r"(?:HABEAS\s+CORPUS|CERTIORARI|MANDAMUS)\b"),
    _rule("pleadings", "PetitionForRehearingOrReview", 41,
          r"\bPETITION\s+FOR\s+(?:REHEARING|REVIEW)\b"),
    _rule("pleadings", "Petition", 42,
          r"\bPETITION\b"),
    _rule("pleadings", "Pleading", 43,
          r"\bPLEADING\b"),
    _rule("pleadings", "Complaint", 44,
          r"\bCOMPLAINT\b"),
    _rule("pleadings", "Answer", 45,
          r"\bANSWER\b"),
    # -- Exclusions (administrative / court-action documents) ---------------
    _rule("exclude", "ProofOfService", 50,
          r"\b(?:PROOF|CERTIFICATE|AFFIDAVIT)\s+OF\s+SERVICE\b"),
    _rule("exclude", "Notice", 51,
          r"\bNOTICE\b"),
    _rule("exclude", "SchedulingOrBriefingOrder", 52,
          r"\b(?:SCHEDULING|BRIEFING)\s+(?:ORDER|SCHEDULE)\b"),
    _rule("exclude", "Decision", 53,
          r"\bDECISION\b"),
    _rule("exclude", "Order", 54,
          r"\bORDER\b"),
    _rule("exclude", "JudgmentEntry", 55,
          r"\bJUDGMENT(?:\s+ENTRY)?\b"),
    _rule("exclude", "Transcript", 56,
          r"\bTRANSCRIPT\b"),
    _rule("exclude", "RecordOnAppeal", 57,
          r"\bRECORD\s+ON\s+APPEAL\b"),
    _rule("exclude", "FeeWaiver", 58,
          r"\bFEE\s+WAIVER\b"),
    _rule("exclude", "Exhibit", 59,
          r"\bEXHIBIT\b"),
    _rule("exclude", "Appendix", 60,
          r"\bAPPENDIX\b"),
    _rule("exclude", "Declaration", 61,
          r"\bDECLARATION\b"),
    _rule("exclude", "Opinion", 62,
          r"\bOPINION\b"),
    # -- Generic fallbacks (lowest priority) --------------------------------
    _rule("motions", "GenericMotion", 90,
          r"\b(?:MOTION|APPLICATION)\b"),
    _rule("motions", "GenericMemorandum", 91,
          r"\bMEMORANDUM\b"),
    _rule("motions", "GenericResponse", 92,
          r"^RESPONSE\b"),
)

# Public, priority-ordered tuple (most specific first).
DEFAULT_BPM_RULES: tuple[BpmRule, ...] = tuple(
    sorted(_RAW_RULES, key=lambda r: (r.priority, r.label))
)

# Per-court overrides. A court entry's rules are checked BEFORE the
# defaults (they are merged and re-sorted by priority). Example for a
# future court:
#
# COURT_OVERRIDES: dict[str, tuple[BpmRule, ...]] = {
#     "ky_coa": (
#         _rule("motions", "MotionForReliefFromFinalOrder", 15,
#               r"\bRELIEF\s+FROM\s+FINAL\s+ORDER\b"),
#     ),
# }
COURT_OVERRIDES: dict[str, tuple[BpmRule, ...]] = {}

# Compiled-pattern caches: default list, plus one per court override key.
_DEFAULT_COMPILED: tuple[tuple[BpmRule, tuple[re.Pattern[str], ...]], ...] = tuple(
    (rule, tuple(re.compile(p, re.IGNORECASE) for p in rule.patterns))
    for rule in DEFAULT_BPM_RULES
)
_OVERRIDE_COMPILED: dict[str, tuple[tuple[BpmRule, tuple[re.Pattern[str], ...]], ...]] = {}


def _compiled_for(court_key: str | None):
    """Return the (rule, compiled-patterns) pairs for a court, overrides first."""
    if court_key is None or court_key not in COURT_OVERRIDES:
        return _DEFAULT_COMPILED
    if court_key not in _OVERRIDE_COMPILED:
        override_rules = tuple(
            sorted(
                COURT_OVERRIDES[court_key] + DEFAULT_BPM_RULES,
                key=lambda r: (r.priority, r.label),
            )
        )
        _OVERRIDE_COMPILED[court_key] = tuple(
            (rule, tuple(re.compile(p, re.IGNORECASE) for p in rule.patterns))
            for rule in override_rules
        )
    return _OVERRIDE_COMPILED[court_key]


# Common court filename prefixes to strip, e.g. "OHCoa_29498_", "NYAD2_123_".
_PREFIX_RE = re.compile(r"^[A-Za-z][A-Za-z0-9]*[_\-\s]\d+[_\-\s]+")
_CAMEL_RE = re.compile(r"(?<=[a-z0-9])(?=[A-Z])")


def _normalize_text(raw: str) -> str:
    """Normalize a filename or docket description for matching.

    Strips file extensions (.pdf), common court filename prefixes such as
    ``OHCoa_29498_``, path components, and separators (``_``, ``-``, ``.``),
    splits camel-case labels (``AppellantBrief`` → ``Appellant Brief``),
    and collapses whitespace. Matching itself is case-insensitive.
    """
    text = str(raw or "").strip()
    # Keep only the last path component.
    text = text.rsplit("/", 1)[-1].rsplit("\\", 1)[-1]
    # Strip file extension(s).
    text = re.sub(r"(?:\.pdf|\.PDF)$", "", text).strip()
    # Strip court prefixes like "OHCoa_29498_".
    text = _PREFIX_RE.sub("", text)
    # Split camelCase so "AppellantBrief" becomes "Appellant Brief".
    text = _CAMEL_RE.sub(" ", text)
    # Separators → spaces, collapse runs. Possessives/apostrophes vanish
    # so "Appellant's Reply Brief" matches appellant/reply patterns cleanly.
    text = text.replace("'", "")
    text = re.sub(r"[_\-.]+", " ", text)
    text = re.sub(r"\s+", " ", text).strip()
    return text


def classify_bpm(
    raw_text_or_filename: str,
    *,
    court_key: str | None = None,
) -> tuple[str, str]:
    """Classify a document title/filename into a BPM category.

    Returns ``(category, normalized_label)`` where category is one of
    ``"briefs"``, ``"pleadings"``, ``"motions"``, ``"exclude"``, or
    ``"unknown"`` when nothing matched. ``normalized_label`` is the
    cleaned-up document text (or ``"Unknown"``).
    """
    normalized = _normalize_text(raw_text_or_filename)
    if not normalized:
        return ("unknown", "Unknown")
    for rule, patterns in _compiled_for(court_key):
        for pat in patterns:
            if pat.search(normalized):
                return (rule.category, normalized)
    return ("unknown", "Unknown")


def is_target_bpm(
    raw_text_or_filename: str,
    *,
    court_key: str | None = None,
) -> bool:
    """True when the document is a BPM target (briefs/pleadings/motions)."""
    category, _ = classify_bpm(raw_text_or_filename, court_key=court_key)
    return category in ("briefs", "pleadings", "motions")


def count_bpm_breakdown(
    items: Iterable[str],
    *,
    court_key: str | None = None,
) -> tuple[int, int, int, int]:
    """Count items per BPM category.

    Returns ``(briefs, pleadings, motions, unknown)``. Documents matched
    by an ``exclude`` rule are deliberately counted in no bucket — they
    are non-target paperwork, not unrecognized documents.
    """
    briefs = pleadings = motions = unknown = 0
    for item in items:
        category, _ = classify_bpm(item, court_key=court_key)
        if category == "briefs":
            briefs += 1
        elif category == "pleadings":
            pleadings += 1
        elif category == "motions":
            motions += 1
        elif category == "unknown":
            unknown += 1
    return (briefs, pleadings, motions, unknown)