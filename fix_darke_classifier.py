import re

p = 'bpm_court_autoscan/courts/Ohio/county/darke_download.py'
with open(p, 'r', encoding='utf-8') as f:
    src = f.read()

# Find and replace the _classify_target_document function
# Search for the function definition and replace up to the next function
start = src.find('def _classify_target_document(')
if start == -1:
    print("Function not found")
else:
    # Find the next function definition (normalize_case_number)
    end = src.find('\ndef normalize_case_number', start)
    if end == -1:
        end = len(src)

    old_func = src[start:end]
    print(f"Found function, length: {len(old_func)}")
    print(repr(old_func[:200]))

new_func = '''def _classify_target_document(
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
    return label_map.get(rule_label, "AppellantBrief")


'''

if old_func in src:
    src = src[:start] + new_func + src[end:]
    with open(p, 'w', encoding='utf-8', newline='') as f:
        f.write(src)
    print("Replaced _classify_target_document")
else:
    print("OLD_FUNC NOT FOUND IN SRC")

# Also add the import if not present
if 'from bpm_court_autoscan.core.bpm_classifier import' not in src:
    # Add after the existing bpm_court_autoscan import
    old_import = '''from bpm_court_autoscan import darke_chrome_profile_dir, sanitize_folder_name
from bpm_court_autoscan.browser_session import CDPBrowserSession'''
    new_import = '''from bpm_court_autoscan import darke_chrome_profile_dir, sanitize_folder_name
from bpm_court_autoscan.browser_session import CDPBrowserSession
from bpm_court_autoscan.core.bpm_classifier import (
    classify_bpm_with_rule,
    is_target_bpm,
)'''
    if old_import in src:
        src = src.replace(old_import, new_import, 1)
        with open(p, 'w', encoding='utf-8', newline='') as f:
            f.write(src)
        print("Added import")
    else:
        print("Import anchor not found")