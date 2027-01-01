import re

p = 'bpm_court_autoscan/courts/Ohio/county/darke_download.py'
with open(p, 'r', encoding='utf-8') as f:
    src = f.read()

# Find the _classify_target_document function and add pre-check
old = '''def _classify_target_document(
    doc_type_line: str, headline: str = ""
) -> str | None:
    """Classify a docket entry using the shared BPM classifier (core).

    Combines Document Type + Headline, delegates to core.bpm_classifier
    with the 'darke' court override for Darke-specific patterns.
    Returns the OHCoa naming-convention label, or None (SKIP).
    """
    # Combine headline and doc_type_line for classification.
    # Headline is more specific, so put it first.
    parts = []
    if headline and headline.strip():
        parts.append(headline.strip())
    if doc_type_line and doc_type_line.strip():
        parts.append(doc_type_line.strip())
    if not parts:
        return None

    combined = " | ".join(parts)

    # Fast path: use core classifier as yes/no gate.
    if not is_target_bpm(combined, court_key="darke"):
        return None

    # Get specific rule label for naming convention.
    category, rule_label, _ = classify_bpm_with_rule(combined, court_key="darke")
    if category != "briefs":
        # For non-briefs (pleadings, motions), return None to skip --
        # Darke only downloads briefs per naming convention.
        return None

    # Map core rule labels to Darke's OHCoa filename labels.
    label_map = {
        "AppellantBrief": "AppellantBrief",
        "AppelleeBrief": "AppelleeBrief",
        "AppellantReplyBrief": "AppellantReplyBrief",
        "AppelleeReplyBrief": "AppelleeReplyBrief",
        "MeritsBrief": "AppellantBrief",   # Merits brief = appellant brief
        "GenericBrief": "AppellantBrief",  # Default fallback
        "CrossAppellantBrief": "CrossAppellantBrief",
        "SupplementalBrief": "SupplementalBrief",
        "AmicusBrief": "AmicusBrief",
        "AndersBrief": "AndersBrief",
    }
    return label_map.get(rule_label, "AppellantBrief")'''

new = '''def _classify_target_document(
    doc_type_line: str, headline: str = ""
) -> str | None:
    """Classify a docket entry using the shared BPM classifier (core).

    Combines Document Type + Headline, delegates to core.bpm_classifier
    with the 'darke' court override for Darke-specific patterns.
    Returns the OHCoa naming-convention label, or None (SKIP).
    """
    # Combine headline and doc_type_line for classification.
    # Headline is more specific, so put it first.
    parts = []
    if headline and headline.strip():
        parts.append(headline.strip())
    if doc_type_line and doc_type_line.strip():
        parts.append(doc_type_line.strip())
    if not parts:
        return None

    combined = " | ".join(parts)

    # HARD PRE-CHECK: exclusions FIRST, before any brief matching.
    # This is a safety net in case core classifier priorities shift.
    # Match on the *start* of the entry (first ~2 lines / 200 chars)
    # to catch JOURNAL ENTRY, DECISION AND ENTRY, ORDER, etc. before
    # they can match "BRIEF OF ..." buried in body text.
    start_text = combined[:200].upper()
    exclusion_patterns = [
        r"^\s*JOURNAL\s+ENTRY\b",
        r"^\s*DECISION\s+(?:AND\s+)?ENTRY\b",
        r"^\s*JUDGMENT\s+ENTRY\b",
        r"^\s*FINAL\s+ENTRY\b",
        r"^\s*SHOW\s+CAUSE\b",
        r"^\s*ORDER(?:ED\s+THAT)?\b",
        r"\bEXTENSION\s+OF\s+TIME\b",
        r"\bADDITIONAL\s+TIME\b",
        r"^\s*MOTION\s+FOR\s+EXTENSION\b",
        r"^\s*AFFIDAVIT\b",
        r"^\s*OPINION\b",
        r"^\s*TRANSCRIPT\b",
        r"^\s*PRAECIPE\b",
        r"^\s*NOTIFICATION\b",
    ]
    for pat in exclusion_patterns:
        if re.search(pat, start_text, re.IGNORECASE):
            return None  # Skip immediately

    # Fast path: use core classifier as yes/no gate.
    if not is_target_bpm(combined, court_key="darke"):
        return None

    # Get specific rule label for naming convention.
    category, rule_label, _ = classify_bpm_with_rule(combined, court_key="darke")
    if category != "briefs":
        # For non-briefs (pleadings, motions), return None to skip --
        # Darke only downloads briefs per naming convention.
        return None

    # Map core rule labels to Darke's OHCoa filename labels.
    label_map = {
        "AppellantBrief": "AppellantBrief",
        "AppelleeBrief": "AppelleeBrief",
        "AppellantReplyBrief": "AppellantReplyBrief",
        "AppelleeReplyBrief": "AppelleeReplyBrief",
        "MeritsBrief": "AppellantBrief",   # Merits brief = appellant brief
        "GenericBrief": "AppellantBrief",  # Default fallback
        "CrossAppellantBrief": "CrossAppellantBrief",
        "SupplementalBrief": "SupplementalBrief",
        "AmicusBrief": "AmicusBrief",
        "AndersBrief": "AndersBrief",
    }
    return label_map.get(rule_label, "AppellantBrief")'''

if old in src:
    src = src.replace(old, new, 1)
    with open(p, 'w', encoding='utf-8', newline='') as f:
        f.write(src)
    print("Pre-check added to _classify_target_document")
else:
    print("OLD NOT FOUND")
    # Debug
    idx = src.find('_classify_target_document')
    if idx >= 0:
        print(src[idx:idx+200])