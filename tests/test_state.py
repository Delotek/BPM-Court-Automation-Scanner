"""Unit tests for month state persistence, corrupt-file handling, and merge rules."""

from __future__ import annotations

import os
from pathlib import Path

import pytest

from bpm_court_autoscan.state import (
    atomic_write_bytes,
    is_docket_scanned,
    load_month_state,
    merge_document,
    merge_scan_result,
    new_month_state,
    recompute_document_statuses,
    save_month_state,
    set_docket_done,
    state_file_path,
)
from bpm_court_autoscan.settings import load_settings, save_settings
from bpm_court_autoscan.store import (
    ERROR,
    HIT,
    NO_BRIEF,
    NOT_FOUND,
    get_file_logger,
    setup_file_logging,
)


def test_atomic_save_and_load(tmp_path: Path) -> None:
    state_dir = tmp_path / "state"
    state = new_month_state("2026-12")
    merge_scan_result(
        state,
        "2023-01234",
        {"status": HIT, "titles": ["Appellant Brief"], "caption": "A v B"},
    )
    saved = save_month_state(state_dir, "2026-12", state)
    assert saved.exists()
    assert not list(state_dir.glob("*.tmp"))

    loaded, notice = load_month_state(state_dir, "2026-12")
    assert notice is None
    assert loaded["results"]["2023-01234"]["status"] == HIT
    assert loaded["results"]["2023-01234"]["titles"] == ["Appellant Brief"]


def test_corrupt_state_renamed_not_deleted(tmp_path: Path) -> None:
    state_dir = tmp_path / "state"
    state_dir.mkdir(parents=True)
    path = state_file_path(state_dir, "2026-12")
    path.write_text("{corrupt json!!!", encoding="utf-8")

    loaded, notice = load_month_state(state_dir, "2026-12")
    assert notice is not None
    assert "corrupt" in notice.lower()
    assert loaded["results"] == {}
    assert not path.exists()

    backups = list(state_dir.glob("NY_AD2_2026-12.corrupt-*.json"))
    assert len(backups) == 1
    assert backups[0].read_text(encoding="utf-8") == "{corrupt json!!!"


def test_merge_rules_rescan_and_done_survives() -> None:
    state = new_month_state("2026-12")
    merge_scan_result(
        state,
        "2023-01234",
        {"status": NO_BRIEF, "titles": [], "caption": "A v B"},
    )
    assert is_docket_scanned(state, "2023-01234") is True

    # Without rescan=True, existing result is preserved
    merge_scan_result(
        state,
        "2023-01234",
        {"status": HIT, "titles": ["New Brief"], "caption": "A v B"},
        rescan=False,
    )
    assert state["results"]["2023-01234"]["status"] == NO_BRIEF

    # Mark Done, then rescan=True: result updates, Done survives!
    set_docket_done(state, "2023-01234", True, files=["brief.pdf"])
    merge_scan_result(
        state,
        "2023-01234",
        {"status": HIT, "titles": ["Appellant Brief"], "caption": "A v B"},
        rescan=True,
    )
    assert state["results"]["2023-01234"]["status"] == HIT
    assert state["results"]["2023-01234"]["titles"] == ["Appellant Brief"]
    assert state["done"]["2023-01234"] is True
    assert state["results"]["2023-01234"]["downloaded_files"] == ["brief.pdf"]


def test_error_results_are_retryable() -> None:
    state = new_month_state("2026-12")
    merge_scan_result(state, "2023-01234", {"status": ERROR, "titles": []})

    assert is_docket_scanned(state, "2023-01234") is False
    merge_scan_result(
        state,
        "2023-01234",
        {"status": HIT, "titles": ["Appellant Brief"]},
        rescan=False,
    )
    assert state["results"]["2023-01234"]["status"] == HIT


def test_recompute_document_statuses() -> None:
    state = new_month_state("2026-12")
    merge_document(
        state,
        {
            "kind": "MOTION_LIST",
            "date": "DECEMBER 11, 2026",
            "filename": "12-11-2026_MOTION_LIST.pdf",
            "url": "https://example.invalid/12-11-2026_MOTION_LIST.pdf",
            "dockets": ["2023-0001", "2023-0002"],
        },
    )
    recompute_document_statuses(state)
    assert state["documents"]["12-11-2026_MOTION_LIST.pdf"]["status"] == "Not scanned"

    merge_scan_result(state, "2023-0001", {"status": HIT, "titles": ["Brief"]})
    recompute_document_statuses(state)
    assert state["documents"]["12-11-2026_MOTION_LIST.pdf"]["status"] == "Partially scanned"

    merge_scan_result(state, "2023-0002", {"status": NOT_FOUND, "titles": []})
    recompute_document_statuses(state)
    assert (
        state["documents"]["12-11-2026_MOTION_LIST.pdf"]["status"]
        == "Scanned — 1 cases with briefs"
    )


def test_atomic_write_bytes_success(tmp_path: Path) -> None:
    target = tmp_path / "subdir" / "brief.pdf"
    saved = atomic_write_bytes(target, b"%PDF-1.4 payload")
    assert saved == target
    assert target.read_bytes() == b"%PDF-1.4 payload"
    assert not list(target.parent.glob("*.tmp"))
    assert not list(target.parent.glob(".*_*.tmp"))


def test_atomic_write_bytes_overwrites_existing(tmp_path: Path) -> None:
    target = tmp_path / "brief.pdf"
    target.write_bytes(b"stale content")
    atomic_write_bytes(target, b"%PDF-1.4 fresh content")
    assert target.read_bytes() == b"%PDF-1.4 fresh content"
    assert not list(tmp_path.glob("*.tmp"))


def test_atomic_write_bytes_cleans_temp_on_failure(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    target = tmp_path / "brief.pdf"
    real_replace = os.replace

    def failing_replace(src: object, dst: object) -> None:
        assert Path(str(src)).exists()  # temp file still present at failure time
        raise OSError("simulated replace failure")

    monkeypatch.setattr(
        "bpm_court_autoscan.state.os.replace", failing_replace
    )
    with pytest.raises(OSError, match="simulated replace failure"):
        atomic_write_bytes(target, b"%PDF-1.4 payload")
    assert not target.exists()
    assert list(tmp_path.iterdir()) == []
    monkeypatch.setattr("bpm_court_autoscan.state.os.replace", real_replace)


def test_setup_file_logging_writes_app_log_under_log_dir(
    tmp_path: Path,
) -> None:
    from logging.handlers import RotatingFileHandler

    config = {"output": {"log_dir": str(tmp_path / "logs")}}
    logger = setup_file_logging(config)
    saved = [
        h for h in logger.handlers if isinstance(h, RotatingFileHandler)
    ]
    for h in saved:
        logger.removeHandler(h)
    try:
        logger = setup_file_logging(config)
        logger.info("SCAN_EVENT: test message")
    finally:
        for h in list(logger.handlers):
            if isinstance(h, RotatingFileHandler):
                logger.removeHandler(h)
                h.close()
        for h in saved:
            logger.addHandler(h)
            h.flush()

    for handler in logger.handlers:
        handler.flush()
    log_file = tmp_path / "logs" / "app.log"
    assert log_file.exists()
    content = log_file.read_text(encoding="utf-8")
    assert "SCAN_EVENT: test message" in content
    assert "INFO" in content


def test_setup_file_logging_is_idempotent(tmp_path: Path) -> None:
    from logging.handlers import RotatingFileHandler

    config = {"output": {"log_dir": str(tmp_path / "logs")}}
    logger = setup_file_logging(config)
    count_before = sum(
        1 for h in logger.handlers if isinstance(h, RotatingFileHandler)
    )
    assert count_before == 1

    setup_file_logging(config)
    count_after = sum(
        1 for h in logger.handlers if isinstance(h, RotatingFileHandler)
    )
    assert count_after == 1


def test_get_file_logger_returns_same_logger() -> None:
    logger = get_file_logger()
    import logging

    assert logger is logging.getLogger("bpm_court_autoscan")


def test_settings_have_no_engine_key(tmp_path: Path) -> None:
    path = tmp_path / "settings.json"
    first, notice = load_settings(path)
    assert notice is None
    assert "browser_engine" not in first
    first["browser_engine"] = "patchright"
    save_settings(first, path)
    loaded, _ = load_settings(path)
    assert loaded.get("browser_engine") is None
