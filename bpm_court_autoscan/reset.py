"""Factory reset helper: restore the app to a fresh first-launch state.

Pure module — no PySide6, Playwright, or pypdf imports at module level.
"""

from __future__ import annotations

import shutil
from pathlib import Path
from typing import Any

from bpm_court_autoscan import ny_ad2_chrome_profile_dir
from bpm_court_autoscan.settings import DEFAULT_SETTINGS, default_settings_path, save_settings


def factory_reset_paths(
    log_dir: Path,
    output_dir: Path | None = None,
    profile_dir: Path | None = None,
) -> list[Path]:
    """Return the exact paths a factory reset will remove (for the confirmation dialog)."""
    profile = Path(profile_dir) if profile_dir is not None else ny_ad2_chrome_profile_dir()
    paths = [log_dir / "state", log_dir / "screenshots", profile]
    if output_dir is not None:
        paths.append(output_dir)
    return [p for p in paths if p.exists()]


def factory_reset(
    log_dir: Path,
    output_dir: Path | None = None,
    settings_path: Path | None = None,
    profile_dir: Path | None = None,
) -> list[str]:
    """Wipe all app data and restore default settings. Returns human-readable actions.

    Removes saved scan state, screenshots, the saved browser profile, log CSVs and
    app.log under ``log_dir``. When ``output_dir`` is given, downloaded PDFs under it
    are deleted too — callers must confirm this with the user first (double opt-in).
    Settings are restored to :data:`DEFAULT_SETTINGS` at ``settings_path`` (or the
    default BPMCourtAutoScan_Data location).
    """
    removed: list[str] = []

    for sub in ("state", "screenshots"):
        target = log_dir / sub
        if target.exists():
            shutil.rmtree(target, ignore_errors=True)
            removed.append(str(target))

    profile = Path(profile_dir) if profile_dir is not None else ny_ad2_chrome_profile_dir()
    if profile.exists():
        shutil.rmtree(profile, ignore_errors=True)
        removed.append(str(profile))

    if log_dir.exists():
        for entry in sorted(log_dir.iterdir()):
            if entry.is_file():
                try:
                    entry.unlink()
                except OSError:
                    pass
        removed.append(str(log_dir))

    if output_dir is not None and output_dir.exists():
        shutil.rmtree(output_dir, ignore_errors=True)
        removed.append(str(output_dir))

    settings_file = Path(settings_path) if settings_path is not None else default_settings_path()
    try:
        save_settings(dict(DEFAULT_SETTINGS), settings_file)
        removed.append(str(settings_file))
    except OSError:
        pass

    return removed
