"""Dry-run: silently add 5 native PyMuPDF sticky notes to a real AD2 brief.

Stands alone — no GUI app required, no Acrobat window ever launched. Copies a
source PDF to a scratch folder, runs the Stage [2/5] audit on it, writes the
Stage [4/5] sticky notes with PyMuPDF (:mod:`bpm_court_autoscan.include_exclude_process.acrobat_annotator`),
then reads the saved file back and asserts it contains **exactly 5** separate
``/Text`` sticky-note annotations on Page 1.

Usage (from the repo root):
    .venv\\Scripts\\python.exe tools\\dryrun_acrobat_note.py [path\\to\\file.pdf]

Without an argument it picks the first PDF found under
``BPMCourtAutoScan_Data\\collect``.
"""

from __future__ import annotations

import shutil
import sys
import tempfile
from pathlib import Path

# Make the repo root importable when run directly as a script
# (``python tools\\dryrun_acrobat_note.py`` has tools/ as sys.path[0]).
_REPO_ROOT = Path(__file__).resolve().parent.parent
if str(_REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(_REPO_ROOT))

from bpm_court_autoscan.include_exclude_process.acrobat_annotator import (  # noqa: E402
    annotate_pdf_comments,
    FIELD_LABELS,
)
from bpm_court_autoscan.include_exclude_process.pdf_audit import (  # noqa: E402
    classify_pdf_local,
)

import pymupdf  # noqa: E402


def _pick_pdf(arg: str | None) -> Path:
    if arg:
        p = Path(arg)
        if not p.is_file():
            raise SystemExit(f"PDF not found: {p}")
        return p
    # Default: first PDF under the collected data folder.
    root = _REPO_ROOT / "BPMCourtAutoScan_Data" / "Manual Collect Download"
    for candidate in sorted(root.rglob("*.pdf")):
        return candidate
    raise SystemExit(
        "No PDF found under BPMCourtAutoScan_Data\\Manual Collect Download - "
        "pass one explicitly:\n"
        "  .venv\\Scripts\\python.exe tools\\dryrun_acrobat_note.py path\\to\\file.pdf"
    )


def _count_sticky_notes(pdf_path: Path) -> int:
    """Read back Page 1 and count separate /Text sticky-note annotations."""
    doc = pymupdf.open(str(pdf_path))
    try:
        page = doc[0]
        count = 0
        # Materialise first: PyMuPDF's annots generator invalidates the current
        # annotation object when you read its fields, so an inline loop with
        # field access misses every entry. Collect into a list first.
        annotations = list(page.annots() or [])
        for annot in annotations:
            info = annot.info or {}
            if annot.type[0] == 0 and info.get("title") == "BPM Scanner":
                count += 1
        return count
    finally:
        doc.close()


def main() -> None:
    src = _pick_pdf(sys.argv[1] if len(sys.argv) > 1 else None)
    print(f"Source PDF: {src}")

    # Stage [2/5] audit on the ORIGINAL (read-only) to get the 5 BPM fields.
    audit = classify_pdf_local(src, court_mode="AUTO")
    print(f"Audited category: {audit['category']}")
    if audit["category"] != "INCLUDED":
        print("WARNING: this PDF is not INCLUDED — sticky notes are only written to INCLUDED files.")

    print("\n=== Exact 5 sticky notes ===")
    for comment in annotate_pdf_comments.__globals__["build_bpm_comments"](audit):
        print(f"  - {comment}")
    print("=== end ===\n")

    # Stage [4/5]: write silently to a COPY so the original is never touched.
    scratch = Path(tempfile.mkdtemp(prefix="sticky_dryrun_"))
    copy = scratch / src.name
    shutil.copy2(src, copy)
    print(f"Working copy: {copy}")

    summary = annotate_pdf_comments(copy, audit, log=lambda m, lvl="INFO": print(f"[{lvl}] {m}"))
    print(f"\nWrote {summary['count']} sticky notes (page {summary['page']})")

    # Read back and assert exactly 5 separate /Text sticky notes.
    actual = _count_sticky_notes(copy)
    print(f"Read-back: {actual} /Text sticky-note annotation(s) on Page 1")
    if actual != len(FIELD_LABELS):
        raise SystemExit(
            f"FAIL: expected {len(FIELD_LABELS)} separate sticky notes, found {actual} "
            f"on {copy}"
        )

    print("\nDRY RUN PASS: exactly 5 separate /Text sticky notes confirmed.")
    print(f"  Inspect: {copy}  (scratch folder left in place)")


if __name__ == "__main__":
    main()