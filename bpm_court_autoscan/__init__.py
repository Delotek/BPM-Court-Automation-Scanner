"""BPM Court Auto Scanner — collection-only desktop and CLI tool."""

from __future__ import annotations

import re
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


# ---------------------------------------------------------------------------
# Centralized path builders — the single source of truth for every file path
# the app writes to. Identical in source runs and the frozen .exe (the data
# root is always next to the exe / project root, never sys._MEIPASS).
#
# Target structure under BPMCourtAutoScan_Data:
#   chrome_profile/            <- ALL Chrome user-data profiles live here
#   Manual Collect Download/
#     New York/<doc folder>/   <- NY AD2 brief downloads
#     Ohio/<County> <Year>/    <- created lazily, only on Scan & Download
#   logs/                      <- logs/state (unchanged)
# The legacy `collect/` (incl. `collect\NY_AD2`) tree is gone for good.
# ---------------------------------------------------------------------------

MANUAL_COLLECT_DIRNAME = "Manual Collect Download"
CHROME_PROFILES_DIRNAME = "chrome_profile"
NEW_YORK_DIRNAME = "New York"
OHIO_DIRNAME = "Ohio"


def sanitize_folder_name(name: str) -> str:
    """Replace Windows-invalid folder characters (\\ / : * ? " < > |) with '_'."""
    cleaned = re.sub(r'[\\/:*?"<>|]', "_", str(name)).strip().strip(".")
    return cleaned or "untitled"


def manual_collect_dir() -> Path:
    """Root of all manually-collected court downloads."""
    return default_data_root() / MANUAL_COLLECT_DIRNAME


def chrome_profiles_dir() -> Path:
    """Parent folder for ALL Chrome user-data profiles."""
    return default_data_root() / CHROME_PROFILES_DIRNAME


def lexis_chrome_profile_dir() -> Path:
    """Isolated Lexis Advance Chrome profile (under chrome_profile/)."""
    return chrome_profiles_dir() / "lexis_chrome_profile"


def ny_ad2_chrome_profile_dir() -> Path:
    """Persistent NY AD2 (NYSCEF) Chrome profile (under chrome_profile/)."""
    return chrome_profiles_dir() / "ny_ad2_chrome_profile"


def ohio_rod_headless_profile_dir() -> Path:
    """Headless Chrome profile for Ohio ROD opinion searches (under chrome_profile/)."""
    return chrome_profiles_dir() / "ohio_rod_headless_profile"


def montgomery_chrome_profile_dir() -> Path:
    """Chrome profile for the Montgomery County docket downloader."""
    return chrome_profiles_dir() / "montgomery_chrome_profile"


def darke_chrome_profile_dir() -> Path:
    """Chrome profile for the Darke County CourtVIEW docket downloader."""
    return chrome_profiles_dir() / "darke_chrome_profile"


def ny_download_dir(folder_name: str = "") -> Path:
    """NY AD2 download directory; ``folder_name`` adds a per-document subfolder."""
    base = manual_collect_dir() / NEW_YORK_DIRNAME
    if folder_name:
        return base / sanitize_folder_name(folder_name)
    return base


def ohio_dir() -> Path:
    """Base Ohio downloads folder — created lazily, only on Scan & Download."""
    return manual_collect_dir() / OHIO_DIRNAME


def ohio_download_dir(county: str, year: str = "") -> Path:
    """Ohio download folder for one county/year, e.g. ``Ohio/Montgomery 2002``."""
    folder = f"{county} {year}".strip() if str(year).strip() else str(county).strip()
    return ohio_dir() / sanitize_folder_name(folder)


def default_output_dir() -> Path:
    """Return the default brief-download directory (New York AD2)."""
    return ny_download_dir()


def migrate_legacy_layout() -> None:
    """One-time, best-effort migration of the legacy on-disk layout.

    * ``<root>/lexis_chrome_profile``          -> ``<root>/chrome_profile/lexis_chrome_profile``
    * ``<root>/logs/chrome_profile``           -> ``<root>/chrome_profile/ny_ad2_chrome_profile``
    * ``<root>/collect`` (empty)               -> deleted; never recreated.
      If it contains downloaded files they are left in place and a warning
      is printed so the user can move them into Manual Collect Download.

    Runs from :func:`ensure_data_root` on app startup; safe to call repeatedly.
    """
    import shutil

    root = default_data_root()
    try:
        profiles = chrome_profiles_dir()
        profiles.mkdir(parents=True, exist_ok=True)

        legacy_lexis = root / "lexis_chrome_profile"
        new_lexis = profiles / "lexis_chrome_profile"
        if legacy_lexis.is_dir() and not new_lexis.exists():
            legacy_lexis.rename(new_lexis)

        legacy_ny = root / "logs" / "chrome_profile"
        new_ny = profiles / "ny_ad2_chrome_profile"
        if legacy_ny.is_dir() and not new_ny.exists():
            legacy_ny.rename(new_ny)

        legacy_collect = root / "collect"
        if legacy_collect.is_dir():
            if any(p.is_file() for p in legacy_collect.rglob("*")):
                print(
                    f"[WARN] {legacy_collect} still contains downloaded files — "
                    "move them into 'Manual Collect Download' manually, then "
                    "delete the folder. The app no longer uses it."
                )
            else:
                shutil.rmtree(legacy_collect, ignore_errors=True)
    except OSError:
        pass


def ensure_data_root() -> Path:
    """Create the default data root if missing; return the root.

    Download and profile subfolders are created lazily by the flows that
    need them — startup must NOT create empty Ohio / <County> <Year> /
    profile folders. Also migrates the legacy layout once (see
    :func:`migrate_legacy_layout`).
    """
    root = default_data_root()
    root.mkdir(parents=True, exist_ok=True)
    migrate_legacy_layout()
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
