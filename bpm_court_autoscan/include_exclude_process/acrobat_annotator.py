"""Silent native PDF sticky notes (PyMuPDF) for the 5 BPM fields.

Stage [4/5] adds **five separate** native Acrobat sticky-note comments to Page 1
of every ``INCLUDED/`` PDF, one per BPM field extracted in Stage [2/5]
(:mod:`pdf_audit`). The comments are written directly into the PDF's annotation
dictionary as standard ISO 32000 ``/Text`` annotations:

    Docket Number: <value or N/A>
    Court Name: <value or N/A>
    Party Names: <value or N/A>
    Document Title: <value or N/A>
    Document Date / Filed Date: <value or N/A>

``/Text`` is exactly the subtype Adobe Acrobat Reader renders as the classic
yellow sticky-note icon. The note text is editable/replyable in Acrobat's
Comments panel because it lives in the annotation's ``/Contents`` entry with a
pop-up, not as page content. No Acrobat Reader process is launched and no UI
automation of any kind is used.

Safety / integrity:
  * PyMuPDF is imported lazily (inside the public functions), so importing this
    module never pulls in a PDF library.
  * The PDF is saved to a temporary file next to the source and atomically
    replaced, so a crash mid-write cannot truncate an existing brief.
  * The writer keeps deflate compression; nothing is added to pages other than
    the five annotations (no page content is rewritten or reordered).
  * On re-runs, prior notes authored by ``BPM Scanner`` are removed first so
    repeated runs do not accumulate duplicates. Any other (operator-authored)
    annotation on the page is preserved.

Strict boundary: all logic lives in
``bpm_court_autoscan/include_exclude_process/``.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any, Callable

LogFn = Callable[[str, str], None]

#: Author stamped on every sticky note. Used to identify notes this tool owns
#: so re-runs stay idempotent without touching operator annotations.
AUTHOR = "BPM Scanner"

#: The exact five fields, in the order the notes are stacked on Page 1.
FIELD_LABELS: tuple[str, ...] = (
    "Docket Number",
    "Court Name",
    "Party Names",
    "Document Title",
    "Document Date / Filed Date",
)

#: Classic Acrobat yellow sticky-note colour (RGB, 0-1).
NOTE_STROKE: tuple[float, float, float] = (1.0, 0.85, 0.0)

#: Page-1 stacking geometry: icon sits just inside the top-right corner and
#: notes step down so the icons never overlap.
NOTE_OFFSET_X = 36
NOTE_BASE_Y = 36
NOTE_STEP_Y = 28

#: Standard ``/Text`` annotation subtype enum value (PyMuPDF / MuPDF uses 0).
#: ``annot.type`` returns ``(0, "Text")`` — compare against ``type[0]`` or
#: ``type[1] == "Text"``, never the string ``"/Text"``.
ANNOT_TEXT_SUBTYPE = 0

#: Temporary file suffix used for the atomic save.
_TMP_SUFFIX = ".tmp.pdf"


# ---------------------------------------------------------------------------
# The exact 5-field comments
# ---------------------------------------------------------------------------


def _field_value(audit_result: dict[str, Any], key_path: tuple[str, ...]) -> Any:
    """Read a field from the audit dict, supporting nested ``fields`` lookups."""
    node: Any = audit_result
    for key in key_path:
        if not isinstance(node, dict):
            return None
        node = node.get(key)
    return node


def _resolve_field(
    audit_result: dict[str, Any],
    flat: tuple[str, ...],
    nested: tuple[str, ...] | None,
) -> str:
    """Return a cleaned field string, or ``"N/A"`` when absent/empty."""
    value: Any = _field_value(audit_result, flat)
    if (value is None or not str(value).strip()) and nested is not None:
        value = _field_value(audit_result, nested)
    text = str(value).strip() if value is not None and str(value).strip() else "N/A"
    return text


def build_bpm_comments(audit_result: dict[str, Any]) -> list[str]:
    """Return the exact five sticky-note strings for a Stage [2/5] audit dict.

    One string per field, in this order:

        1. ``Docket Number: <value or N/A>``
        2. ``Court Name: <value or N/A>``
        3. ``Party Names: <value or N/A>``
        4. ``Document Title: <value or N/A>``
        5. ``Document Date / Filed Date: <value or N/A>``

    Values are read from the flat keys first (``docket``/``court``/``date``)
    and then from ``audit_result["fields"]`` (``parties``/``title``). Missing
    or blank values render as ``N/A``. Nothing else is ever appended.
    """
    if not isinstance(audit_result, dict):
        raise TypeError("audit_result must be a dict")

    entries: tuple[tuple[str, tuple[str, ...], tuple[str, ...] | None], ...] = (
        ("Docket Number", ("docket",), None),
        ("Court Name", ("court",), None),
        ("Party Names", ("parties",), ("fields", "parties")),
        ("Document Title", ("title",), ("fields", "title")),
        ("Document Date / Filed Date", ("date",), ("fields", "date")),
    )

    comments: list[str] = []
    for label, flat, nested in entries:
        value = _resolve_field(audit_result, flat, nested)
        comments.append(f"{label}: {value}")
    return comments


# ---------------------------------------------------------------------------
# Public annotation helper
# ---------------------------------------------------------------------------


def _fitz() -> Any:
    """Import PyMuPDF lazily (module stays import-light and mock-free)."""
    import pymupdf

    return pymupdf


def _save_atomically(doc: Any, pdf_path: Path) -> None:
    """Save *doc* to a temp file beside *pdf_path* and atomically replace it.

    The document handle is closed before the replace: on Windows a file with an
    open handle cannot be replaced (WinError 5), so the close must come first.
    """
    tmp_path = pdf_path.with_suffix(_TMP_SUFFIX)
    doc.save(str(tmp_path), garbage=3, deflate=True)
    doc.close()
    tmp_path.replace(pdf_path)


def annotate_pdf_comments(
    pdf_path: Path | str,
    audit_result: dict[str, Any],
    *,
    log: LogFn | None = None,
) -> dict[str, Any]:
    """Add exactly five separate sticky-note annotations to Page 1 of *pdf_path*.

    Opens the PDF silently with PyMuPDF (``fitz.open`` — no GUI, no Acrobat),
    targets page index 0, and places one ``/Text`` sticky note per BPM field,
    stacked along the top-right margin (``x = rect.width - 36``,
    ``y = 36 + i * 28``) so the icons never overlap. Each note gets the classic
    yellow ``stroke=(1, 0.85, 0)``, author ``BPM Scanner``, and is updated
    before the file is written.

    Args:
        pdf_path: the INCLUDED PDF to annotate. Must exist and be a PDF.
        audit_result: the Stage [2/5] audit dict (``classify_pdf_local`` output
            or an equivalent dict with ``docket``/``court``/``date``/``fields``).
        log: optional ``log(msg, level)``.

    Returns:
        A summary dict::

            {
              "path": str(pdf_path),
              "count": 5,
              "page": 1,
              "comments": ["Docket Number: ...", ...],  # the exact 5 strings
              "previous_notes_removed": int,
            }

    Raises:
        FileNotFoundError: when the PDF does not exist.
        RuntimeError: when the file is not a readable PDF or cannot be saved.
    """
    lg = log or (lambda msg, level="INFO": None)

    pdf = Path(pdf_path)
    if not pdf.is_file():
        raise FileNotFoundError(f"PDF not found: {pdf}")

    fitz = _fitz()
    comments = build_bpm_comments(audit_result)
    if len(comments) != len(FIELD_LABELS):
        # build_bpm_comments is fixed at 5; guard against future edits that
        # silently change the count.
        raise RuntimeError(f"expected {len(FIELD_LABELS)} comments, got {len(comments)}")

    # Open a copy-on-write handle; the source file is only touched on success.
    doc = fitz.open(str(pdf))
    try:
        if doc.page_count == 0:
            raise RuntimeError(f"PDF has no pages: {pdf}")

        page = doc[0]
        rect = page.rect

        # Idempotency: drop only notes this tool authored (AUTHOR title).
        # Operator annotations (including any other sticky notes) are kept.
        previous = 0
        annots = list(page.annots() or [])
        for annot in annots:
            try:
                if annot.type[0] == ANNOT_TEXT_SUBTYPE and (annot.info or {}).get("title") == AUTHOR:
                    page.delete_annot(annot)
                    previous += 1
            except Exception:  # noqa: BLE001 - a single bad annot must not abort
                lg(f"annotator: skipped unreadable annotation", "WARNING")

        # Place the five notes top-right, stacked and non-overlapping.
        for index, text in enumerate(comments):
            point = fitz.Point(rect.width - NOTE_OFFSET_X, NOTE_BASE_Y + index * NOTE_STEP_Y)
            annot = page.add_text_annot(point, text)
            try:
                annot.set_colors(stroke=NOTE_STROKE)
            except Exception:  # noqa: BLE001 - colour is cosmetic; text is essential
                lg(f"annotator: could not set colour on note {index + 1}", "WARNING")
            try:
                annot.set_info(title=AUTHOR, subject="BPM stage [4/5] sticky note")
            except Exception:  # noqa: BLE001
                lg(f"annotator: could not set title on note {index + 1}", "WARNING")
            # PyMuPDF leaves /F=28 (NoView) on text annotations by default, which
            # hides the sticky icon in Acrobat until the operator opens the panel.
            # Clear the flags so the yellow icon is visible on Page 1 as-is.
            try:
                annot.set_flags(0)
            except Exception:  # noqa: BLE001 - flags are cosmetic
                lg(f"annotator: could not set flags on note {index + 1}", "WARNING")
            annot.update()

        _save_atomically(doc, pdf)
        lg(f"annotator: added {len(comments)} sticky notes to {pdf.name} (page 1)", "INFO")
    finally:
        # _save_atomically closes the handle before the atomic replace (Windows
        # cannot replace a file with an open handle), so only close when a save
        # path was not reached.
        if not doc.is_closed:
            doc.close()

    return {
        "path": str(pdf),
        "count": len(comments),
        "page": 1,
        "comments": comments,
        "previous_notes_removed": previous,
    }


__all__ = [
    "AUTHOR",
    "FIELD_LABELS",
    "build_bpm_comments",
    "annotate_pdf_comments",
]