import re

p = 'bpm_court_autoscan/core/bpm_classifier.py'
with open(p, 'r', encoding='utf-8') as f:
    src = f.read()

# Find and replace the darke override with high-priority exclusions
old = '''    "darke": (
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

new = '''    "darke": (
        # HIGH-PRIORITY EXCLUSIONS (priority 5-9): run BEFORE any brief rule
        # These catch court/administrative entries that mention "brief" in body text.
        _rule("exclude", "JournalEntry", 5,
              r"^\\s*JOURNAL\\s+ENTRY\\b"),
        _rule("exclude", "DecisionEntry", 6,
              r"^\\s*DECISION\\s+(?:AND\\s+)?ENTRY\\b"),
        _rule("exclude", "JudgmentEntry", 7,
              r"^\\s*JUDGMENT\\s+ENTRY\\b"),
        _rule("exclude", "FinalEntry", 8,
              r"^\\s*FINAL\\s+ENTRY\\b"),
        _rule("exclude", "ShowCause", 9,
              r"^\\s*SHOW\\s+CAUSE\\b"),
        _rule("exclude", "OrderOrOrdered", 10,
              r"^\\s*ORDER(?:ED\\s+THAT)?\\b"),
        _rule("exclude", "ExtensionOfTime", 11,
              r"\\bEXTENSION\\s+OF\\s+TIME\\b"),
        _rule("exclude", "AdditionalTime", 11,
              r"\\bADDITIONAL\\s+TIME\\b"),
        _rule("exclude", "MotionForExtension", 12,
              r"^\\s*MOTION\\s+FOR\\s+EXTENSION\\b"),
        _rule("exclude", "Affidavit", 13,
              r"^\\s*AFFIDAVIT\\b"),
        _rule("exclude", "Opinion", 14,
              r"^\\s*OPINION\\b"),
        _rule("exclude", "Transcript", 15,
              r"^\\s*TRANSCRIPT\\b"),
        _rule("exclude", "Praecipe", 16,
              r"^\\s*PRAECIPE\\b"),
        _rule("exclude", "Notification", 17,
              r"^\\s*NOTIFICATION\\b"),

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
        # that aren't caught by the high-priority patterns above.
        _rule("exclude", "AffidavitNonService", 55,
              r"\\bAFFIDAVIT\\s+(?:OF\\s+)?(?!SERVICE\\b)\\w+"),
        _rule("exclude", "JournalEntryGeneric", 55,
              r"\\bJOURNAL\\s+ENTRY\\b"),
        _rule("exclude", "FinalEntryGeneric", 55,
              r"\\bFINAL\\s+ENTRY\\b"),
        _rule("exclude", "NotificationGeneric", 55,
              r"\\bNOTIFICATION\\b"),
        _rule("exclude", "PraecipeGeneric", 55,
              r"\\bPRAECIPE\\b"),
        _rule("exclude", "Costs", 55,
              r"\\bCOSTS?\\b"),
    ),'''

if old in src:
    src = src.replace(old, new, 1)
    with open(p, 'w', encoding='utf-8', newline='') as f:
        f.write(src)
    print("Darke override patched with high-priority exclusions")
else:
    print("OLD NOT FOUND")
    idx = src.find('"darke"')
    if idx >= 0:
        print(src[idx:idx+100])