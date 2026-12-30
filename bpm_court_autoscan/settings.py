"""Pure user settings persistence in BPMCourtAutoScan_Data/settings.json."""

from __future__ import annotations

import json
import os
import tempfile
from copy import deepcopy
from pathlib import Path
from typing import Any

from bpm_court_autoscan import default_data_root, default_output_dir
from bpm_court_autoscan.store import _default_log_dir


DEFAULT_SETTINGS: dict[str, Any] = {
    "output_dir": str(default_output_dir()),
    "log_dir": str(_default_log_dir()),
    "browser_channel": "chrome",
    "browser_executable": "",
    "last_court": "NY_AD2",
    "last_month": "",
    "check_updates_on_launch": False,
}


def default_settings_path() -> Path:
    """Return the settings.json path next to the app exe in BPMCourtAutoScan_Data.

    Frozen: `<app_dir>/BPMCourtAutoScan_Data/settings.json` (alongside the exe,
    never APPDATA / LOCALAPPDATA). Source: `<repo_root>/BPMCourtAutoScan_Data/settings.json`.
    """
    return default_data_root() / "settings.json"


def apply_user_settings_to_config(
    config: dict[str, Any], user_settings: dict[str, Any]
) -> None:
    """Merge user settings (from settings.json) into the YAML config dict.

    Mirrors the GUI's behavior: output_dir -> config["output"]["dir"],
    log_dir -> config["output"]["log_dir"], browser_executable ->
    config["browser"]["executable_path"]. Pure — no Playwright, PySide6,
    or pypdf imports at module level.
    """
    out_cfg = config.setdefault("output", {})
    if user_settings.get("output_dir"):
        out_cfg["dir"] = user_settings["output_dir"]
    if user_settings.get("log_dir"):
        out_cfg["log_dir"] = user_settings["log_dir"]
    browser_cfg = config.setdefault("browser", {})
    if "browser_executable" in user_settings:
        browser_cfg["executable_path"] = user_settings["browser_executable"] or None


def load_settings(path: Path | str | None = None) -> tuple[dict[str, Any], str | None]:
    """Load user settings JSON; fall back to defaults with a one-line notice if missing/corrupt."""
    settings_path = Path(path) if path is not None else default_settings_path()
    defaults = deepcopy(DEFAULT_SETTINGS)

    try:
        if not settings_path.exists():
            return defaults, None
        with settings_path.open("r", encoding="utf-8") as handle:
            data = json.load(handle)
        if not isinstance(data, dict):
            raise ValueError("Settings root is not an object")
        merged = deepcopy(DEFAULT_SETTINGS)
        for key in DEFAULT_SETTINGS:
            if key in data and data[key] is not None:
                merged[key] = data[key]
        if merged.get("output_dir"):
            merged["output_dir"] = _migrate_legacy_output_dir(str(merged["output_dir"]))
        return merged, None
    except (OSError, json.JSONDecodeError, ValueError):
        return (
            defaults,
            f"Settings file {settings_path.name} could not be read; using default settings.",
        )


def _migrate_legacy_output_dir(value: str) -> str:
    """Rewrite a persisted ``<data root>\\collect...`` output dir to the new
    ``Manual Collect Download\\New York`` location. Custom locations are kept."""
    try:
        p = Path(value)
    except (OSError, ValueError):
        return value
    try:
        rel = p.relative_to(default_data_root())
    except ValueError:
        return value
    if rel.parts and rel.parts[0].lower() == "collect":
        return str(default_output_dir())
    return value


def save_settings(settings: dict[str, Any], path: Path | str | None = None) -> Path:
    """Atomically save user settings to JSON."""
    settings_path = Path(path) if path is not None else default_settings_path()
    settings_path.parent.mkdir(parents=True, exist_ok=True)

    payload = deepcopy(DEFAULT_SETTINGS)
    for key, val in settings.items():
        payload[key] = val

    fd, tmp_name = tempfile.mkstemp(
        prefix=".settings_", suffix=".tmp", dir=str(settings_path.parent)
    )
    tmp_path = Path(tmp_name)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            json.dump(payload, handle, indent=2)
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(tmp_path, settings_path)
    except Exception:
        if tmp_path.exists():
            try:
                tmp_path.unlink()
            except OSError:
                pass
        raise
    return settings_path
