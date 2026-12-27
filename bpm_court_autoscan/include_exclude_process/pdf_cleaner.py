"""Stage [4/5] — PDF Cleaning (restricted appendix removal) + sticky hygiene.

For every PDF still marked ``INCLUDED`` after Stage ``[3/5]``:

  * Restricted Appendix Page Removal (when ``chk_delete_appendix`` is checked):
      - Scan appendix/exhibit pages and remove **only** pages containing
        restricted content: Westlaw printouts, medical/nurse/counseling records,
        SSN, Driver's License #, TIN, or Bank Account numbers.
      - **Retain** LexisNexis printouts, CVs, and depositions.
      - Track exact deleted page numbers (``Deleted pp. 14-16``) for column 3 of
        ``results_table`` and the ``Cleaned Pages`` KPI card.
      - When ``chk_clean_mode`` is unchecked, record deleted pages to a separate
        ``FOR_DELETION/`` manifest instead of overwriting the original.

Sticky notes are NOT created here. Stage [4/5] writes the five Page 1 sticky
notes (``INCLUDED/`` only) via PyMuPDF in
:mod:`acrobat_annotator`. This module only provides
``strip_sticky_notes`` for the EXCLUDED/ invariant: zero annotations on
EXCLUDED files.

Pure module — no Playwright, PySide6, or pypdf at module level (pypdf is
imported lazily inside the functions, per rule 10).
"""

from __future__ import annotations

import re
import shutil
from pathlib import Path
from typing import Any, List, Tuple

# ---------------------------------------------------------------------------
# Restricted-content detection
# ---------------------------------------------------------------------------

PROTECTED_FRONT_PAGES = 2

_RESTRICTED_TOKENS = (
    "medical record",
    "nurse's note",
    "nurses note",
    "counseling record",
    "social security",
    "driver's license",
    "driver license",
    "taxpayer identification",
    "bank account",
)

_RETAIN_TOKENS = (
    "lexis",       # LexisNexis printouts
    "lexisnexis",
    "deposition",
    "curriculum vitae",
    " c.v.",
    "resume",
)

_FILING_STAMP_RE = re.compile(
    r"\b(?:FILED|ENTERED|RECEIVED|STAMPED|E-?FILED|CLERK\s+OF\s+(?:THE\s+)?COURT)\b",
    re.IGNORECASE,
)
_INLINE_WL_CITE_RE = re.compile(r"\b\d{4}\s+WL\s+\d+\b", re.IGNORECASE)
_WESTLAW_PRINT_RE = re.compile(
    r"\b(?:WESTLAW\s+EDGE|THOMSON\s+REUTERS|KEYCITE)\b",
    re.IGNORECASE,
)

# SSN pattern: 123-45-6789
_SSN_RE = re.compile(r"\b\d{3}-\d{2}-\d{4}\b")
# Driver's license numbers vary by state; a conservative 7-12 digit run.
_DL_RE = re.compile(r"\b(?:DL|LIC)\s*#?\s*[:.]?\s*[A-Z0-9]{7,12}\b", re.IGNORECASE)
# TIN: 12-3456789 (EIN)
_TIN_RE = re.compile(r"\b\d{2}-\d{7}\b")


def _is_filing_stamp_page(text: str) -> bool:
    """Return True when a short page is primarily a clerk/filed-date stamp."""
    if not text:
        return False
    lines = [ln.strip() for ln in text.splitlines() if ln.strip()]
    if not lines or len(lines) > 6:
        return False
    joined = " ".join(lines)
    return bool(_FILING_STAMP_RE.search(joined)) and len(joined) < 240


def _is_westlaw_printout(text: str) -> bool:
    """Detect Westlaw printouts without flagging inline WL citations or Lexis."""
    if not text:
        return False
    up = text.upper()
    if "LEXIS" in up and "WESTLAW" not in up:
        return False
    if _WESTLAW_PRINT_RE.search(up):
        return True
    if "WESTLAW" in up and not _INLINE_WL_CITE_RE.search(up):
        return True
    return False


def _has_restricted_content(text: str) -> bool:
    """True when page text looks like a restricted appendix/exhibit page."""
    if not text or _is_filing_stamp_page(text):
        return False
    lowered = text.lower()
    if _is_westlaw_printout(text):
        return True
    if any(token in lowered for token in _RESTRICTED_TOKENS):
        return True
    if _SSN_RE.search(text) or _TIN_RE.search(text) or _DL_RE.search(text):
        return True
    return False


def _is_retained_content(text: str) -> bool:
    """True when page text looks like a retained LexisNexis / deposition / CV page."""
    if not text:
        return False
    lowered = text.lower()
    return any(token in lowered for token in _RETAIN_TOKENS)


# ---------------------------------------------------------------------------
# Appendix page removal
# ---------------------------------------------------------------------------

def remove_restricted_appendix_pages(
    pdf_path: Path,
    *,
    delete_appendix: bool = True,
    clean_mode: bool = True,
    output_root: Path | None = None,
) -> dict[str, Any]:
    """Remove restricted appendix pages from ``pdf_path``.

    Args:
        pdf_path: the INCLUDED PDF being cleaned.
        delete_appendix: UI checkbox; when False this is a no-op.
        clean_mode: UI checkbox; when True the cleaned PDF replaces the copy in
            place; when False the *originals are kept* and deleted pages are
            recorded in ``FOR_DELETION/manifest.txt`` instead.
        output_root: the ``<Batch>_PROCESSED`` root (for the FOR_DELETION manifest).

    Returns:
        A dict with:
          - ``cleaned_path``: path of the cleaned PDF (or the original path when
            nothing was removed / clean_mode recorded instead).
          - ``deleted_pages``: list of deleted page numbers (1-based).
          - ``deleted_range``: human string like ``"Deleted pp. 14-16"`` or ``""``.
          - ``manifest_path``: path of the FOR_DELETION manifest when written.
    """
    pdf_path = Path(pdf_path)
    result: dict[str, Any] = {
        "cleaned_path": str(pdf_path),
        "deleted_pages": [],
        "deleted_range": "",
        "manifest_path": None,
    }
    if not delete_appendix:
        return result

    try:
        from pypdf import PdfReader, PdfWriter
    except Exception:  # noqa: BLE001 - pypdf unavailable: skip cleaning
        return result

    try:
        reader = PdfReader(str(pdf_path))
    except Exception:  # noqa: BLE001
        return result

    deleted: List[int] = []
    writer = PdfWriter()
    for idx, page in enumerate(reader.pages, start=1):
        try:
            text = (page.extract_text() or "").strip()
        except Exception:  # noqa: BLE001
            text = ""
        # NEVER delete front-matter pages (1-2) or filing/date stamp pages.
        if (
            idx > PROTECTED_FRONT_PAGES
            and not _is_filing_stamp_page(text)
            and _has_restricted_content(text)
            and not _is_retained_content(text)
        ):
            deleted.append(idx)
            continue
        writer.add_page(page)

    if not deleted:
        return result  # nothing restricted found; original stays

    def _range_str(pages: List[int]) -> str:
        if not pages:
            return ""
        if len(pages) == 1:
            return f"Deleted p. {pages[0]}"
        spans: List[Tuple[int, int]] = []
        start = prev = pages[0]
        for p in pages[1:]:
            if p == prev + 1:
                prev = p
            else:
                spans.append((start, prev))
                start = prev = p
        spans.append((start, prev))
        if len(spans) == 1 and spans[0][0] == spans[0][1]:
            return f"Deleted p. {spans[0][0]}"
        parts = [f"{a}-{b}" if a != b else f"{a}" for a, b in spans]
        return f"Deleted pp. {', '.join(parts)}"

    result["deleted_pages"] = deleted
    result["deleted_range"] = _range_str(deleted)

    if clean_mode:
        tmp_path = pdf_path.with_name(f"{pdf_path.stem}.tmp.pdf")
        try:
            with open(tmp_path, "wb") as fh:
                writer.write(fh)
            tmp_path.replace(pdf_path)
            result["cleaned_path"] = str(pdf_path)
        except Exception:  # noqa: BLE001
            if tmp_path.exists():
                tmp_path.unlink(missing_ok=True)
            result["deleted_pages"] = []
            result["deleted_range"] = ""
            return result
    else:
        root = Path(output_root) if output_root is not None else pdf_path.parent
        manifest_dir = root / "FOR_DELETION"
        manifest_dir.mkdir(parents=True, exist_ok=True)
        manifest = manifest_dir / "manifest.txt"
        line = f"{pdf_path.name}\t{result['deleted_range']} (pages: {', '.join(map(str, deleted))})\n"
        try:
            with open(manifest, "a", encoding="utf-8") as fh:
                fh.write(line)
            result["manifest_path"] = str(manifest)
        except Exception:  # noqa: BLE001
            result["manifest_path"] = None

    return result


# ---------------------------------------------------------------------------
# Sticky-note hygiene (EXCLUDED invariant: zero annotations)
# ---------------------------------------------------------------------------

def strip_all_sticky_notes(pdf_path: Path) -> bool:
    """Remove ALL annotations (sticky notes) from pdf_path in place. Returns True if rewritten."""
    pdf_path = Path(pdf_path)
    try:
        import pymupdf
    except Exception:
        return False
    try:
        doc = pymupdf.open(str(pdf_path))
        changed = False
        for page in doc:
            annots = list(page.annots() or [])
            for a in annots:
                page.delete_annot(a)
                changed = True
        if changed:
            tmp = pdf_path.with_name(f"{pdf_path.stem}.tmp.pdf")
            doc.save(str(tmp), garbage=3, deflate=True)
            doc.close()
            tmp.replace(pdf_path)
            return True
        doc.close()
        return False
    except Exception:
        return False


def strip_sticky_notes(pdf_path: Path) -> bool:
    """Remove all sticky-note (/Text) annotations from *pdf_path* in place.

    Returns True when the file was rewritten, False when nothing changed.
    """
    pdf_path = Path(pdf_path)
    try:
        from pypdf import PdfReader, PdfWriter
        from pypdf.generic import ArrayObject, NameObject
    except Exception:  # noqa: BLE001
        return False

    try:
        reader = PdfReader(str(pdf_path))
        writer = PdfWriter()
        writer.append(reader)
        changed = False
        for page in writer.pages:
            annots = page.get("/Annots")
            if not annots:
                continue
            kept = []
            page_changed = False
            for ref in annots:
                try:
                    obj = ref.get_object()
                except Exception:  # noqa: BLE001
                    kept.append(ref)
                    continue
                if str(obj.get("/Subtype", "")) == "/Text":
                    page_changed = True
                    changed = True
                    continue
                kept.append(ref)
            if page_changed:
                page[NameObject("/Annots")] = ArrayObject(kept)
        if not changed:
            return False
        tmp = pdf_path.with_name(f"{pdf_path.stem}.tmp.pdf")
        with open(tmp, "wb") as fh:
            writer.write(fh)
        tmp.replace(pdf_path)
        return True
    except Exception:  # noqa: BLE001
        return False


def format_page_ranges(pages: list[int]) -> str:
    if not pages:
        return ""
    pages = sorted(set(pages))
    spans = []
    start = prev = pages[0]
    for p in pages[1:]:
        if p == prev + 1:
            prev = p
        else:
            spans.append((start, prev))
            start = prev = p
    spans.append((start, prev))
    parts = [f"{a}-{b}" if a != b else f"{a}" for a, b in spans]
    return ", ".join(parts)


def delete_pdf_pages_safe(src_pdf: Path, dst_pdf: Path, pages_1based: list[int]) -> int:
    try:
        import pymupdf as fitz
    except ImportError:
        import fitz  # type: ignore[no-redef]

    src = Path(src_pdf)
    dst = Path(dst_pdf)
    # NEVER delete front-matter pages (1-2).
    pages = sorted(set(p for p in pages_1based if p > PROTECTED_FRONT_PAGES))
    if not pages:
        shutil.copy2(str(src), str(dst))
        return 0
    doc = fitz.open(str(src))
    try:
        total = doc.page_count
        deleted_count = 0
        for p in sorted(pages, reverse=True):
            if (PROTECTED_FRONT_PAGES + 1) <= p <= total:
                doc.delete_page(p - 1)
                deleted_count += 1
        if doc.page_count == 0:
            doc.close()
            shutil.copy2(str(src), str(dst))
            return 0
        doc.save(str(dst), garbage=3, deflate=True)
    finally:
        try:
            doc.close()
        except Exception:
            pass
    return deleted_count


__all__ = [
    "remove_restricted_appendix_pages",
    "strip_sticky_notes",
    "strip_all_sticky_notes",
    "_has_restricted_content",
    "_is_retained_content",
    "format_page_ranges",
    "delete_pdf_pages_safe",
]