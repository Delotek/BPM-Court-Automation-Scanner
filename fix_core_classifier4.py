import re

p = 'bpm_court_autoscan/core/bpm_classifier.py'
with open(p, 'r', encoding='utf-8') as f:
    src = f.read()

# Fix darke override - give specific reply brief patterns higher priority than generic ReplyBrief (20)
old = '''    "darke": (
        # MERITS BRIEF - Darke-specific brief type (matches "MERITS BRIEF OF ...",
        # "MERITS BRIEF" anywhere in title). Must beat GenericBrief (pri 27).
        _rule("briefs", "MeritsBrief", 26,
              r"\\bMERITS\\s+BRIEF\\b"),
        # "BRIEF OF ... APPELLANT/APPELLEE" format (Darke-specific)
        # Must beat GenericBrief (pri 27) and AppellantBrief/AppelleeBrief (pri 22/23).
        _rule("briefs", "AppellantBrief", 21,
              r"\\bBRIEF\\s+OF\\b.*\\b(?:APPELLANTS?|DEFENDANT[-\\s]?APPELLANTS?)\\b"),
        _rule("briefs", "AppelleeBrief", 21,
              r"\\bBRIEF\\s+OF\\b.*\\b(?:APPELLEES?|RESPONDENTS?|PLAINTIFFS?[-\\s]?APPELLEES?)\\b"),
        _rule("briefs", "AppellantReplyBrief", 21,
              r"\\bREPLY\\s+BRIEF\\s+OF\\b.*\\b(?:APPELLANTS?|DEFENDANT[-\\s]?APPELLANTS?)\\b"),
        _rule("briefs", "AppelleeReplyBrief", 21,
              r"\\bREPLY\\s+BRIEF\\s+OF\\b.*\\b(?:APPELLEES?|RESPONDENTS?|PLAINTIFFS?[-\\s]?APPELLEES?)\\b"),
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

new = '''    "darke": (
        # MERITS BRIEF - Darke-specific brief type (matches "MERITS BRIEF OF ...",
        # "MERITS BRIEF" anywhere in title). Must beat GenericBrief (pri 27).
        _rule("briefs", "MeritsBrief", 26,
              r"\\bMERITS\\s+BRIEF\\b"),
        # "BRIEF OF ... APPELLANT/APPELLEE" format (Darke-specific)
        # Priority 19: beats generic ReplyBrief (20) and Appellant/AppelleeBrief (22/23).
        _rule("briefs", "AppellantReplyBrief", 19,
              r"\\bREPLY\\s+BRIEF\\b.*\\b(?:APPELLANTS?|DEFENDANT[-\\s]?APPELLANTS?)\\b"),
        _rule("briefs", "AppelleeReplyBrief", 19,
              r"\\bREPLY\\s+BRIEF\\b.*\\b(?:APPELLEES?|RESPONDENTS?|PLAINTIFFS?[-\\s]?APPELLEES?)\\b"),
        _rule("briefs", "AppellantBrief", 21,
              r"\\bBRIEF\\s+OF\\b.*\\b(?:APPELLANTS?|DEFENDANT[-\\s]?APPELLANTS?)\\b"),
        _rule("briefs", "AppelleeBrief", 21,
              r"\\bBRIEF\\s+OF\\b.*\\b(?:APPELLEES?|RESPONDENTS?|PLAINTIFFS?[-\\s]?APPELLEES?)\\b"),
        # Also catch "REPLY BRIEF OF APPELLANT" without "OF" after BRIEF
        _rule("briefs", "AppellantReplyBrief", 19,
              r"\\bREPLY\\s+BRIEF\\b.*\\bAPPELLANT\\b"),
        _rule("briefs", "AppelleeReplyBrief", 19,
              r"\\bREPLY\\s+BRIEF\\b.*\\b(?:APPELLEE|RESPONDENT)\\b"),
        # Tolerate typo "APPLLEE" -> "APPELLEE" (Darke data quality)
        _rule("briefs", "AppelleeBrief", 21,
              r"\\bBRIEF\\s+OF\\b.*\\bPLAINTIFFS?[-\\s]?APPLLEE\\b"),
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
    print("Darke override patched with fixed priorities")
else:
    print("OLD NOT FOUND")
    idx = src.find('"darke"')
    if idx >= 0:
        print(src[idx:idx+1000])