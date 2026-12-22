"""BPM Court Auto Scanner — collection-only desktop and CLI tool."""

from __future__ import annotations

import sys
from pathlib import Path

__version__ = "1.2.0"
APP_TITLE = "BPM Court AutoScan"

# Build date, injected at build time by build_app.bat writing _build_date.py.
# In a source checkout this stays as the placeholder below.
try:
    from bpm_court_autoscan._build_date import BUILD_DATE  # type: ignore[attr-defined]
except ImportError:  # pragma: no cover - source checkout
    BUILD_DATE = "dev"


def app_root() -> Path:
    """Return the root directory for bundled assets/config or source checkout."""
    if getattr(sys, "frozen", False):
        meipass = getattr(sys, "_MEIPASS", None)
        if meipass:
            return Path(meipass)
        return Path(sys.executable).resolve().parent
    return Path(__file__).resolve().parent.parent


DATA_DIR_NAME = "BPMCourtAutoScan_Data"


def app_dir() -> Path:
    """Return the folder that contains the exe (frozen) or the project root (source)."""
    if getattr(sys, "frozen", False):
        return Path(sys.executable).resolve().parent
    return Path(__file__).resolve().parent.parent


def default_data_root() -> Path:
    """Return the default user-data root, next to BPMCourtAutoScan.exe.

    Deliberately NOT sys._MEIPASS: that is a per-run temp extraction dir for
    read-only bundled assets, while collected PDFs and exports must survive
    between runs alongside the exe.
    """
    return app_dir() / DATA_DIR_NAME


def default_output_dir() -> Path:
    """Return the default brief-download directory under the data root."""
    return default_data_root() / "collect" / "NY_AD2"


def ensure_data_root() -> Path:
    """Create the default data root (and output dir) if missing; return the root."""
    root = default_data_root()
    default_output_dir().mkdir(parents=True, exist_ok=True)
    return root


def default_config_path() -> Path:
    """Return the default path to config/ny_ad2.yaml."""
    root = app_root()
    candidate = root / "config" / "ny_ad2.yaml"
    if candidate.exists():
        return candidate
    if getattr(sys, "frozen", False):
        exe_candidate = Path(sys.executable).resolve().parent / "config" / "ny_ad2.yaml"
        if exe_candidate.exists():
            return exe_candidate
    return candidate
