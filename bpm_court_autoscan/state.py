"""Pure per-month JSON state management with atomic save and merge rules."""

from __future__ import annotations

import json
import os
import re
import tempfile
from copy import deepcopy
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from bpm_court_autoscan.store import (
    DOC_ERROR,
    DOC_NOT_SCANNED,
    DOC_PARTIAL,
    ERROR,
    HIT,
    doc_scanned_status,
    utc_now_iso,
)


RETRIEVAL_STATUSES = ("complete", "incomplete", "failed")


def state_file_path(state_dir: Path | str, month_key: str) -> Path:
    """Return <state_dir>/NY_AD2_<YYYY-MM>.json."""
    return Path(state_dir) / f"NY_AD2_{month_key}.json"


_STATE_FILE_RE = re.compile(r"^NY_AD2_(\d{4}-\d{2})\.json$")


def list_cached_month_keys(state_dir: Path | str) -> list[str]:
    """Return month keys with a local state file, newest first."""
    directory = Path(state_dir)
    if not directory.is_dir():
        return []
    keys: list[str] = []
    for entry in directory.iterdir():
        match = _STATE_FILE_RE.match(entry.name)
        if match:
            keys.append(match.group(1))
    keys.sort(reverse=True)
    return keys


def default_retrieval() -> dict[str, Any]:
    """Retrieval metadata for a month with no completed background retrieval yet."""
    return {
        "status": "incomplete",
        "retrieved_at": "",
        "complete": False,
        "error": "",
    }


def get_retrieval(state: dict[str, Any]) -> dict[str, Any]:
    """Return the normalized retrieval block; missing data means incomplete."""
    result = default_retrieval()
    data = state.get("retrieval")
    if isinstance(data, dict):
        status = str(data.get("status", "")).lower()
        if status in RETRIEVAL_STATUSES:
            result["status"] = status
        result["retrieved_at"] = str(data.get("retrieved_at", "") or "")
        result["error"] = str(data.get("error", "") or "")
    result["complete"] = result["status"] == "complete"
    return result


def set_retrieval(
    state: dict[str, Any],
    status: str,
    error: str = "",
    retrieved_at: str | None = None,
) -> dict[str, Any]:
    """Record retrieval metadata on a month state."""
    if status not in RETRIEVAL_STATUSES:
        raise ValueError(f"Unknown retrieval status: {status}")
    state["retrieval"] = {
        "status": status,
        "retrieved_at": retrieved_at or utc_now_iso(),
        "complete": status == "complete",
        "error": error,
    }
    return state


def new_month_state(month_key: str) -> dict[str, Any]:
    """Create a fresh state structure for a given YYYY-MM month."""
    return {
        "court": "NY_AD2",
        "month": month_key,
        "documents": {},
        "results": {},
        "done": {},
        "retrieval": default_retrieval(),
        "last_updated": utc_now_iso(),
    }


def _is_valid_state(data: Any) -> bool:
    return (
        isinstance(data, dict)
        and isinstance(data.get("documents"), dict)
        and isinstance(data.get("results"), dict)
        and isinstance(data.get("done"), dict)
    )


def load_month_state(state_dir: Path | str, month_key: str) -> tuple[dict[str, Any], str | None]:
    """Load state for YYYY-MM. Corrupt files are renamed (never deleted) and a notice is returned."""
    path = state_file_path(state_dir, month_key)
    if not path.exists():
        return new_month_state(month_key), None

    try:
        with path.open("r", encoding="utf-8") as handle:
            data = json.load(handle)
        if not _is_valid_state(data):
            raise ValueError("State JSON missing required dictionaries")
        if "month" not in data:
            data["month"] = month_key
        if "court" not in data:
            data["court"] = "NY_AD2"
        return data, None
    except (OSError, json.JSONDecodeError, ValueError):
        stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
        backup_name = f"{path.stem}.corrupt-{stamp}.json"
        backup_path = path.with_name(backup_name)
        counter = 1
        while backup_path.exists():
            backup_name = f"{path.stem}.corrupt-{stamp}-{counter}.json"
            backup_path = path.with_name(backup_name)
            counter += 1
        os.replace(path, backup_path)
        notice = (
            f"Corrupt state file for {month_key} was renamed to {backup_name}; started fresh."
        )
        return new_month_state(month_key), notice


def save_month_state(state_dir: Path | str, month_key: str, state: dict[str, Any]) -> Path:
    """Atomically save month state to disk via a temp file in the same directory."""
    target_dir = Path(state_dir)
    target_dir.mkdir(parents=True, exist_ok=True)
    target = state_file_path(target_dir, month_key)

    payload = deepcopy(state)
    payload["month"] = month_key
    payload.setdefault("court", "NY_AD2")
    payload["last_updated"] = utc_now_iso()

    fd, tmp_name = tempfile.mkstemp(
        prefix=f".{target.stem}_", suffix=".tmp", dir=str(target_dir)
    )
    tmp_path = Path(tmp_name)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            json.dump(payload, handle, indent=2, ensure_ascii=False, sort_keys=False)
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(tmp_path, target)
    except Exception:
        if tmp_path.exists():
            try:
                tmp_path.unlink()
            except OSError:
                pass
        raise
    return target


def atomic_write_bytes(target: Path | str, data: bytes) -> Path:
    """Atomically write bytes to target via a temp file in the target's directory."""
    target_path = Path(target)
    target_dir = target_path.parent
    target_dir.mkdir(parents=True, exist_ok=True)

    fd, tmp_name = tempfile.mkstemp(
        prefix=f".{target_path.stem}_", suffix=".tmp", dir=str(target_dir)
    )
    tmp_path = Path(tmp_name)
    try:
        with os.fdopen(fd, "wb") as handle:
            handle.write(data)
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(tmp_path, target_path)
    except Exception:
        if tmp_path.exists():
            try:
                tmp_path.unlink()
            except OSError:
                pass
        raise
    return target_path


def merge_document(state: dict[str, Any], doc: dict[str, Any]) -> dict[str, Any]:
    """Merge a handdown document entry into state, preserving existing dockets/status if present."""
    docs = state.setdefault("documents", {})
    key = str(doc["filename"])
    existing = docs.get(key)
    if existing:
        merged = dict(existing)
        merged["kind"] = doc.get("kind", existing.get("kind", ""))
        merged["date"] = doc.get("date", existing.get("date", ""))
        merged["date_iso"] = doc.get("date_iso", existing.get("date_iso", ""))
        merged["url"] = doc.get("url", existing.get("url", ""))
        if doc.get("dockets"):
            merged["dockets"] = list(doc["dockets"])
        if doc.get("status"):
            merged["status"] = doc["status"]
        docs[key] = merged
    else:
        docs[key] = {
            "kind": doc.get("kind", ""),
            "date": doc.get("date", ""),
            "date_iso": doc.get("date_iso", ""),
            "filename": key,
            "url": doc.get("url", ""),
            "status": doc.get("status", DOC_NOT_SCANNED),
            "dockets": list(doc.get("dockets", [])),
        }
    return state


def is_docket_scanned(state: dict[str, Any], docket: str) -> bool:
    """Return True if the docket has a terminal result that should be skipped."""
    result = state.get("results", {}).get(docket)
    return result is not None and result.get("status") != ERROR


def merge_scan_result(
    state: dict[str, Any],
    docket: str,
    result: dict[str, Any],
    rescan: bool = False,
) -> dict[str, Any]:
    """Merge a docket scan result into state.

    - Re-scan replaces the docket's result.
    - Without re-scan, an existing result is preserved.
    - Done flags survive re-scan.
    """
    results = state.setdefault("results", {})
    if (
        docket in results
        and not rescan
        and results[docket].get("status") != ERROR
    ):
        return state

    existing = results.get(docket, {})

    # When rescan=True with manual_dockets, the incoming result may have empty
    # source_doc/source_date/source_filename (no source document). Preserve
    # existing values if the incoming ones are blank, so the Date column and
    # download folder logic don't break.
    incoming_source_doc = str(result.get("source_doc", "")).strip()
    incoming_source_date = str(result.get("source_date", "")).strip()
    incoming_source_filename = str(result.get("source_filename", "")).strip()

    existing_source_doc = str(existing.get("source_doc", "")).strip()
    existing_source_date = str(existing.get("source_date", "")).strip()
    existing_source_filename = str(existing.get("source_filename", "")).strip()

    final_source_doc = incoming_source_doc or existing_source_doc
    final_source_date = incoming_source_date or existing_source_date
    final_source_filename = incoming_source_filename or existing_source_filename

    merged = {
        "status": result["status"],
        "titles": list(result.get("titles", [])),
        "caption": result.get("caption", ""),
        "brief_count": int(result.get("brief_count", len(result.get("titles", [])))),
        "scanned_at": result.get("scanned_at") or utc_now_iso(),
        "source_doc": final_source_doc,
        "source_date": final_source_date,
        "source_filename": final_source_filename,
        "note": result.get("note", ""),
        # Preserve download metadata across re-scan if already downloaded
        "downloaded_files": list(
            result.get("downloaded_files", existing.get("downloaded_files", []))
        ),
        "downloaded_at": result.get("downloaded_at", existing.get("downloaded_at", "")),
    }
    results[docket] = merged
    return state


def set_docket_done(
    state: dict[str, Any],
    docket: str,
    done: bool = True,
    files: list[str] | None = None,
    downloaded_at: str | None = None,
) -> dict[str, Any]:
    """Mark a docket Done or not Done and optionally record downloaded files."""
    done_map = state.setdefault("done", {})
    done_map[docket] = bool(done)

    results = state.setdefault("results", {})
    if docket in results:
        if files is not None:
            results[docket]["downloaded_files"] = list(files)
        if downloaded_at is not None:
            results[docket]["downloaded_at"] = downloaded_at
    return state


def recompute_document_statuses(state: dict[str, Any]) -> dict[str, Any]:
    """Recompute document statuses from associated dockets and scan results."""
    docs = state.get("documents", {})
    results = state.get("results", {})
    for doc in docs.values():
        if doc.get("status") == DOC_ERROR and not doc.get("dockets"):
            continue
        dockets = doc.get("dockets", [])
        if not dockets:
            if doc.get("status") not in {DOC_ERROR}:
                doc["status"] = DOC_NOT_SCANNED
            continue
        scanned = [d for d in dockets if d in results]
        if not scanned:
            doc["status"] = DOC_NOT_SCANNED
        elif len(scanned) < len(dockets):
            doc["status"] = DOC_PARTIAL
        else:
            hits = sum(1 for d in dockets if results[d].get("status") == HIT)
            if any(results[d].get("status") == ERROR for d in dockets) and hits == 0:
                doc["status"] = doc_scanned_status(hits)
            else:
                doc["status"] = doc_scanned_status(hits)
    return state
