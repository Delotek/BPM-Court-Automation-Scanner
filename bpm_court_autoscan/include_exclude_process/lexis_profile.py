"""Isolated Lexis Advance browser profile + fixed CDP port 9222.

The Lexis flow must use a *dedicated* profile so it never collides with NYAD2's
``chrome_profile`` or the user's personal Chrome (per decision 3). The DevTools
port is FIXED at 9222 (per decision 4): if 9222 is already bound by something
that is not our isolated browser, we raise a clear error instead of silently
picking a different port.

This module is pure (no Playwright/PySide6) so the port/profile policy is
unit-testable. The actual launch/attach lives in :mod:`lexis_browser`.
"""

from __future__ import annotations

import socket
from pathlib import Path
from typing import Any

from bpm_court_autoscan import chrome_profiles_dir
from bpm_court_autoscan.browser_session import resolve_browser_executable

# Fixed CDP port for the isolated Lexis browser (decision 4).
DEFAULT_LEXIS_PORT = 9222

# Dedicated profile directory, inside the shared chrome_profile parent folder.
LEXIS_PROFILE_DIRNAME = "lexis_chrome_profile"

# Exact channel required for Lexis — Google Chrome, never Edge / bundled Chromium.
LEXIS_CHANNEL = "chrome"


class LexisPortError(RuntimeError):
    """Raised when port 9222 cannot be used safely for the Lexis flow."""


def lexis_profile_dir(data_root: Path | str | None = None) -> Path:
    """Return the isolated Lexis profile directory.

    Default: ``<data root>/chrome_profile/lexis_chrome_profile`` — all Chrome
    user-data profiles live under the single ``chrome_profile/`` parent. This
    is separate from the NYAD2 profile and from the user's personal Chrome.
    """
    if data_root is not None:
        return Path(data_root) / "chrome_profile" / LEXIS_PROFILE_DIRNAME
    return chrome_profiles_dir() / LEXIS_PROFILE_DIRNAME


def _port_is_bound(port: int, host: str = "127.0.0.1") -> bool:
    """True when something is listening on ``host:port``."""
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.settimeout(0.5)
        return sock.connect_ex((host, port)) == 0


def _is_chrome_on_port(port: int = DEFAULT_LEXIS_PORT) -> bool:
    """Best-effort check: is something answering on port already Chrome CDP?"""
    try:
        import urllib.request  # stdlib, safe at module level

        with urllib.request.urlopen(
            f"http://127.0.0.1:{port}/json/version", timeout=1.5
        ) as resp:
            import json

            data = json.loads(resp.read().decode("utf-8", "replace"))
            browser = str(data.get("Browser", "")).lower()
            return browser.startswith("chrome")
    except Exception:  # noqa: BLE001 - anything else means "not a usable Chrome CDP"
        return False


def lexischrome_executable() -> str:
    """Resolve the exact Google Chrome executable, or raise ``LexisPortError``."""
    path = resolve_browser_executable(LEXIS_CHANNEL)
    if not path:
        raise LexisPortError(
            "Google Chrome (chrome.exe) is not installed in a standard location. "
            "Install Google Chrome and try again."
        )
    return path


def ensure_port_available(
    port: int = DEFAULT_LEXIS_PORT,
    *,
    host: str = "127.0.0.1",
) -> None:
    """Ensure ``port`` is usable by the isolated Lexis Chrome.

    Port states:
      * free                  -> OK, a fresh launch will use it.
      * bound by Chrome CDP   -> OK, we will attach to and reuse that window.
      * bound by anything else -> :class:`LexisPortError` (do not silently
        switch ports or attach to an unknown process).
    """
    if not _port_is_bound(port, host):
        return  # free: fresh launch will take it
    if _is_chrome_on_port(port):
        return  # already our Lexis Chrome: attach to it
    raise LexisPortError(
        f"Port {port} is already in use by a non-Chrome process. "
        "Refusing to switch ports automatically. Close the other program "
        "and try again."
    )


def describe_port_state(port: int = DEFAULT_LEXIS_PORT) -> dict[str, Any]:
    """Return a small, non-sensitive summary of the port state (for logs)."""
    return {"port": port, "bound": _port_is_bound(port), "chrome_on_port": _is_chrome_on_port(port)}


def profile_summary(profile_dir: Path | str | None = None) -> dict[str, Any]:
    """Return a non-sensitive summary of the Lexis profile location."""
    path = Path(profile_dir) if profile_dir is not None else lexis_profile_dir()
    return {"profile_dir": str(path), "exists": path.exists()}


__all__ = [
    "DEFAULT_LEXIS_PORT",
    "LEXIS_PROFILE_DIRNAME",
    "LEXIS_CHANNEL",
    "LexisPortError",
    "lexis_profile_dir",
    "lexischrome_executable",
    "ensure_port_available",
    "describe_port_state",
    "profile_summary",
]