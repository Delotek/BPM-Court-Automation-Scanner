"""Update check and self-update download against GitHub Releases.

Pure module: stdlib only — no PySide6, Playwright, or pypdf imports.

The repo slug was confirmed live: GET
https://api.github.com/repos/Delotek/BPM-Court-Automation-Scanner/releases/latest
with authentication returned HTTP 200 with
full_name "Delotek/BPM-Court-Automation-Scanner" (2026-12-19).
"""

from __future__ import annotations

import json
import os
import re
import ssl
import subprocess
import urllib.error
import urllib.request
from dataclasses import dataclass
from pathlib import Path

try:  # certifi ships in the PyInstaller bundle (see BPMCourtAutoScan.spec);
    # fall back to the OS trust store when it is absent.
    import certifi
except ImportError:
    certifi = None

GITHUB_API_BASE = "https://api.github.com/repos"
REQUEST_TIMEOUT_SECONDS = 10
DOWNLOAD_TIMEOUT_SECONDS = 30
DOWNLOAD_CHUNK_BYTES = 256 * 1024

REPO = "Delotek/BPM-Court-Automation-Scanner"

NEW_EXE_SUFFIX = ".exe.new"
UPDATE_BAT_NAME = "_update.bat"


@dataclass(frozen=True)
class UpdateInfo:
    """Details of a newer release found on GitHub."""

    version: str
    release_url: str
    build_date: str = ""
    body: str = ""
    asset_name: str = ""
    asset_url: str = ""
    asset_size: int = 0


def parse_version(version: str) -> tuple[int, ...]:
    """Parse a version string like 'v1.2.3' into a comparable tuple."""
    cleaned = (version or "").strip().lstrip("vV")
    numbers = re.findall(r"\d+", cleaned)
    if not numbers:
        return (0,)
    return tuple(int(n) for n in numbers)


def is_newer(release_tag: str, current_version: str) -> bool:
    """Return True when release_tag is a strictly newer version than current."""
    release = parse_version(release_tag)
    current = parse_version(current_version)
    # Right-pad with zeros so 1.2 compares equal to 1.2.0.
    width = max(len(release), len(current))
    release += (0,) * (width - len(release))
    current += (0,) * (width - len(current))
    return release > current


def find_windows_asset(payload: dict) -> dict | None:
    """Pick the Windows exe asset from a /releases/latest payload."""
    for asset in payload.get("assets") or []:
        name = (asset.get("name") or "").strip()
        if name.lower().endswith(".exe"):
            return asset
    return None


def check_for_updates(
    repo: str = REPO,
    current_version: str = "",
    timeout: float = REQUEST_TIMEOUT_SECONDS,
) -> UpdateInfo | None:
    """Query GitHub for the latest release.

    Returns an UpdateInfo when the latest published release is newer than
    ``current_version``; returns None when up to date. Raises on network or
    API errors so callers can distinguish "up to date" from "could not check".
    """
    if not current_version:
        from bpm_court_autoscan import __version__

        current_version = __version__

    url = f"{GITHUB_API_BASE}/{repo}/releases/latest"
    request = urllib.request.Request(
        url,
        headers={
            "Accept": "application/vnd.github+json",
            "User-Agent": f"BPMCourtAutoScan/{current_version}",
        },
    )
    with urllib.request.urlopen(
        request, timeout=timeout, context=_ssl_context()
    ) as response:
        payload = json.loads(response.read().decode("utf-8"))

    tag = (payload.get("tag_name") or "").strip()
    if not tag or not is_newer(tag, current_version):
        return None

    published_at = (payload.get("published_at") or "").strip()
    build_date = published_at[:10] if published_at else ""

    asset = find_windows_asset(payload)

    return UpdateInfo(
        version=tag.lstrip("vV"),
        release_url=(payload.get("html_url") or "").strip(),
        build_date=build_date,
        body=(payload.get("body") or "").strip(),
        asset_name=((asset or {}).get("name") or "").strip(),
        asset_url=((asset or {}).get("browser_download_url") or "").strip(),
        asset_size=int((asset or {}).get("size") or 0),
    )


def _ssl_context() -> ssl.SSLContext:
    if certifi is not None:
        return ssl.create_default_context(cafile=certifi.where())
    return ssl.create_default_context()


def download_asset(
    url: str,
    dest_path: str | os.PathLike,
    expected_size: int = 0,
    progress=None,
    stop_event=None,
    timeout: float = DOWNLOAD_TIMEOUT_SECONDS,
) -> Path:
    """Stream a release asset to ``dest_path`` in chunks.

    ``progress`` is called as ``progress(bytes_downloaded, total_bytes)``
    where ``total_bytes`` may be 0 when the server does not report a length.
    ``stop_event`` (a threading.Event) aborts the download when set.

    The file is written to ``dest_path + ".part"`` first and renamed only
    after the size check passes, so a failed download never leaves a
    partially-written file at the final path.
    """
    dest = Path(dest_path)
    part = dest.with_name(dest.name + ".part")
    dest.parent.mkdir(parents=True, exist_ok=True)

    request = urllib.request.Request(
        url,
        headers={
            "Accept": "application/octet-stream",
            "User-Agent": f"BPMCourtAutoScan/{_current_version_or_empty()}",
        },
    )
    downloaded = 0
    try:
        with urllib.request.urlopen(
            request, timeout=timeout, context=_ssl_context()
        ) as response, open(part, "wb") as fh:
            total = 0
            length = response.headers.get("Content-Length")
            if length and length.isdigit():
                total = int(length)
            while True:
                if stop_event is not None and stop_event.is_set():
                    raise DownloadCancelled("Download cancelled")
                chunk = response.read(DOWNLOAD_CHUNK_BYTES)
                if not chunk:
                    break
                fh.write(chunk)
                downloaded += len(chunk)
                if progress is not None:
                    progress(downloaded, total or expected_size)
    except BaseException:
        part.unlink(missing_ok=True)
        raise

    if downloaded == 0:
        part.unlink(missing_ok=True)
        raise UpdateDownloadError("Downloaded file is empty")

    if expected_size and downloaded != expected_size:
        part.unlink(missing_ok=True)
        raise UpdateDownloadError(
            f"Downloaded file size mismatch: expected {expected_size} bytes, "
            f"got {downloaded}"
        )

    part.replace(dest)
    return dest


class UpdateDownloadError(RuntimeError):
    """Raised when a downloaded update fails verification."""


class DownloadCancelled(UpdateDownloadError):
    """Raised when the user cancels a download."""


def _current_version_or_empty() -> str:
    try:
        from bpm_court_autoscan import __version__

        return __version__
    except Exception:
        return ""


def build_update_bat(
    exe_path: str | os.PathLike,
    new_exe_path: str | os.PathLike,
    pid: int,
) -> str:
    """Build the self-replace batch script used by the frozen app.

    The script waits for the running process to exit, replaces the exe,
    relaunches it and deletes itself.
    """
    exe = Path(exe_path)
    new_exe = Path(new_exe_path)
    return "\r\n".join(
        [
            "@echo off",
            "setlocal",
            f":wait_loop_{pid}",
            f"tasklist /FI \"PID eq {pid}\" | find \"{pid}\" >nul",
            "if not errorlevel 1 (",
            "  timeout /t 1 /nobreak >nul",
            f"  goto wait_loop_{pid}",
            ")",
            f"move /y \"{new_exe}\" \"{exe}\"",
            f"start \"\" \"{exe}\"",
            "del \"%~f0\"",
            "endlocal",
        ]
    )


def write_update_bat(
    app_dir: str | os.PathLike,
    exe_path: str | os.PathLike,
    new_exe_path: str | os.PathLike,
    pid: int,
) -> Path:
    """Write ``_update.bat`` next to the exe and return its path."""
    bat_path = Path(app_dir) / UPDATE_BAT_NAME
    bat_path.write_text(
        build_update_bat(exe_path, new_exe_path, pid), encoding="ascii"
    )
    return bat_path


def apply_update_and_restart(app_dir: str | os.PathLike) -> Path:
    """Write the self-replace script and launch it detached.

    Returns the path of the batch script. The caller should then exit the
    app so the script can swap the exe and relaunch.
    """
    app = Path(app_dir)
    exe = app / "BPMCourtAutoScan.exe"
    new_exe = app / ("BPMCourtAutoScan.exe" + NEW_EXE_SUFFIX)
    if not new_exe.exists():
        raise FileNotFoundError(f"Downloaded update not found: {new_exe}")
    bat = write_update_bat(app, exe, new_exe, os.getpid())
    flags = 0
    if hasattr(subprocess, "DETACHED_PROCESS"):
        flags |= subprocess.DETACHED_PROCESS
    if hasattr(subprocess, "CREATE_NO_WINDOW"):
        flags |= subprocess.CREATE_NO_WINDOW
    subprocess.Popen(
        ["cmd", "/c", str(bat)],
        cwd=str(app),
        creationflags=flags,
        close_fds=True,
    )
    return bat
