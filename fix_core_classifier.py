import re

p = 'bpm_court_autoscan/core/bpm_classifier.py'
with open(p, 'r', encoding='utf-8') as f:
    src = f.read()

# Fix the darke override patterns - need double backslashes for word boundaries
old = '''    "darke": (
        # MERITS BRIEF - Darke-specific brief type (matches "MERITS BRIEF OF ...",
        # "MERITS BRIEF" anywhere in title). Must beat GenericBrief (pri 27).
        _rule("briefs", "MeritsBrief", 26,
              r"\bMERITS\s+BRIEF\b"),
        # Additional Darke exclusions for administrative/court-action docs
        # that aren't covered by default rules.
        _rule("exclude", "AffidavitNonService", 55,
              r"\bAFFIDAVIT\s+(?:OF\s+)?(?!SERVICE\b)\w+"),
        _rule("exclude", "JournalEntry", 55,
              r"\bJOURNAL\s+ENTRY\b"),
        _rule("exclude", "FinalEntry", 55,
              r"\bFINAL\s+ENTRY\b"),
        _rule("exclude", "Notification", 55,
              r"\bNOTIFICATION\b"),
        _rule("exclude", "Praecipe", 55,
              r"\bPRAECIPE\b"),
        _rule("exclude", "Costs", 55,
              r"\bCOSTS?\b"),
    ),'''

new = '''    "darke": (
        # MERITS BRIEF - Darke-specific brief type (matches "MERITS BRIEF OF ...",
        # "MERITS BRIEF" anywhere in title). Must beat GenericBrief (pri 27).
        _rule("briefs", "MeritsBrief", 26,
              r"\\bMERITS\\s+BRIEF\\b"),
        # Additional Darke exclusions for administrative/court-action docs
        # that aren't covered by default rules.
        _rule("exclude", "AffidavitNonService", 55,
              r"\\bAFFIDAVIT\\s+(?:OF\\s+)?(?!SERVICE\\b)\\w+"),
        _rule("exclude", "JournalEntry", 55,
              r"\\bJOURNAL\\s+ENTRY\\b"),
        _rule("exclude", "FinalEntry", 55,
              r"\\bFINAL\\s+ENTRY\\b"),
        _rule("exclude", "Notification", 55,
              r"\\bNOTIFICATION\\b"),
        _rule("exclude", "Praecipe", 55,
              r"\\bPRAECIPE\\b"),
        _rule("exclude", "Costs", 55,
              r"\\bCOSTS?\\b"),
    ),'''

if old in src:
    src = src.replace(old, new, 1)
    with open(p, 'w', encoding='utf-8', newline='') as f:
        f.write(src)
    print("COURT_OVERRIDES patched with escaped backslashes")
else:
    print("OLD NOT FOUND")
    # Debug: find the darke section
    idx = src.find('"darke"')
    if idx >= 0:
        print(src[idx:idx+500])