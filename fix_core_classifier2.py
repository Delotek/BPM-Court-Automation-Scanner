import re

p = 'bpm_court_autoscan/core/bpm_classifier.py'
with open(p, 'r', encoding='utf-8') as f:
    src = f.read()

# Add new function after classify_bpm to return rule label
old = '''    return ("unknown", "Unknown")


def is_target_bpm('''

new = '''    return ("unknown", "Unknown")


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


def is_target_bpm('''

if old in src:
    src = src.replace(old, new, 1)
    with open(p, 'w', encoding='utf-8', newline='') as f:
        f.write(src)
    print("Added classify_bpm_with_rule")
else:
    print("OLD NOT FOUND")