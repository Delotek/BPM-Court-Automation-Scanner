"""Pure brief-title matching rules."""

from __future__ import annotations

from typing import Sequence

DELETED_MARKER: str = "*** deleted ***"

# Job Aid target categories beyond briefs. Phrases here win over the generic
# "motion" exclude word (e.g. "Motion for Rehearing" must not be excluded).
TARGET_CATEGORY_PHRASES: dict[str, tuple[str, ...]] = {
    "pleadings": (
        "petition for review",
        "petition for rehearing",
        "writ of mandamus",
        "writ of certiorari",
        "writ of habeas corpus",
    ),
    "motions": (
        "motion for rehearing",
        "motion for review",
        "motion for reconsideration",
    ),
}

# Job Aid target petitions/motions, mirroring brief_match.target_any in
# config/ny_ad2.yaml. Applied before exclude_any so the generic "motion"
# exclude word never suppresses these specific phrases.
DEFAULT_TARGET_ANY: tuple[str, ...] = (
    "petition for review",
    "petition for rehearing",
    "writ of mandamus",
    "writ of certiorari",
    "writ of habeas corpus",
    "motion for rehearing",
    "motion for review",
    "motion for reconsideration",
)

DEFAULT_INCLUDE_ANY: tuple[str, ...] = ("brief",)
DEFAULT_EXCLUDE_ANY: tuple[str, ...] = (
    "motion",
    "notice",
    "order",
    "decision",
    "affirmation",
    "affidavit",
    "letter",
    "stipulation",
)


def is_target_category_phrase(title: str | None) -> bool:
    """Return True if the title names a Job Aid pleading/motion category.

    These specific phrases match even though they contain a generic exclude
    word such as "motion" or "petition" — the specific phrase wins.
    """
    if not title or not isinstance(title, str):
        return False
    lowered = title.strip().lower()
    if not lowered:
        return False
    phrases = {phrase for group in TARGET_CATEGORY_PHRASES.values() for phrase in group}
    phrases.update(DEFAULT_TARGET_ANY)
    return any(phrase in lowered for phrase in phrases)


def is_deleted_title(title: str | None) -> bool:
    """Return True if the title carries the site's *** DELETED *** marker."""
    if not title or not isinstance(title, str):
        return False
    return DELETED_MARKER in title.strip().lower()


def is_brief_title(
    title: str | None,
    include_any: Sequence[str] | None = None,
    exclude_any: Sequence[str] | None = None,
    target_any: Sequence[str] | None = None,
) -> bool:
    """Return True if title matches an include word and no exclude word (exclude wins)."""
    if not title or not isinstance(title, str):
        return False
    lowered = title.strip().lower()
    if not lowered:
        return False

    if is_target_category_phrase(lowered):
        return True

    if target_any is not None:
        target_phrases = [w.strip().lower() for w in target_any if w and w.strip()]
        if any(phrase in lowered for phrase in target_phrases):
            return True

    includes = DEFAULT_INCLUDE_ANY if include_any is None else include_any
    excludes = DEFAULT_EXCLUDE_ANY if exclude_any is None else exclude_any

    clean_excludes = [w.strip().lower() for w in excludes if w and w.strip()]
    if any(word in lowered for word in clean_excludes):
        return False

    clean_includes = [w.strip().lower() for w in includes if w and w.strip()]
    if not clean_includes:
        return False

    return any(word in lowered for word in clean_includes)
