"""Tests for the multi-option Clear / Reset All dialog in CollectTab."""

from __future__ import annotations

from pathlib import Path

import pytest

from bpm_court_autoscan.gui.collect_tab import CollectTab, _ResetOptionsDialog
from bpm_court_autoscan.motion_list import KIND_DECISION, HandDown
from bpm_court_autoscan.state import (
    new_month_state,
    save_month_state,
    state_file_path,
)


pytest.importorskip("PySide6.QtWidgets")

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


def _doc(name: str) -> HandDown:
    return HandDown(
        kind=KIND_DECISION,
        date="DECEMBER 11, 2026",
        filename=name,
        url=f"https://example.test/{name}",
        date_iso="2026-12-11",
    )


def _seed_month_state(tmp_path: Path, month_key: str) -> Path:
    state_dir = tmp_path / "logs" / "state"
    state_dir.mkdir(parents=True, exist_ok=True)
    state = new_month_state(month_key)
    state["documents"]["decision.pdf"] = {"status": "Not scanned"}
    return save_month_state(state_dir, month_key, state)


def _seed_logs(tmp_path: Path) -> None:
    log_dir = tmp_path / "logs"
    log_dir.mkdir(parents=True, exist_ok=True)
    (log_dir / "later_check.csv").write_text("case,status\n1,HIT\n", encoding="utf-8")
    (log_dir / "download_abc_log.csv").write_text("case,status\n1,DOWNLOADED\n", encoding="utf-8")
    shots = log_dir / "screenshots"
    shots.mkdir(exist_ok=True)
    (shots / "scan_123_run.png").write_bytes(b"png")


def test_reset_dialog_options_defaults_and_disable(
    collect_tab: CollectTab, tmp_path: Path
) -> None:
    _seed_month_state(tmp_path, "2026-11")
    log_dir = tmp_path / "logs"
    output_dir = tmp_path / "out"
    dialog = _ResetOptionsDialog("", [], log_dir, output_dir, collect_tab)

    assert dialog.chk_screen.isChecked() is True
    assert dialog.chk_current_state.isEnabled() is False
    assert dialog.chk_all_state.isEnabled() is False
    assert dialog.selected_options() == {
        "screen": True,
        "current_state": False,
        "all_state": False,
        "logs": False,
        "screenshots": False,
        "factory_reset": False,
        "factory_delete_pdfs": False,
    }
    assert dialog.log_dir_path() == log_dir
    assert dialog.output_dir_path() == output_dir
    dialog.deleteLater()


def test_clear_screen_only_keeps_files(
    collect_tab: CollectTab, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    state_path = _seed_month_state(tmp_path, "2026-11")
    _seed_logs(tmp_path)
    collect_tab._current_month_key = "2026-11"
    collect_tab._documents = [_doc("decision.pdf")]

    class FakeDialog:
        def __init__(self, *args: object, **kwargs: object) -> None:
            pass

        def exec(self) -> int:
            return 1  # Accepted

        def selected_options(self) -> dict[str, bool]:
            return {
                "screen": True,
                "current_state": False,
                "all_state": False,
                "logs": False,
                "screenshots": False,
            }

    monkeypatch.setattr(
        "bpm_court_autoscan.gui.collect_tab._ResetOptionsDialog", FakeDialog
    )
    collect_tab.clear_screen_and_optionally_state()

    assert collect_tab._documents == []
    assert collect_tab.doc_table.rowCount() == 0
    assert collect_tab.hit_table.rowCount() == 0
    assert state_path.exists()
    assert (tmp_path / "logs" / "later_check.csv").exists()
    assert (tmp_path / "logs" / "download_abc_log.csv").exists()
    assert (tmp_path / "logs" / "screenshots" / "scan_123_run.png").exists()


def test_clear_deletes_current_month_state_only(
    collect_tab: CollectTab, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    current_path = _seed_month_state(tmp_path, "2026-11")
    other_path = _seed_month_state(tmp_path, "2026-10")
    collect_tab._current_month_key = "2026-11"

    class FakeDialog:
        def __init__(self, *args: object, **kwargs: object) -> None:
            pass

        def exec(self) -> int:
            return 1

        def selected_options(self) -> dict[str, bool]:
            return {
                "screen": False,
                "current_state": True,
                "all_state": False,
                "logs": False,
                "screenshots": False,
            }

    monkeypatch.setattr(
        "bpm_court_autoscan.gui.collect_tab._ResetOptionsDialog", FakeDialog
    )
    collect_tab.clear_screen_and_optionally_state()

    assert not current_path.exists()
    assert other_path.exists()
    assert collect_tab._state["month"] == "2026-11"


def test_clear_deletes_all_cached_month_states(
    collect_tab: CollectTab, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    current_path = _seed_month_state(tmp_path, "2026-11")
    other_path = _seed_month_state(tmp_path, "2026-10")
    collect_tab._current_month_key = "2026-11"

    class FakeDialog:
        def __init__(self, *args: object, **kwargs: object) -> None:
            pass

        def exec(self) -> int:
            return 1

        def selected_options(self) -> dict[str, bool]:
            return {
                "screen": False,
                "current_state": False,
                "all_state": True,
                "logs": False,
                "screenshots": False,
            }

    monkeypatch.setattr(
        "bpm_court_autoscan.gui.collect_tab._ResetOptionsDialog", FakeDialog
    )
    collect_tab.clear_screen_and_optionally_state()

    assert not current_path.exists()
    assert not other_path.exists()
    assert list_cached_month_keys(tmp_path / "logs" / "state") == []


def test_clear_deletes_log_csvs_and_screenshots_but_not_state(
    collect_tab: CollectTab, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    state_path = _seed_month_state(tmp_path, "2026-11")
    _seed_logs(tmp_path)
    collect_tab._current_month_key = "2026-11"

    class FakeDialog:
        def __init__(self, *args: object, **kwargs: object) -> None:
            pass

        def exec(self) -> int:
            return 1

        def selected_options(self) -> dict[str, bool]:
            return {
                "screen": False,
                "current_state": False,
                "all_state": False,
                "logs": True,
                "screenshots": True,
            }

    monkeypatch.setattr(
        "bpm_court_autoscan.gui.collect_tab._ResetOptionsDialog", FakeDialog
    )
    collect_tab.clear_screen_and_optionally_state()

    assert not (tmp_path / "logs" / "later_check.csv").exists()
    assert not (tmp_path / "logs" / "download_abc_log.csv").exists()
    assert not (tmp_path / "logs" / "screenshots" / "scan_123_run.png").exists()
    assert state_path.exists()


def test_clear_cancelled_dialog_changes_nothing(
    collect_tab: CollectTab, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    state_path = _seed_month_state(tmp_path, "2026-11")
    _seed_logs(tmp_path)
    collect_tab._current_month_key = "2026-11"
    collect_tab._documents = [_doc("decision.pdf")]

    class FakeDialog:
        def __init__(self, *args: object, **kwargs: object) -> None:
            pass

        def exec(self) -> int:
            return 0  # Rejected

    monkeypatch.setattr(
        "bpm_court_autoscan.gui.collect_tab._ResetOptionsDialog", FakeDialog
    )
    collect_tab.clear_screen_and_optionally_state()

    assert collect_tab._documents != []
    assert state_path.exists()
    assert (tmp_path / "logs" / "later_check.csv").exists()


def test_clear_no_options_selected_changes_nothing(
    collect_tab: CollectTab, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    state_path = _seed_month_state(tmp_path, "2026-11")
    collect_tab._current_month_key = "2026-11"
    collect_tab._documents = [_doc("decision.pdf")]

    class FakeDialog:
        def __init__(self, *args: object, **kwargs: object) -> None:
            pass

        def exec(self) -> int:
            return 1

        def selected_options(self) -> dict[str, bool]:
            return {
                "screen": False,
                "current_state": False,
                "all_state": False,
                "logs": False,
                "screenshots": False,
            }

    monkeypatch.setattr(
        "bpm_court_autoscan.gui.collect_tab._ResetOptionsDialog", FakeDialog
    )
    collect_tab.clear_screen_and_optionally_state()

    assert collect_tab._documents != []
    assert state_path.exists()


from bpm_court_autoscan.state import list_cached_month_keys  # noqa: E402
