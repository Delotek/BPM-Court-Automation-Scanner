"""Shared statuses, configuration loading, safe filenames, and CSV logging."""

from __future__ import annotations

import csv
import logging
import os
from datetime import datetime, timezone
from logging.handlers import RotatingFileHandler
from pathlib import Path
from typing import Any, Sequence

import yaml

from bpm_court_autoscan import default_data_root, default_output_dir

# File logger name shared by GUI workers and the Playwright adapter.
FILE_LOGGER_NAME = "bpm_court_autoscan"

# Exact status strings (Section 5.8)
HIT = "HIT"
NO_BRIEF = "NO_BRIEF"
NOT_FOUND = "NOT_FOUND"
ERROR = "ERROR"

DOWNLOADED = "DOWNLOADED"
COLLISION = "COLLISION"

REJECTED = "REJECTED"

LATER_CHECK_STATUSES: frozenset[str] = frozenset({NO_BRIEF, NOT_FOUND, ERROR, COLLISION})

# Handdown document display statuses (Section 5.2)
DOC_NOT_SCANNED = "Not scanned"
DOC_SCANNING = "Scanning…"
DOC_PARTIAL = "Partially scanned"
DOC_ERROR = "Error"

CSV_COLUMNS = ["timestamp", "run_id", "docket", "status", "files", "note"]


class SelectorNotVerified(RuntimeError):
    """Raised when one or more required selectors in config are still UNVERIFIED."""

    def __init__(self, group: str, missing_keys: Sequence[str]) -> None:
        self.group = group
        self.missing_keys = list(missing_keys)
        joined = ", ".join(self.missing_keys)
        super().__init__(
            f"Unverified {group} selectors in config ({joined}). "
            "Run `python tools/recon_ny.py` to inspect the live site and update config/ny_ad2.yaml."
        )


def doc_scanned_status(hit_count: int) -> str:
    """Format the scanned document status string."""
    return f"Scanned — {hit_count} cases with briefs"


def load_config(config_path: Path | str) -> dict[str, Any]:
    """Load YAML configuration from disk."""
    path = Path(config_path)
    with path.open("r", encoding="utf-8") as handle:
        data = yaml.safe_load(handle) or {}
    if not isinstance(data, dict):
        raise ValueError(f"Config must be a YAML mapping: {path}")
    return data


def resolve_output_dir(config: dict[str, Any]) -> Path:
    """Return the brief download directory (applying output.subfolder if configured)."""
    out_cfg = config.get("output", {})
    base = Path(out_cfg.get("dir") or default_output_dir())
    subfolder = out_cfg.get("subfolder")
    if subfolder:
        return base / str(subfolder)
    return base


def _default_log_dir() -> Path:
    """Default log/state home lives inside the app data root alongside collected briefs."""
    return default_data_root() / "logs"


def resolve_log_dir(config: dict[str, Any]) -> Path:
    """Return the log/state directory (kept separate from downloaded briefs)."""
    out_cfg = config.get("output", {})
    return Path(out_cfg.get("log_dir", _default_log_dir()))


def setup_file_logging(config: dict[str, Any], logger_name: str = FILE_LOGGER_NAME) -> logging.Logger:
    """Attach a rotating app.log handler under the log dir and return the file logger.

    Idempotent: repeated calls never stack duplicate handlers. Handler setup
    failures are swallowed so logging can never break app startup.
    """
    logger = logging.getLogger(logger_name)
    logger.setLevel(logging.INFO)
    for handler in list(logger.handlers):
        if isinstance(handler, RotatingFileHandler):
            return logger
    log_dir = resolve_log_dir(config)
    try:
        log_dir.mkdir(parents=True, exist_ok=True)
        handler = RotatingFileHandler(
            log_dir / "app.log",
            maxBytes=5 * 1024 * 1024,
            backupCount=5,
            encoding="utf-8",
        )
        handler.setFormatter(logging.Formatter("%(asctime)s %(levelname)s %(message)s"))
        logger.addHandler(handler)
    except OSError:
        pass
    return logger


def get_file_logger(logger_name: str = FILE_LOGGER_NAME) -> logging.Logger:
    """Return the shared file logger (call setup_file_logging first to attach app.log)."""
    return logging.getLogger(logger_name)


def _safe_mkdir(path: Path, label: str) -> None:
    """Create *path* if possible; if the path includes a nonexistent drive
    (e.g. A:\\ on a machine without that drive), fall back to the default
    data root next to the running exe / project root so the app never crashes
    at startup because of a foreign-config path."""
    try:
        path.mkdir(parents=True, exist_ok=True)
    except OSError as exc:
        # The configured path is unusable (e.g. A:\ drive on a different PC).
        # Fall back to the app's own data root so startup can proceed.
        fallback = default_data_root() / label
        fallback.parent.mkdir(parents=True, exist_ok=True)
        fallback.mkdir(parents=True, exist_ok=True)
        import logging
        logger = logging.getLogger(__name__)
        logger.warning(
            "Configured %s path %s is unusable (%s); falling back to %s",
            label,
            path,
            exc,
            fallback,
        )


def ensure_dirs(config: dict[str, Any]) -> dict[str, Path]:
    """Create and return all collection, state, source PDF, and screenshot folders."""
    output_dir = resolve_output_dir(config)
    log_dir = resolve_log_dir(config)
    data_root = default_data_root()
    paths = {
        "output_dir": output_dir,
        "log_dir": log_dir,
        "state_dir": log_dir / "state",
        "screenshots_dir": log_dir / "screenshots",
    }
    # Use the data-root‐based defaults as compile‑time fallbacks so that
    # a configured absolute path like A:\… never causes a hard crash.
    _safe_mkdir(paths["log_dir"], "log_dir")
    _safe_mkdir(paths["state_dir"], "state_dir")
    _safe_mkdir(paths["screenshots_dir"], "screenshots_dir")
    # Validate output_dir: if the configured path points to a nonexistent
    # drive (A:\ on a machine without it), fall back to the default output
    # directory so the download flow never crashes on a stale config path.
    try:
        output_dir.mkdir(parents=True, exist_ok=True)
    except OSError as exc:
        fallback = default_output_dir()
        fallback.mkdir(parents=True, exist_ok=True)
        import logging
        logger = logging.getLogger(__name__)
        logger.warning(
            "Configured output_dir %s is unusable (%s); falling back to %s",
            output_dir,
            exc,
            fallback,
        )
        paths["output_dir"] = fallback
    return paths


def sanitize_filename(name: str) -> str:
    """Strip any path components so a server-suggested filename cannot traverse directories."""
    cleaned = name.replace("\\", "/").split("/")[-1].strip()
    if not cleaned or cleaned in {".", ".."}:
        raise ValueError(f"Invalid filename: {name!r}")
    return cleaned


def unique_target(out_dir: Path | str, filename: str) -> Path:
    """Return target path if it does not already exist; append (N) on collision (never overwrite)."""
    safe_name = sanitize_filename(filename)
    target = Path(out_dir) / safe_name
    stem = target.stem
    ext = target.suffix
    counter = 1
    while target.exists():
        target = Path(out_dir) / f"{stem} ({counter}){ext}"
        counter += 1
    return target


def utc_now_iso() -> str:
    """Return current UTC timestamp in ISO-8601 format."""
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def make_run_id() -> str:
    """Generate a compact timestamp-based run ID."""
    return datetime.now(timezone.utc).strftime("%Y%m%d_%H%M%S")


def _append_csv_row(csv_path: Path, row: list[str]) -> Path:
    csv_path.parent.mkdir(parents=True, exist_ok=True)
    write_header = not csv_path.exists() or csv_path.stat().st_size == 0
    with csv_path.open("a", encoding="utf-8", newline="") as handle:
        writer = csv.writer(handle)
        if write_header:
            writer.writerow(CSV_COLUMNS)
        writer.writerow(row)
    return csv_path


def append_download_log(
    log_dir: Path | str,
    run_id: str,
    docket: str,
    status: str,
    files: Sequence[str] = (),
    note: str = "",
    timestamp: str | None = None,
) -> Path:
    """Append one row to <log_dir>/download_<run_id>_log.csv."""
    log_path = Path(log_dir) / f"download_{run_id}_log.csv"
    ts = timestamp or utc_now_iso()
    files_str = "; ".join(files)
    return _append_csv_row(log_path, [ts, run_id, docket, status, files_str, note])


def append_later_check(
    log_dir: Path | str,
    run_id: str,
    docket: str,
    status: str,
    files: Sequence[str] = (),
    note: str = "",
    timestamp: str | None = None,
) -> Path:
    """Append one row to cumulative <log_dir>/later_check.csv."""
    csv_path = Path(log_dir) / "later_check.csv"
    ts = timestamp or utc_now_iso()
    files_str = "; ".join(files)
    return _append_csv_row(csv_path, [ts, run_id, docket, status, files_str, note])


def read_later_check(log_dir: Path | str) -> list[dict[str, str]]:
    """Read all rows from <log_dir>/later_check.csv, returning [] if absent or unreadable."""
    csv_path = Path(log_dir) / "later_check.csv"
    try:
        if not csv_path.exists():
            return []
        with csv_path.open("r", encoding="utf-8", newline="") as handle:
            reader = csv.DictReader(handle)
            return [dict(row) for row in reader]
    except OSError:
        return []


def check_verified_selectors(
    config: dict[str, Any],
    group: str,
    required_keys: Sequence[str] | None = None,
) -> None:
    """Raise SelectorNotVerified if required selectors are missing or UNVERIFIED."""
    selectors_root = config.get("selectors", {})
    group_map = selectors_root.get(group, {})
    if not isinstance(group_map, dict) or not group_map:
        raise SelectorNotVerified(group, ["<missing group>"])
    keys = required_keys if required_keys is not None else group_map.keys()
    unverified = []
    for key in keys:
        value = group_map.get(key)
        if not value or str(value).strip().upper() == "UNVERIFIED":
            unverified.append(key)
    if unverified:
        raise SelectorNotVerified(group, unverified)
