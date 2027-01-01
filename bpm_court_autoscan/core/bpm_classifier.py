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
# Court-specific rule overrides. Rules are merged with defaults and
# re-sorted by priority (lower = more specific = checked first).
COURT_OVERRIDES: dict[str, tuple[BpmRule, ...]] = {
    "darke": (
        # HIGH-PRIORITY EXCLUSIONS (priority 5-9): run BEFORE any brief rule
        # These catch court/administrative entries that mention "brief" in body text.
        _rule("exclude", "JournalEntry", 5,
              r"^\s*JOURNAL\s+ENTRY\b"),
        _rule("exclude", "DecisionEntry", 6,
              r"^\s*DECISION\s+(?:AND\s+)?ENTRY\b"),
        _rule("exclude", "JudgmentEntry", 7,
              r"^\s*JUDGMENT\s+ENTRY\b"),
        _rule("exclude", "FinalEntry", 8,
              r"^\s*FINAL\s+ENTRY\b"),
        _rule("exclude", "ShowCause", 9,
              r"^\s*SHOW\s+CAUSE\b"),
        _rule("exclude", "OrderOrOrdered", 10,
              r"^\s*ORDER(?:ED\s+THAT)?\b"),
        # "EXTENSION OF TIME" and "ADDITIONAL TIME" as standalone entry prefixes
        # (not buried in brief body text). Must be start-anchored to avoid
        # false positives on briefs mentioning extension deadlines.
        _rule("exclude", "ExtensionOfTime", 11,
              r"^\s*EXTENSION\s+OF\s+TIME\b"),
        _rule("exclude", "AdditionalTime", 11,
              r"^\s*ADDITIONAL\s+TIME\b"),
        _rule("exclude", "MotionForExtension", 12,
              r"^\s*MOTION\s+FOR\s+EXTENSION\b"),
        # MOTION TO WITHDRAW (and similar counsel withdrawal motions)
        _rule("exclude", "MotionToWithdraw", 12,
              r"^\s*MOTION\s+TO\s+WITHDRAW\b"),
        # EXTENSION OF TIME / ADDITIONAL TIME / ENLARGING TIME when part of
        # a motion title (e.g., "MOTION TO WITHDRAW ... AND FOR EXTENSION OF TIME").
        # These are NOT start-anchored because they appear after "MOTION ...".
        # The start-anchored versions (pri 11) catch standalone entries.
        _rule("exclude", "MotionForExtensionOfTime", 12,
              r"^\s*MOTION\b.*\bFOR\s+EXTENSION\s+OF\s+TIME\b"),
        _rule("exclude", "MotionForAdditionalTime", 12,
              r"^\s*MOTION\b.*\bADDITIONAL\s+TIME\b"),
        _rule("exclude", "MotionEnlargingTime", 12,
              r"^\s*MOTION\b.*\b(?:ENLARGING|ENLGARGING)\s+TIME\b"),
        # Generic MOTION exclusion: catches "MOTION ..." at start that are NOT
        # protected target motions (Rehearing, Review, Reconsideration, Relief from Final Order).
        # Runs at priority 13 (before briefs at 19+, but uses negative lookahead
        # to NOT match the protected motions which have their own include rules
        # at default priorities 33-35).
        _rule("exclude", "MotionGeneric", 13,
              r"^\s*MOTION\b(?!.*\b(?:FOR\s+(?:REHEARING|REVIEW|RECONSIDER(?:ATION)?)|TO\s+RECONSIDER(?:ATION)?|RELIEF\s+FROM\s+FINAL\s+ORDER)\b)"),
        _rule("exclude", "Affidavit", 13,
              r"^\s*AFFIDAVIT\b"),
        _rule("exclude", "Opinion", 14,
              r"^\s*OPINION\b"),
        _rule("exclude", "Transcript", 15,
              r"^\s*TRANSCRIPT\b"),
        _rule("exclude", "Praecipe", 16,
              r"^\s*PRAECIPE\b"),
        _rule("exclude", "Notification", 17,
              r"^\s*NOTIFICATION\b"),

        # MERITS BRIEF - Darke-specific brief type (matches "MERITS BRIEF OF ...",
        # "MERITS BRIEF" anywhere in title). Must beat GenericBrief (pri 27).
        _rule("briefs", "MeritsBrief", 26,
              r"\bMERITS\s+BRIEF\b"),
        # "BRIEF OF ... APPELLANT/APPELLEE" format (Darke-specific)
        # Priority 19: beats generic ReplyBrief (20) and Appellant/AppelleeBrief (22/23).
        # Use tight gap (?:\s+\S+){0,4}\s+ instead of greedy .* to prevent
        # cross-matching between caption (e.g., "DEFENDANT-APPELLANT") and title
        # (e.g., "BRIEF OF PLAINTIFF-APPELLEE, STATE OF OHIO").
        _rule("briefs", "AppellantReplyBrief", 19,
              r"\bREPLY\s+BRIEF\b(?:\s+OF)?(?:\s+(?:THE|DEFENDANT|PLAINTIFF))?\s+(?:DEFENDANT[-\s]?)?APPELLANTS?\b"),
        _rule("briefs", "AppelleeReplyBrief", 19,
              r"\bREPLY\s+BRIEF\b(?:\s+OF)?(?:\s+(?:THE|DEFENDANT|PLAINTIFF))?\s+(?:PLAINTIFFS?[-\s]?)?(?:APPELLEES?|RESPONDENTS?|APPLLEE)\b"),
        # Also catch "REPLY BRIEF OF APPELLANT" without "OF" after BRIEF
        _rule("briefs", "AppellantReplyBrief", 19,
              r"\bREPLY\s+BRIEF\b(?:\s+OF)?\s+APPELLANT\b"),
        _rule("briefs", "AppelleeReplyBrief", 19,
              r"\bREPLY\s+BRIEF\b(?:\s+OF)?\s+(?:APPELLEE|RESPONDENT)\b"),
        # Catch "APPELLANT REPLY BRIEF" / "APPELLANT'S REPLY BRIEF" format
        # (appellant name comes BEFORE "REPLY BRIEF" instead of after)
        _rule("briefs", "AppellantReplyBrief", 19,
              r"\b(?:APPELLANTS?|DEFENDANT[-\s]?APPELLANTS?)(?:'S)?\s+REPLY\s+BRIEF\b"),
        _rule("briefs", "AppelleeReplyBrief", 19,
              r"\b(?:APPELLEES?|RESPONDENTS?|PLAINTIFFS?[-\s]?APPELLEES?)(?:'S)?\s+REPLY\s+BRIEF\b"),
        _rule("briefs", "AppellantBrief", 21,
              r"\bBRIEF\s+OF\b(?:\s+(?:THE|DEFENDANT|PLAINTIFF))?\s+(?:DEFENDANT[-\s]?)?APPELLANTS?\b"),
        _rule("briefs", "AppelleeBrief", 21,
              r"\bBRIEF\s+OF\b(?:\s+(?:THE|DEFENDANT|PLAINTIFF))?\s+(?:PLAINTIFFS?[-\s]?)?(?:APPELLEES?|RESPONDENTS?|APPLLEE)\b"),
        # Tolerate typo "APPLLEE" -> "APPELLEE" (Darke data quality)
        _rule("briefs", "AppelleeBrief", 21,
              r"\bBRIEF\s+OF\b(?:\s+(?:THE|DEFENDANT|PLAINTIFF))?\s+PLAINTIFFS?[-\s]?APPLLEE\b"),

        # Additional Darke exclusions for administrative/court-action docs
        # that aren't caught by the high-priority patterns above.
        _rule("exclude", "AffidavitNonService", 55,
              r"\bAFFIDAVIT\s+(?:OF\s+)?(?!SERVICE\b)\w+"),
        _rule("exclude", "JournalEntryGeneric", 55,
              r"\bJOURNAL\s+ENTRY\b"),
        _rule("exclude", "FinalEntryGeneric", 55,
              r"\bFINAL\s+ENTRY\b"),
        _rule("exclude", "NotificationGeneric", 55,
              r"\bNOTIFICATION\b"),
        _rule("exclude", "PraecipeGeneric", 55,
              r"\bPRAECIPE\b"),
        _rule("exclude", "Costs", 55,
              r"\bCOSTS?\b"),
    ),
}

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
    ``OHCoa_29498_``, path components (only for actual file paths, not
    docket text with slashes like "DEFENDANT/APPELLANT"), and separators
    (``_``, ``-``, ``.``), splits camel-case labels
    (``AppellantBrief`` -> ``Appellant Brief``), and collapses whitespace.
    Matching itself is case-insensitive.
    """
    text = str(raw or "").strip()

    # Strip path component ONLY if it looks like an actual file path:
    # - the part after the last "/" has a court prefix (OHCoa_, NYAD2_, etc.)
    # - OR the part after "/" has a file extension and the part before "/"
    #   contains path separators (\ or multiple /).
    # This avoids stripping "DEFENDANT/APPELLANT" in docket descriptions.
    def _maybe_strip_path(t: str) -> str:
        parts = t.rsplit("/", 1)
        if len(parts) != 2:
            return t
        before, after = parts
        after_has_ext = bool(re.search(r"\.(pdf|PDF|txt|TXT|doc|DOC|docx|DOCX)$", after))
        before_is_path = "\\" in before or "/" in before
        if _PREFIX_RE.match(after) or (after_has_ext and before_is_path):
            return after
        return t

    text = _maybe_strip_path(text)
    text = text.rsplit("\\", 1)[-1]  # backslash paths (Windows) are safe

    # Strip file extension(s).
    text = re.sub(r"(?:\.pdf|\.PDF)$", "", text).strip()
    # Strip court prefixes like "OHCoa_29498_".
    text = _PREFIX_RE.sub("", text)
    # Split camelCase so "AppellantBrief" becomes "Appellant Brief".
    text = _CAMEL_RE.sub(" ", text)
    # Separators -> spaces, collapse runs. Possessives/apostrophes vanish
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


def classify_bpm_with_rule(
    raw_text_or_filename: str,
    *,
    court_key: str | None = None,
) -> tuple[str, str, str]:
    """Classify and return (category, rule_label, normalized_text).

    ``rule_label`` is the BpmRule.label (e.g., "AppellantBrief", "ReplyBrief",
    "MeritsBrief", "GenericBrief") which can be used for court-specific
    filename conventions. Returns "Unknown" for rule_label when no match.
    """
    normalized = _normalize_text(raw_text_or_filename)
    if not normalized:
        return ("unknown", "Unknown", "Unknown")
    for rule, patterns in _compiled_for(court_key):
        for pat in patterns:
            if pat.search(normalized):
                return (rule.category, rule.label, normalized)
    return ("unknown", "Unknown", "Unknown")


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