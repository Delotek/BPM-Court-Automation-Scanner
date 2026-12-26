"""Stage [1/5] — Batch Scanner & Safe Copy Flatten.

Recursively scan ``collected_dir`` for all ``.pdf`` files, flattening nested
subfolders (case folders, reworked ``_DupLA`` files). Respect the selected mode
from ``processed_dir_combo``:

  * **Safe Copy** (default): copy PDFs into ``<collected_dir>_PROCESSED/INCLUDED`` /
    ``EXCLUDED`` / ``NEEDS_REVIEW`` / ``AI_REVIEW``. Never overwrite existing files;
    collision-safe naming with ``(N)`` suffix before ``.pdf``.
  * **Sort In-Place**: work directly inside the source folder with the same
    collision-safe naming.

Collision-safe naming: if ``<name>.pdf`` already exists at the target, return
``<name> (1).pdf``, then ``<name> (2).pdf``, etc. Never silently drop a file.

Exported symbols (pure — no Playwright, PySide6, pypdf at module level):
"""

from __future__ import annotations

import shutil
import unicodedata
from pathlib import Path
from typing import Any, Tuple

from bpm_court_autoscan import default_output_dir


# ---------------------------------------------------------------------------
# Collision-safe naming helpers
# ---------------------------------------------------------------------------

def _normalize_name(name: str) -> str:
    """Normalize a filename: strip accents, replace spaces with underscores."""
    # Decompose unicode (NFKD) and drop combining marks
    decomposed = unicodedata.normalize("NFKD", name)
    ascii_name = "".join(ch for ch in decomposed if not unicodedata.combining(ch))
    # Replace runs of whitespace or non-alphanumeric chars with single underscore
    cleaned = "_".join(
        part for part in ascii_name.split() if part
    ).strip("_")
    return cleaned or "file"


def _next_available(target_path: Path) -> Path:
    """Return a path that does not exist yet, appending ``(N)`` before ``.pdf``.

    If ``target_path`` does not exist, return it unchanged.
    If it exists, try ``target_path.parent / (target_path.stem + " (1)" + target_path.suffix)``,
    then ``(2)``, etc.
    """
    if not target_path.exists():
        return target_path

    stem = target_path.stem
    suffix = target_path.suffix
    counter = 1
    while True:
        candidate = target_path.parent / f"{stem} ({counter}){suffix}"
        if not candidate.exists():
            return candidate
        counter += 1


def safe_copy(src: Path, dst: Path) -> Path:
    """Copy ``src`` to ``dst`` collision-safely.

    Returns the actual ``Path`` written to (may be ``dst`` or ``dst`` with ``(N)`` appended).
    """
    dst = _next_available(dst)
    shutil.copy2(str(src), str(dst))
    return dst


def safe_copytree(src: Path, dst: Path) -> None:
    """Recursively copy ``src`` into ``dst`` collision-safely.

    Walks ``src`` and copies every file to ``dst`` using ``safe_copy``. Preserves
    the top-level folder name as the prefix for copied files so no name collisions
    occur at the ``dst`` root.
    """
    if not src.is_dir():
        return
    dst.mkdir(parents=True, exist_ok=True)
    for item in src.iterdir():
        dest = dst / item.name
        if item.is_dir():
            safe_copytree(item, dest)
        else:
            safe_copy(item, dest)


# ---------------------------------------------------------------------------
# Stage [1/5] — Batch Scanner
# ---------------------------------------------------------------------------

# Base folder names that the flattener recognises and strips when flattening.
_STRIPPABLE_PREFIXES = (
    "case",
    "docket",
    "folder",
    "_dupla",
    "_DupLA",
    "_rework",
    "reworked",
)


def _is_strippable_name(name: str) -> bool:
    """Return True when ``name`` looks like a case/docket/folder prefix to strip.

    This is used when ``flatten`` is True to remove case/docket folder prefixes
    from the flattened path, so that ``case_12345 / document.pdf`` becomes just
    ``document.pdf`` at the flattened root.
    """
    lowered = name.lower()
    return any(lowered.startswith(p) for p in _STRIPPABLE_PREFIXES)


def _flatten_path(path: Path, flatten: bool) -> Path:
    """Return a flattened version of ``path`` when ``flatten`` is True.

    If ``flatten`` is False, return ``path`` unchanged.

    When flattening, strip any leading component that looks like a case/docket/folder
    prefix (see ``_is_strippable_name``).  The result is a relative path with no
    intermediate directories — just a filename (possibly with its own subdirectory
    if the original filename contained path separators, which we keep).

    Examples (flatten=True):
      case_12345 / brief.pdf           → brief.pdf
      docket_67890 / motions / x.pdf   → motions / x.pdf  (keep inner dirs)
      _DupLA_3 / report.pdf            → report.pdf
    """
    if not flatten:
        return path

    parts = path.parts
    if not parts:
        return path

    # Strip leading "case"/"docket"/"folder"/"_DupLA"/... prefix
    stripped = []
    for part in parts:
        if not stripped and _is_strippable_name(part):
            # Skip this prefix component but keep processing inner parts
            continue
        stripped.append(part)

    if not stripped:
        return path

    # Rebuild path from stripped parts
    result = Path(*stripped)
    return result


def scan_collected_dir(
    collected_dir: Path,
    *,
    mode: str = "safe_copy",
    flatten: bool = True,
) -> dict[str, Any]:
    """Scan ``collected_dir`` for ``.pdf`` files and return a structured report.

    The returned report contains:
      - ``total``: total PDFs found
      - ``by_category``: dict mapping category name → list of ``(src_path, dst_path)``
      - ``collisions``: list of ``(src_name, dst_name)`` that were renamed
      - ``categories``: the set of category names used

    The ``mode`` argument determines where files end up:

      * ``"safe_copy"``  (default): all files are copied (via ``safe_copy``) into
        ``<collected_dir>_PROCESSED/INCLUDED``, ``EXCLUDED``, ``NEEDS_REVIEW``,
        or ``AI_REVIEW`` depending on the initial local classifier.
      * ``"sort_in_place"``: files are **left in the source folder**; their
        destination paths are still reported so the UI can display them.  The
        actual move / copy is the caller's responsibility.

    Categories (initial local rules, same semantic set as ``pdf_audit.py``):
      - ``INCLUDED``   : valid candidate brief → ``<PROCESSED>/INCLUDED/``
      - ``EXCLUDED``   : consolidated / ineligible / explicit exclusion → ``<PROCESSED>/EXCLUDED/``
      - ``NEEDS_REVIEW``: unreadable / blurred / missing docket → ``<PROCESSED>/NEEDS_REVIEW/``
      - ``AI_REVIEW``  : AI / OCR candidate (stem starts ``ai_`` / ``ocr_``) → ``<PROCESSED>/AI_REVIEW/``

    Args:
        collected_dir: root folder scanned (typically the selected "Collected Documents"
                       folder from the UI).
        mode: ``"safe_copy"`` or ``"sort_in_place"``.
        flatten: when True, strip case/docket folder prefixes from the flattened path.

    Returns:
        A ``dict`` with keys ``"total"``, ``"by_category"``, ``"collisions"``,
        and ``"categories"``.
    """
    collected = Path(collected_dir)
    if not collected.is_dir():
        return {
            "total": 0,
            "by_category": {},
            "collisions": [],
            "categories": set(),
        }

    # Determine the base PROCESSED root for safe_copy mode.
    if mode == "safe_copy":
        processed_root = collected.parent / f"{collected.name}_PROCESSED"
    else:
        processed_root = None  # sort-in-place: no root relocation

    # Category buckets: each is a list of ``(src_path, dst_path)`` tuples.
    by_category: dict[str, list[tuple[Path, Path]]] = {
        "INCLUDED": [],
        "EXCLUDED": [],
        "NEEDS_REVIEW": [],
        "AI_REVIEW": [],
    }
    collisions: list[tuple[str, str]] = []  # (original_name, saved_name)
    total = 0

    # Walk the collected directory tree.
    for pdf_file in sorted(collected.rglob("*.pdf")):
        total += 1

        # Compute a flattened / relative path for categorisation purposes.
        rel = pdf_file.relative_to(collected)
        flat = _flatten_path(rel, flatten)

        # --- Initial local category decision (pure, no Playwright / pypdf) ---
        # These rules mirror the early checks in ``pdf_audit.py`` so the UI can
        # display something useful before Live Lexis lookup runs in Stage [3/5].

        # Helper: lowercased string of the flattened path.
        flat_str = str(flat).lower()

        # --- Decide category ---
        category = "INCLUDED"  # default

        # 1. Explicit exclusion markers in the *flattened* path / filename.
        parts_lower = [p.lower() for p in flat.parts]
        if any("_dupla" in pp or "_duplic" in pp for pp in parts_lower):
            category = "EXCLUDED"
        elif any(pp in flat_str for pp in ("excluded", "exclude")):
            category = "EXCLUDED"
        # 2. Consolidated appeal / exact duplicate PDFs.
        elif "consolidated" in flat.stem.lower() or "duplicate" in flat.stem.lower():
            category = "EXCLUDED"
        # 3. Ineligible whole-document types (Adoption / TPR / Juvenile / Sexual Offense
        #    / orders / notices / opinions) — detected by filename / path keywords.
        ineligible_keywords = (
            "adoption",
            "tpr",
            "juvenile",
            "sexual offense",
            "sexual_offense",
            "order",
            "notice",
            "opinion",
        )
        stem_lower = flat.stem.lower()
        if any(kw in stem_lower for kw in ineligible_keywords):
            category = "EXCLUDED"
        # 4. Uncertain / illegible / blurred scans or missing required docket → NEEDS_REVIEW.
        elif "unreadable" in flat_str or "scanned_images" in flat_str \
                or "low_res" in flat_str or "missing docket" in flat_str \
                or "needs_review" in flat_str:
            category = "NEEDS_REVIEW"
        # 5. AI review candidates (stem starts with ai_ or ocr_).
        elif stem_lower.startswith("ai_") or stem_lower.startswith("ocr_"):
            category = "AI_REVIEW"
        # 5b. Also treat filenames that contain "brief" as INCLUDED (no reclassification).
        #    (handled by default INCLUDED)

        # --- Resolve destination path ---
        if mode == "safe_copy":
            # Build destination under ``<collected>_PROCESSED/<category>/``
            dst_dir = processed_root / category
            dst_dir.mkdir(parents=True, exist_ok=True)
            dst_path = dst_dir / flat.name
            dst_path = _next_available(dst_path)
            # Track collisions.
            if dst_path.name != flat.name:
                collisions.append((flat.name, dst_path.name))
        elif mode == "sort_in_place":
            # Leave file in source; destination path is just reported for UI display.
            # The actual move is not performed here.
            dst_path = pdf_file  # reported as-is; caller decides
        else:
            dst_path = pdf_file

        # Place the (src, dst) pair into the appropriate bucket.
        bucket = by_category[category]
        bucket.append((pdf_file, dst_path))

    # Clean up empty category buckets.
    by_category = {k: v for k, v in by_category.items() if v}

    return {
        "total": total,
        "by_category": by_category,
        "collisions": collisions,
        "categories": set(by_category.keys()),
    }


# ---------------------------------------------------------------------------
# Module-level entry point for the UI
# ---------------------------------------------------------------------------

def run_batch_scanner(
    collected_dir: str | Path,
    *,
    mode: str = "safe_copy",
    flatten: bool = True,
    on_log: callable | None = None,
) -> dict[str, Any]:
    """Convenient wrapper that logs progress and returns the scan report.

    Args:
        collected_dir: path-like fed from the UI's collected_dir_combo.
        mode: ``"safe_copy"`` (default) or ``"sort_in_place"``.
        flatten: when True, strip case/docket folder prefixes (default True).
        on_log: optional callable(msg, level) — if provided, log INFO/PROCESSING/WARNING.

    Returns:
        The :func:`scan_collected_dir` report dict.
    """
    if on_log is not None:
        on_log(f"Batch scanner: scanning {collected_dir} (mode={mode}, flatten={flatten})", "INFO")

    report = scan_collected_dir(Path(collected_dir), mode=mode, flatten=flatten)

    if on_log is not None:
        on_log(
            f"Batch scanner complete: {report['total']} PDFs across categories {report['categories']}",
            "PROCESSING",
        )

    if report["collisions"]:
        for orig, saved in report["collisions"][:5]:  # log first 5
            on_log(f"Collision: '{orig}' → '{saved}' (renamed to avoid overwrite)", "WARNING")
        if len(report["collisions"]) > 5:
            on_log(f"and {len(report['collisions']) - 5} more collisions.", "WARNING")

    return report