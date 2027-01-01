import re

p = 'bpm_court_autoscan/core/bpm_classifier.py'
with open(p, 'r', encoding='utf-8') as f:
    src = f.read()

# Fix the ExtensionOfTime and AdditionalTime patterns - make them start-anchored
# or remove them since MotionForExtension already covers the motion case
old = '''        _rule("exclude", "ExtensionOfTime", 11,
              r"\\bEXTENSION\\s+OF\\s+TIME\\b"),
        _rule("exclude", "AdditionalTime", 11,
              r"\\bADDITIONAL\\s+TIME\\b"),
        _rule("exclude", "MotionForExtension", 12,
              r"^\\s*MOTION\\s+FOR\\s+EXTENSION\\b"),'''

new = '''        # "EXTENSION OF TIME" and "ADDITIONAL TIME" as standalone entry prefixes
        # (not buried in brief body text). Must be start-anchored to avoid
        # false positives on briefs mentioning extension deadlines.
        _rule("exclude", "ExtensionOfTime", 11,
              r"^\\s*EXTENSION\\s+OF\\s+TIME\\b"),
        _rule("exclude", "AdditionalTime", 11,
              r"^\\s*ADDITIONAL\\s+TIME\\b"),
        _rule("exclude", "MotionForExtension", 12,
              r"^\\s*MOTION\\s+FOR\\s+EXTENSION\\b"),'''

if old in src:
    src = src.replace(old, new, 1)
    with open(p, 'w', encoding='utf-8', newline='') as f:
        f.write(src)
    print("Extension patterns fixed to start-anchored")
else:
    print("OLD NOT FOUND")