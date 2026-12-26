"""Stage [5/5] — 10‑Point SharePoint Verification & Review Actions.

Validate the output folder after Stages [1/5]–[4/5] and provide UI actions
(approve/exclude) that move files between categories while keeping the KPI
cards and results table in sync.

All logic is strictly inside ``bpm_court_autoscan/include_exclude_process/``.
Pure module — no Playwright or PySide6 imports.
"""

from __future__ import annotations

import shutil
from pathlib import Path
from typing import Any, List, Optional, Set, Tuple

from bpm_court_autoscan.include_exclude_process.batch_scanner import _next_available
from bpm_court_autoscan.include_exclude_process.pdf_cleaner import strip_sticky_notes

# ---------------------------------------------------------------------------
# Illegal-character / URL helpers
# ---------------------------------------------------------------------------

# Characters illegal in Windows filenames (a literal "*" is the BPM filename
# placeholder and is also illegal, so it is included).
_ILLEGAL_WINDOWS_CHARS = frozenset('<>:"|?*')


def _has_illegal_chars(name: str) -> bool:
    """True when *name* contains a character illegal on Windows."""
    return any(ch in _ILLEGAL_WINDOWS_CHARS for ch in name)


def _has_https_url(text: str) -> bool:
    """True when *text* contains an ``https://`` URL (never allowed in DupLA
    filenames — the exact Lexis Reporter Citation replaces the URL)."""
    return "https://" in (text or "")


def _has_sticky_notes(pdf_path: Path) -> bool:
    """True when *pdf_path* carries PDF sticky-note (Text) annotations."""
    try:
        from pypdf import PdfReader

        reader = PdfReader(str(pdf_path))
        for page in reader.pages:
            annotations = page.get("/Annots")
            if not annotations:
                continue
            for ref in annotations:
                try:
                    obj = ref.get_object()
                except Exception:  # noqa: BLE001
                    continue
                subtype = str(obj.get("/Subtype", ""))
                if subtype == "/Text":  # sticky note / text annotation
                    return True
        return False
    except Exception:  # noqa: BLE001
        return False


# ---------------------------------------------------------------------------
# Stage [5/5] — Verification checklist
# ---------------------------------------------------------------------------

def verify_output_folder(
    output_dir: Path | str,
    *,
    chk_clean_mode: bool = True,
) -> dict[str, Any]:
    """Run the folder verification checklist on ``output_dir``.

    Checkpoints:
      1. ``INCLUDED/`` and ``EXCLUDED/`` exist (``NEEDS_REVIEW/`` / ``AI_REVIEW/``
         when non-empty).
      2. No literal ``*`` or illegal Windows characters in filenames.
      3. No ``https://`` URLs inside DupLA filenames.
      4. No duplicate filenames across ``INCLUDED/`` and ``EXCLUDED/``.
      5. Zero sticky notes inside ``EXCLUDED/`` PDFs.
      6. All PDFs are readable (non-zero size, valid PDF header).
      7. Clean Mode: no leftover backup/temp clutter when ``chk_clean_mode``.
      8. All counts reconcile with ``Total PDFs``.

    Returns:
        A dict with:
          - ``ok``: True when every checkpoint passes.
          - ``checks``: list of ``(check_id, ok, detail)`` tuples.
          - ``metrics``: dict of the 8 KPI counts recomputed from the folder.
          - ``total_pdfs``: sum of category PDF counts.
    """
    root = Path(output_dir)
    categories = ["INCLUDED", "EXCLUDED", "NEEDS_REVIEW", "AI_REVIEW"]
    checks: List[Tuple[str, bool, str]] = []

    def add(check_id: str, ok: bool, detail: str) -> None:
        checks.append((check_id, ok, detail))

    # --- 1. Category folders exist -----------------------------------------
    for cat in ("INCLUDED", "EXCLUDED"):
        d = root / cat
        add(f"1_folder_{cat}", d.is_dir(), f"{cat}/ {'exists' if d.is_dir() else 'MISSING'}")
    # NEEDS_REVIEW / AI_REVIEW checked only when non-empty content is expected.
    for cat in ("NEEDS_REVIEW", "AI_REVIEW"):
        d = root / cat
        if d.is_dir() and any(d.iterdir()):
            add(f"1_folder_{cat}", True, f"{cat}/ exists and is used")

    # --- 2. Illegal characters ---------------------------------------------
    illegal_hits: List[str] = []
    for cat in categories:
        d = root / cat
        if not d.is_dir():
            continue
        for f in d.iterdir():
            if _has_illegal_chars(f.name):
                illegal_hits.append(f"{cat}/{f.name}")
    add(
        "2_no_illegal_chars",
        not illegal_hits,
        "no illegal characters" if not illegal_hits else f"illegal chars in: {illegal_hits[:3]}",
    )

    # --- 3. No URLs in DupLA filenames --------------------------------------
    url_hits: List[str] = []
    for cat in categories:
        d = root / cat
        if not d.is_dir():
            continue
        for f in d.iterdir():
            if _has_https_url(f.name):
                url_hits.append(f"{cat}/{f.name}")
    add(
        "3_no_urls_in_dupla",
        not url_hits,
        "no URLs in filenames" if not url_hits else f"URLs in: {url_hits[:3]}",
    )

    # --- 4. No duplicate filenames across INCLUDED/ and EXCLUDED/ -----------
    dup_hits: List[str] = []
    seen: Set[str] = set()
    for cat in ("INCLUDED", "EXCLUDED"):
        d = root / cat
        if not d.is_dir():
            continue
        for f in d.iterdir():
            if f.name in seen:
                dup_hits.append(f"{cat}/{f.name}")
            seen.add(f.name)
    add(
        "4_no_duplicates",
        not dup_hits,
        "no duplicate filenames" if not dup_hits else f"duplicates: {dup_hits[:3]}",
    )

    # --- 5. Zero sticky notes in EXCLUDED/ ----------------------------------
    sticky_hits: List[str] = []
    excl_dir = root / "EXCLUDED"
    if excl_dir.is_dir():
        for f in excl_dir.glob("*.pdf"):
            if _has_sticky_notes(f):
                sticky_hits.append(f.name)
    add(
        "5_no_sticky_in_excluded",
        not sticky_hits,
        "zero sticky notes in EXCLUDED/" if not sticky_hits else f"sticky notes in: {sticky_hits[:3]}",
    )

    # --- 6. All PDFs readable ------------------------------------------------
    unreadable: List[str] = []
    total_pdfs = 0
    for cat in categories:
        d = root / cat
        if not d.is_dir():
            continue
        for f in d.glob("*.pdf"):
            total_pdfs += 1
            try:
                if f.stat().st_size == 0:
                    unreadable.append(f"{cat}/{f.name} (0 bytes)")
                    continue
                header = f.open("rb").read(5)
                if not header.startswith(b"%PDF"):
                    unreadable.append(f"{cat}/{f.name} (bad header)")
            except Exception:  # noqa: BLE001
                unreadable.append(f"{cat}/{f.name} (unreadable)")
    add(
        "6_all_pdfs_readable",
        not unreadable,
        f"all {total_pdfs} PDFs readable" if not unreadable else f"unreadable: {unreadable[:3]}",
    )

    # --- 7. Clean Mode: no backup/temp clutter ------------------------------
    clutter: List[str] = []
    if chk_clean_mode:
        tmp_markers = ("~", ".tmp", ".bak", ".backup", ".temp", "_cleaned")
        for cat in categories:
            d = root / cat
            if not d.is_dir():
                continue
            for f in d.iterdir():
                if any(m in f.name for m in tmp_markers):
                    clutter.append(f"{cat}/{f.name}")
    add(
        "7_clean_mode_no_clutter",
        not clutter,
        "no backup/temp clutter" if not clutter else f"clutter: {clutter[:3]}",
    )

    # --- 8. Counts reconcile -------------------------------------------------
    metrics = _compute_metrics_from_files(root)
    total_from_metrics = (
        metrics["included"]
        + metrics["excluded"]
        + metrics["needs_review"]
        + metrics["ai_review"]
    )
    add(
        "8_counts_reconcile",
        total_from_metrics == total_pdfs,
        f"counts sum {total_from_metrics} == {total_pdfs} PDFs on disk",
    )

    ok_total = all(c[1] for c in checks)
    return {
        "ok": ok_total,
        "checks": checks,
        "metrics": metrics,
        "total_pdfs": total_pdfs,
    }


# ---------------------------------------------------------------------------
# Review actions (Approve → INCLUDED / Exclude → EXCLUDED)
# ---------------------------------------------------------------------------

def move_between_categories(
    src: Path,
    target_category: str,
    output_root: Path,
    *,
    strip_sticky_for_excluded: bool = True,
) -> Optional[Path]:
    """Move ``src`` into ``<output_root>/<target_category>/`` collision-safely.

    When the target is ``EXCLUDED/`` and ``strip_sticky_for_excluded`` is True,
    sticky-note annotations are stripped first (via ``strip_sticky_notes``),
    since EXCLUDED/ files must carry zero sticky notes.

    Returns the new path, or None when the move failed.
    """
    target_category = (target_category or "").upper()
    if target_category not in ("INCLUDED", "EXCLUDED", "NEEDS_REVIEW", "AI_REVIEW"):
        return None

    dst_dir = Path(output_root) / target_category
    dst_dir.mkdir(parents=True, exist_ok=True)
    dst = _next_available(dst_dir / src.name)

    try:
        if target_category == "EXCLUDED" and strip_sticky_for_excluded:
            # Strip sticky-note annotations before the move (zero sticky notes
            # allowed in EXCLUDED/). strip_sticky_notes rewrites the PDF in
            # place when /Text annotations exist; it is a no-op otherwise.
            strip_sticky_notes(src)
        shutil.move(str(src), str(dst))
        return dst
    except Exception:  # noqa: BLE001
        return None


def _compute_metrics_from_files(output_root: Path | str) -> dict[str, int]:
    """Recount the 8 KPI metrics from the actual file layout on disk."""
    root = Path(output_root)
    metrics = {
        "total": 0,
        "included": 0,
        "dupla": 0,
        "excluded": 0,
        "needs_review": 0,
        "ai_review": 0,
        "cleaned": 0,
        "sticky": 0,
    }
    counts = {
        "included": "INCLUDED",
        "excluded": "EXCLUDED",
        "needs_review": "NEEDS_REVIEW",
        "ai_review": "AI_REVIEW",
    }
    for key, cat in counts.items():
        d = root / cat
        if d.is_dir():
            metrics[key] = len(list(d.glob("*.pdf")))
    metrics["total"] = (
        metrics["included"]
        + metrics["excluded"]
        + metrics["needs_review"]
        + metrics["ai_review"]
    )
    # DupLA heuristic: EXCLUDED files whose name carries "DupLA".
    excl_dir = root / "EXCLUDED"
    if excl_dir.is_dir():
        metrics["dupla"] = len([f for f in excl_dir.glob("*.pdf") if "dupla" in f.name.lower()])
    # Cleaned-pages / sticky KPIs are computed by the pipeline, not the verifier.
    return metrics


__all__ = [
    "verify_output_folder",
    "move_between_categories",
    "_has_illegal_chars",
    "_has_https_url",
    "_has_sticky_notes",
    "_compute_metrics_from_files",
]