import re

p = 'bpm_court_autoscan/core/bpm_classifier.py'
with open(p, 'r', encoding='utf-8') as f:
    src = f.read()

# Find the function boundaries
start = src.find('def _normalize_text(raw: str) -> str:')
end = src.find('\n\ndef ', start)
if end == -1:
    end = src.find('\n\nclass ', start)
if end == -1:
    end = len(src)

# Build new function - use raw strings for backslashes
new_func = r'''def _normalize_text(raw: str) -> str:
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
'''

new_src = src[:start] + new_func + src[end:]

with open(p, 'w', encoding='utf-8', newline='') as f:
    f.write(new_src)

print("patched")