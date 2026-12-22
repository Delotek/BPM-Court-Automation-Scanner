"""Focused tests for manual month-selection behavior in CollectTab."""

from __future__ import annotations

from pathlib import Path

import pytest

import bpm_court_autoscan.gui.collect_tab as collect_tab_module
from bpm_court_autoscan.gui.collect_tab import CollectTab
from bpm_court_autoscan.motion_list import (
    KIND_DECISION,
    KIND_MOTION_LIST,
    HandDown,
    MonthOption,
)
from bpm_court_autoscan.state import (
    new_month_state,
    save_month_state,
    set_retrieval,
)


pytest.importorskip("PySide6.QtWidgets")

from PySide6.QtCore import QItemSelectionModel  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402


def _get_or_create_app() -> QApplication:
    app = QApplication.instance()
    if app is None:
        try:
            app = QApplication([])
        except Exception as exc:
            pytest.skip(f"No display available for Qt GUI tests: {exc}")
    assert isinstance(app, QApplication)
    return app


@pytest.fixture()
def collect_tab(tmp_path: Path) -> CollectTab:
    app = _get_or_create_app()
    config = {
        "output": {
            "dir": str(tmp_path / "out"),
            "log_dir": str(tmp_path / "logs"),
        },
    }
    tab = CollectTab(config, lambda msg: None)
    yield tab
    tab.deleteLater()
    app.processEvents()


def _month(year: int, month: int) -> MonthOption:
    return MonthOption(
        label=f"{year}-{month:02d} Month",
        year=year,
        month=month,
        url="https://example.test/handdowns",
    )


def _doc(name: str) -> HandDown:
    return HandDown(
        kind=KIND_DECISION,
        date="DECEMBER 11, 2026",
        filename=name,
        url=f"https://example.test/{name}",
        date_iso="2026-12-11",
    )


def _state_document(doc: HandDown) -> dict[str, object]:
    return {
        "kind": doc.kind,
        "date": doc.date,
        "date_iso": doc.date_iso,
        "filename": doc.filename,
        "url": doc.url,
        "status": doc.status,
        "dockets": doc.dockets,
    }


def test_months_loaded_keeps_placeholder_without_loading_table(
    collect_tab: CollectTab,
) -> None:
    collect_tab._on_months_loaded([_month(2026, 12), _month(2026, 11)])

    assert collect_tab.month_combo.count() == 2
    assert collect_tab.month_combo.currentIndex() == -1
    assert collect_tab.month_combo.placeholderText() == "Select Month & Year..."
    assert collect_tab.current_month_key() == ""
    assert collect_tab.doc_table.rowCount() == 0
    assert collect_tab.start_scan_btn.isEnabled() is False
    assert collect_tab.open_month_btn.isEnabled() is True


def test_months_loaded_clears_previous_documents_and_state(
    collect_tab: CollectTab, tmp_path: Path
) -> None:
    state_dir = tmp_path / "logs" / "state"
    state_dir.mkdir(parents=True, exist_ok=True)
    old_state = new_month_state("2026-11")
    old_state["documents"]["old.pdf"] = {"status": "Not scanned"}
    save_month_state(state_dir, "2026-11", old_state)

    collect_tab._current_month_key = "2026-11"
    collect_tab._documents = [_doc("old.pdf")]

    collect_tab._on_months_loaded([_month(2026, 12)])

    assert collect_tab.current_month_key() == ""
    assert collect_tab._documents == []
    assert collect_tab._state["month"] == ""
    assert collect_tab.doc_table.rowCount() == 0


def test_cached_month_selection_loads_from_local_storage_without_browser(
    collect_tab: CollectTab, tmp_path: Path
) -> None:
    state_dir = tmp_path / "logs" / "state"
    state_dir.mkdir(parents=True, exist_ok=True)
    cached = new_month_state("2026-11")
    cached["documents"]["decision.pdf"] = {
        "kind": KIND_DECISION,
        "date": "DECEMBER 11, 2026",
        "filename": "decision.pdf",
        "url": "https://example.test/decision.pdf",
        "date_iso": "2026-12-11",
        "status": "Not scanned",
        "dockets": [],
    }
    set_retrieval(cached, "complete")
    save_month_state(state_dir, "2026-11", cached)

    collect_tab._on_months_loaded([_month(2026, 12), _month(2026, 11)])

    browser_launches: list[object] = []
    collect_tab._load_documents_for_month = browser_launches.append  # type: ignore[method-assign]
    statuses: list[str] = []
    collect_tab._on_status = statuses.append  # type: ignore[method-assign]

    collect_tab._on_month_changed(1)

    assert collect_tab.current_month_key() == "2026-11"
    assert collect_tab._documents == []
    assert collect_tab.doc_table.rowCount() == 1
    assert collect_tab.doc_table.item(0, 2).text() == "decision.pdf"
    assert collect_tab.start_scan_btn.isEnabled() is False  # enables on row selection
    assert browser_launches == []
    assert statuses[-1] == "November 2026 loaded from local storage."


MISSING_CACHE_MESSAGE = (
    "No locally cached documents are available for this month. "
    "Connect to the court website and complete background retrieval first."
)


def test_uncached_month_selection_never_launches_browser(
    collect_tab: CollectTab, tmp_path: Path
) -> None:
    collect_tab._on_months_loaded([_month(2026, 12)])

    loaded: list[object] = []
    collect_tab._load_documents_for_month = loaded.append  # type: ignore[method-assign]
    statuses: list[str] = []
    collect_tab._on_status = statuses.append  # type: ignore[method-assign]

    collect_tab._on_month_changed(0)

    assert collect_tab.current_month_key() == "2026-12"
    assert loaded == []
    assert collect_tab.doc_table.rowCount() == 0
    assert statuses[-1] == MISSING_CACHE_MESSAGE


def test_incomplete_month_selection_shows_records_without_browser(
    collect_tab: CollectTab, tmp_path: Path
) -> None:
    state_dir = tmp_path / "logs" / "state"
    state_dir.mkdir(parents=True, exist_ok=True)
    incomplete = new_month_state("2026-11")
    incomplete["documents"]["decision.pdf"] = {
        "kind": KIND_DECISION,
        "date": "DECEMBER 11, 2026",
        "filename": "decision.pdf",
        "url": "https://example.test/decision.pdf",
        "date_iso": "2026-12-11",
        "status": "Not scanned",
        "dockets": [],
    }
    set_retrieval(incomplete, "incomplete", error="no motion list")
    save_month_state(state_dir, "2026-11", incomplete)

    collect_tab._on_months_loaded([_month(2026, 12), _month(2026, 11)])

    loaded: list[object] = []
    collect_tab._load_documents_for_month = loaded.append  # type: ignore[method-assign]
    statuses: list[str] = []
    collect_tab._on_status = statuses.append  # type: ignore[method-assign]

    collect_tab._on_month_changed(1)

    assert collect_tab.current_month_key() == "2026-11"
    assert loaded == []
    assert collect_tab.doc_table.rowCount() == 1
    assert statuses[-1] == (
        "November 2026 loaded from local storage — background retrieval "
        "for this month is incomplete."
    )


def test_placeholder_selection_clears_table(collect_tab: CollectTab) -> None:
    collect_tab._on_months_loaded([_month(2026, 12)])
    collect_tab._on_month_changed(0)
    assert collect_tab.current_month_key() == "2026-12"

    collect_tab._on_month_changed(-1)

    assert collect_tab.current_month_key() == ""
    assert collect_tab.doc_table.rowCount() == 0
    assert collect_tab.start_scan_btn.isEnabled() is False


def test_start_scan_blocked_without_month_selection(collect_tab: CollectTab) -> None:
    collect_tab._on_months_loaded([_month(2026, 12)])

    status: list[str] = []
    collect_tab._on_status = status.append
    collect_tab.start_scan()

    assert "Select a month" in status[0]


def test_start_scan_enablement_tracks_selected_document_and_busy_state(
    collect_tab: CollectTab,
) -> None:
    assert collect_tab.start_scan_btn.isEnabled() is False

    collect_tab._on_months_loaded([_month(2026, 12)])
    collect_tab._on_month_changed(0)
    assert collect_tab.start_scan_btn.isEnabled() is False

    doc = _doc("decision.pdf")
    collect_tab._documents = [doc]
    state = new_month_state("2026-12")
    state["documents"][doc.filename] = {
        "kind": doc.kind,
        "date": doc.date,
        "date_iso": doc.date_iso,
        "filename": doc.filename,
        "status": "Not scanned",
    }
    collect_tab._state = state
    collect_tab._refresh_doc_table()
    assert collect_tab.doc_table.rowCount() == 1
    assert collect_tab.start_scan_btn.isEnabled() is False

    collect_tab.doc_table.selectRow(0)
    assert collect_tab.start_scan_btn.isEnabled() is True

    collect_tab._set_busy_ui(True)
    assert collect_tab.start_scan_btn.isEnabled() is False
    collect_tab._set_busy_ui(False)
    assert collect_tab.start_scan_btn.isEnabled() is True

    collect_tab.doc_table.clearSelection()
    assert collect_tab.start_scan_btn.isEnabled() is False

    collect_tab._manual_dockets = ["2023-01234"]
    collect_tab._refresh_all_views()
    assert collect_tab.start_scan_btn.isEnabled() is True
    collect_tab._manual_dockets = None
    collect_tab._refresh_all_views()
    assert collect_tab.start_scan_btn.isEnabled() is False


def test_cached_month_single_row_selection_resolves_handdown(
    collect_tab: CollectTab, tmp_path: Path
) -> None:
    doc = _doc("cached-decision.pdf")
    cached = new_month_state("2026-12")
    cached["documents"][doc.filename] = _state_document(doc)
    save_month_state(tmp_path / "logs" / "state", "2026-12", cached)

    collect_tab._on_months_loaded([_month(2026, 12)])
    collect_tab._on_month_changed(0)

    assert collect_tab._documents == []
    assert collect_tab.doc_table.rowCount() == 1
    collect_tab.doc_table.selectRow(0)

    assert collect_tab.start_scan_btn.isEnabled() is True
    assert collect_tab._selected_handdowns() == [doc]


def test_cached_multi_row_selection_passes_resolved_handdowns_to_scan_worker(
    collect_tab: CollectTab,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    decision = _doc("decision.pdf")
    motion = HandDown(
        kind=KIND_MOTION_LIST,
        date="DECEMBER 10, 2026",
        filename="motion.pdf",
        url="https://example.test/motion.pdf",
        date_iso="2026-12-10",
        dockets=["2023-01234"],
    )
    second_decision = HandDown(
        kind=KIND_DECISION,
        date="DECEMBER 9, 2026",
        filename="second-decision.pdf",
        url="https://example.test/second-decision.pdf",
        date_iso="2026-12-09",
    )
    cached = new_month_state("2026-12")
    cached["documents"][decision.filename] = _state_document(decision)
    cached["documents"][motion.filename] = _state_document(motion)
    cached["documents"][second_decision.filename] = _state_document(second_decision)
    save_month_state(tmp_path / "logs" / "state", "2026-12", cached)

    collect_tab._on_months_loaded([_month(2026, 12)])
    collect_tab._on_month_changed(0)
    selection = collect_tab.doc_table.selectionModel()
    row_selection = (
        QItemSelectionModel.SelectionFlag.Select
        | QItemSelectionModel.SelectionFlag.Rows
    )
    selection.select(collect_tab.doc_table.model().index(0, 0), row_selection)
    selection.select(collect_tab.doc_table.model().index(1, 1), row_selection)
    selection.select(collect_tab.doc_table.model().index(2, 2), row_selection)

    captured: dict[str, object] = {}

    def fake_make_scan_worker(**kwargs: object) -> object:
        captured.update(kwargs)
        return "worker"

    started: list[tuple[object, object, str]] = []
    monkeypatch.setattr(
        collect_tab_module, "make_scan_worker", fake_make_scan_worker
    )
    monkeypatch.setattr(
        collect_tab,
        "_start_worker",
        lambda worker, callback, mode: started.append((worker, callback, mode)),
    )

    assert collect_tab.start_scan_btn.isEnabled() is True
    collect_tab.start_scan()

    assert captured["month_key"] == "2026-12"
    assert captured["selected_documents"] == [decision, motion, second_decision]
    assert started[0][0] == "worker"
    assert started[0][2] == "scanning"


def test_cached_fallback_resolves_selected_filename_missing_from_documents(
    collect_tab: CollectTab, tmp_path: Path
) -> None:
    decision = _doc("decision.pdf")
    motion = HandDown(
        kind=KIND_MOTION_LIST,
        date="DECEMBER 10, 2026",
        filename="motion.pdf",
        url="https://example.test/motion.pdf",
        date_iso="2026-12-10",
    )
    cached = new_month_state("2026-12")
    cached["documents"][decision.filename] = _state_document(decision)
    cached["documents"][motion.filename] = _state_document(motion)
    save_month_state(tmp_path / "logs" / "state", "2026-12", cached)

    collect_tab._on_months_loaded([_month(2026, 12)])
    collect_tab._on_month_changed(0)
    collect_tab._documents = [decision]
    selection = collect_tab.doc_table.selectionModel()
    row_selection = (
        QItemSelectionModel.SelectionFlag.Select
        | QItemSelectionModel.SelectionFlag.Rows
    )
    selection.select(collect_tab.doc_table.model().index(0, 0), row_selection)
    selection.select(collect_tab.doc_table.model().index(1, 2), row_selection)

    assert collect_tab._selected_handdowns() == [decision, motion]


def test_manual_docket_list_enables_scan_without_document_selection(
    collect_tab: CollectTab,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    collect_tab._on_months_loaded([_month(2026, 12)])
    collect_tab._on_month_changed(0)
    docket_file = tmp_path / "dockets.txt"
    docket_file.write_text("2023-01234\n", encoding="utf-8")
    monkeypatch.setattr(
        "bpm_court_autoscan.gui.collect_tab.QFileDialog.getOpenFileName",
        lambda *_args, **_kwargs: (str(docket_file), ""),
    )

    collect_tab.on_load_manual_dockets()

    assert collect_tab._manual_dockets == ["2023-01234"]
    assert collect_tab.start_scan_btn.isEnabled() is True


def test_clear_connection_resets_dropdown_table_and_state(collect_tab: CollectTab) -> None:
    collect_tab._on_months_loaded([_month(2026, 12)])
    collect_tab._on_month_changed(0)
    collect_tab._documents = [_doc("dec.pdf")]

    collect_tab.clear_connection()

    assert collect_tab.month_combo.count() == 0
    assert collect_tab.month_combo.currentIndex() == -1
    assert collect_tab._months == []
    assert collect_tab.current_month_key() == ""
    assert collect_tab._documents == []
    assert collect_tab._state["month"] == ""
    assert collect_tab.doc_table.rowCount() == 0
    assert collect_tab.hit_table.rowCount() == 0
    assert collect_tab.open_month_btn.isEnabled() is False
    assert collect_tab.start_scan_btn.isEnabled() is False


def test_current_month_key_returns_empty_without_selection(
    collect_tab: CollectTab,
) -> None:
    assert collect_tab.current_month_key() == ""


def test_startup_loads_cached_months_without_browser_or_network(
    tmp_path: Path,
) -> None:
    app = _get_or_create_app()
    state_dir = tmp_path / "logs" / "state"
    state_dir.mkdir(parents=True, exist_ok=True)
    cached = new_month_state("2026-11")
    cached["documents"]["decision.pdf"] = {
        "kind": KIND_DECISION,
        "date": "DECEMBER 11, 2026",
        "filename": "decision.pdf",
        "url": "https://example.test/decision.pdf",
        "date_iso": "2026-12-11",
        "status": "Not scanned",
        "dockets": [],
    }
    save_month_state(state_dir, "2026-11", cached)
    (state_dir / "unrelated.json").write_text("{}", encoding="utf-8")

    config = {
        "output": {
            "dir": str(tmp_path / "out"),
            "log_dir": str(tmp_path / "logs"),
        },
    }

    workers: list[object] = []
    original_start = CollectTab._start_worker

    def _spy_start(self: CollectTab, worker: object, callback: object) -> None:
        workers.append(worker)
        original_start(self, worker, callback)  # type: ignore[arg-type]

    CollectTab._start_worker = _spy_start  # type: ignore[method-assign]
    try:
        tab = CollectTab(config, lambda msg: None)
    finally:
        CollectTab._start_worker = original_start  # type: ignore[method-assign]

    try:
        assert len(tab._months) == 1
        assert tab._months[0].month_key == "2026-11"
        assert tab.month_combo.count() == 1
        assert tab.month_combo.currentIndex() == -1
        assert tab.month_combo.placeholderText() == "Select Month & Year..."
        assert tab.current_month_key() == ""
        assert tab.doc_table.rowCount() == 0
        assert tab.start_scan_btn.isEnabled() is False
        assert tab.open_month_btn.isEnabled() is True
        assert workers == []
    finally:
        tab.deleteLater()
        app.processEvents()


def test_startup_with_no_cached_months_leaves_dropdown_empty(
    tmp_path: Path,
) -> None:
    app = _get_or_create_app()
    config = {
        "output": {
            "dir": str(tmp_path / "out"),
            "log_dir": str(tmp_path / "logs"),
        },
    }

    tab = CollectTab(config, lambda msg: None)
    try:
        assert tab._months == []
        assert tab.month_combo.count() == 0
        assert tab.month_combo.currentIndex() == -1
        assert tab.current_month_key() == ""
        assert tab.doc_table.rowCount() == 0
        assert tab.open_month_btn.isEnabled() is False
    finally:
        tab.deleteLater()
        app.processEvents()
