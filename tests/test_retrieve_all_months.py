"""Tests for background month retrieval (no browser, no network)."""

from __future__ import annotations

import threading
from pathlib import Path
from typing import Any

import pytest

from bpm_court_autoscan.collect import retrieve_all_months_documents
from bpm_court_autoscan.motion_list import KIND_DECISION, KIND_MOTION_LIST, HandDown
from bpm_court_autoscan.state import load_month_state


class FakeRetrievalAdapter:
    """Adapter whose list_all_months_documents returns canned documents."""

    def __init__(self, grouped: dict[str, list[HandDown]]) -> None:
        self._grouped = grouped

    def __enter__(self) -> FakeRetrievalAdapter:
        return self

    def __exit__(self, exc_type: Any, exc: Any, tb: Any) -> None:
        return None

    def list_all_months_documents(self) -> dict[str, list[HandDown]]:
        return self._grouped


def _doc(kind: str, name: str) -> HandDown:
    return HandDown(
        kind=kind,
        date="DECEMBER 11, 2026",
        filename=name,
        url=f"https://example.test/{name}",
        date_iso="2026-12-11",
    )


def _config(tmp_path: Path) -> dict[str, Any]:
    return {
        "output": {
            "dir": str(tmp_path / "output"),
            "log_dir": str(tmp_path / "logs"),
        },
    }


def _state_dir(tmp_path: Path) -> Path:
    return tmp_path / "logs" / "state"


def test_retrieval_does_not_fail_on_missing_state_dir_key(tmp_path: Path) -> None:
    config = _config(tmp_path)
    assert "state_dir" not in config
    adapter = FakeRetrievalAdapter(
        {"2026-12": [_doc(KIND_DECISION, "d1.pdf"), _doc(KIND_MOTION_LIST, "m1.pdf")]}
    )

    saved = retrieve_all_months_documents(config, adapter=adapter)

    assert set(saved) == {"2026-12"}
    assert (_state_dir(tmp_path) / "NY_AD2_2026-12.json").exists()


def test_retrieval_saves_results_to_existing_state_directory(tmp_path: Path) -> None:
    config = _config(tmp_path)
    state_dir = _state_dir(tmp_path)
    state_dir.mkdir(parents=True)
    preexisting = load_month_state(state_dir, "2026-11")[0]
    preexisting["done"]["2023-0001"] = True
    from bpm_court_autoscan.state import save_month_state

    save_month_state(state_dir, "2026-11", preexisting)
    adapter = FakeRetrievalAdapter(
        {
            "2026-11": [_doc(KIND_DECISION, "old.pdf"), _doc(KIND_MOTION_LIST, "old_m.pdf")],
            "2026-12": [_doc(KIND_DECISION, "new.pdf"), _doc(KIND_MOTION_LIST, "new_m.pdf")],
        }
    )

    saved = retrieve_all_months_documents(config, adapter=adapter)

    assert set(saved) == {"2026-11", "2026-12"}
    reloaded, _notice = load_month_state(state_dir, "2026-11")
    assert "old.pdf" in reloaded["documents"]
    assert reloaded["done"]["2023-0001"] is True


def test_retrieval_handles_motion_list_and_decision_categories(tmp_path: Path) -> None:
    config = _config(tmp_path)
    adapter = FakeRetrievalAdapter(
        {
            "2026-12": [
                _doc(KIND_MOTION_LIST, "motion.pdf"),
                _doc(KIND_DECISION, "decision.pdf"),
            ]
        }
    )

    saved = retrieve_all_months_documents(config, adapter=adapter)

    state = saved["2026-12"]
    kinds = {doc["kind"] for doc in state["documents"].values()}
    assert kinds == {KIND_MOTION_LIST, KIND_DECISION}


def test_month_not_marked_complete_when_motion_list_missing(tmp_path: Path) -> None:
    config = _config(tmp_path)
    adapter = FakeRetrievalAdapter({"2026-12": [_doc(KIND_DECISION, "decision.pdf")]})

    saved = retrieve_all_months_documents(config, adapter=adapter)

    state = saved["2026-12"]
    assert state["retrieval"]["status"] == "incomplete"
    assert state["retrieval"]["complete"] is False
    assert "motion list" in state["retrieval"]["error"]
    assert state["documents"]["decision.pdf"]["kind"] == KIND_DECISION


def test_month_not_marked_complete_when_decision_missing(tmp_path: Path) -> None:
    config = _config(tmp_path)
    adapter = FakeRetrievalAdapter({"2026-12": [_doc(KIND_MOTION_LIST, "motion.pdf")]})

    saved = retrieve_all_months_documents(config, adapter=adapter)

    state = saved["2026-12"]
    assert state["retrieval"]["status"] == "incomplete"
    assert "decision" in state["retrieval"]["error"]


def test_month_marked_complete_when_both_categories_present(tmp_path: Path) -> None:
    config = _config(tmp_path)
    adapter = FakeRetrievalAdapter(
        {"2026-12": [_doc(KIND_MOTION_LIST, "motion.pdf"), _doc(KIND_DECISION, "decision.pdf")]}
    )

    saved = retrieve_all_months_documents(config, adapter=adapter)

    state = saved["2026-12"]
    assert state["retrieval"]["status"] == "complete"
    assert state["retrieval"]["complete"] is True


def test_stop_event_prevents_further_month_processing(tmp_path: Path) -> None:
    config = _config(tmp_path)
    adapter = FakeRetrievalAdapter(
        {
            "2026-11": [_doc(KIND_DECISION, "a.pdf"), _doc(KIND_MOTION_LIST, "b.pdf")],
            "2026-12": [_doc(KIND_DECISION, "c.pdf"), _doc(KIND_MOTION_LIST, "d.pdf")],
        }
    )
    stop_event = threading.Event()
    logs: list[str] = []

    def stop_after_first_state(_state: dict[str, Any]) -> None:
        stop_event.set()

    saved = retrieve_all_months_documents(
        config,
        adapter=adapter,
        stop_event=stop_event,
        on_log=logs.append,
        on_state_updated=stop_after_first_state,
    )

    assert set(saved) == {"2026-11"}
    assert any("stopped" in msg for msg in logs)
    assert (_state_dir(tmp_path) / "NY_AD2_2026-12.json").exists() is False
