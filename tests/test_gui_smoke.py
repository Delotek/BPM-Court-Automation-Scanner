"""GUI smoke tests (skipped automatically if no display is available)."""

from __future__ import annotations

import time
from pathlib import Path
from types import SimpleNamespace

import pytest
from PySide6.QtGui import QStandardItemModel
from PySide6.QtWidgets import QApplication, QComboBox, QLabel

from bpm_court_autoscan.gui.collect_tab import _format_month_key_for_display
import bpm_court_autoscan.gui.main_window as main_window_module
from bpm_court_autoscan import __version__
from bpm_court_autoscan.gui.main_window import MainWindow
from bpm_court_autoscan.gui.settings_dialog import SettingsDialog
from bpm_court_autoscan.gui.theme import apply_dark_theme


def test_month_key_is_formatted_for_display() -> None:
    assert _format_month_key_for_display("2026-11") == "November 2026"


def _get_or_create_app() -> QApplication:
    app = QApplication.instance()
    if app is None:
        try:
            app = QApplication([])
        except Exception as exc:
            pytest.skip(f"No display available for Qt GUI smoke test: {exc}")
    assert isinstance(app, QApplication)
    return app


def test_settings_dialog_has_output_and_log_folders() -> None:
    _get_or_create_app()
    dialog = SettingsDialog({})

    assert dialog.output_dir_edit.text() != ""
    assert dialog.log_dir_edit.text() != ""
    assert dialog.updated_settings({})["output_dir"] != ""
    assert dialog.updated_settings({})["log_dir"] != ""
    dialog.close()


def test_dialog_has_no_engine_selector() -> None:
    _get_or_create_app()
    dialog = SettingsDialog({})
    assert not hasattr(dialog, "browser_engine_combo")
    assert "browser_engine" not in dialog.updated_settings({})
    dialog.close()


def test_dialog_round_trips_remaining_settings(tmp_path: Path) -> None:
    _get_or_create_app()
    dialog = SettingsDialog({"browser_engine": "patchright"})
    result = dialog.updated_settings({"last_court": "Kings"})
    assert result["last_court"] == "Kings"
    assert "browser_engine" not in result
    dialog.close()


def test_apply_settings_does_not_accept_engine_setting(tmp_path: Path) -> None:
    app = _get_or_create_app()
    window = MainWindow(settings_path=tmp_path / "settings.json")
    try:
        window.user_settings = {"browser_engine": "patchright"}
        window._apply_user_settings_to_config()
        assert "engine" not in window.config["browser"]
    finally:
        window.close()
        app.processEvents()


def test_dialog_has_no_browser_channel_selector() -> None:
    _get_or_create_app()
    dialog = SettingsDialog(
        {
            "output_dir": "C:/briefs",
            "log_dir": "C:/logs",
            "browser_channel": "msedge",
        }
    )
    try:
        assert not hasattr(dialog, "browser_channel_combo")
        assert dialog.findChildren(QComboBox) == []
        labels = [lbl.text() for lbl in dialog.findChildren(QLabel)]
        assert "Browser:" not in labels
        assert "Configure output folders for scanning." in labels
        assert dialog.output_dir_edit.text() == "C:/briefs"
        assert dialog.log_dir_edit.text() == "C:/logs"
        updated = dialog.updated_settings({})
        assert updated["output_dir"] == "C:/briefs"
        assert updated["log_dir"] == "C:/logs"
        assert "browser_channel" not in updated
        # Dialog height fits tightly around the remaining rows.
        assert dialog.height() == dialog.sizeHint().height()
    finally:
        dialog.close()


def test_apply_settings_ignores_stale_browser_channel(tmp_path: Path) -> None:
    app = _get_or_create_app()
    window = MainWindow(settings_path=tmp_path / "settings.json")
    try:
        assert window.config["browser"]["channel"] == "chrome"
        for stale in ("msedge", "chromium"):
            window.user_settings = {"browser_channel": stale}
            window._apply_user_settings_to_config()
            assert window.config["browser"]["channel"] == "chrome"
    finally:
        window.close()
        app.processEvents()


def test_scan_log_expand_opens_full_log_in_icon_button_dialog(
    tmp_path: Path,
) -> None:
    app = _get_or_create_app()
    window = MainWindow(settings_path=tmp_path / "settings.json")
    try:
        window.show()
        app.processEvents()
        message = "Expanded log test entry\ncontinued detail"
        window.collect_tab.append_log(message, "PROCESSING")
        log_lines = window.collect_tab.scan_log.toPlainText().splitlines()
        assert log_lines[-4:] == [
            "[PROCESSING]",
            "Expanded log test entry",
            "continued detail",
            window.collect_tab.LOG_SEPARATOR,
        ]
        window.collect_tab.append_log("Follow-up log entry", "SUCCESS")
        log_lines = window.collect_tab.scan_log.toPlainText().splitlines()
        assert log_lines[-4:] == [
            "",
            "[SUCCESS]",
            "Follow-up log entry",
            window.collect_tab.LOG_SEPARATOR,
        ]
        window.collect_tab._append_worker_log("Scan finished. 1 cases have briefs.")
        log_lines = window.collect_tab.scan_log.toPlainText().splitlines()
        assert log_lines[-3:] == [
            "[SUCCESS]",
            "Scan finished. 1 cases have briefs.",
            window.collect_tab.LOG_SEPARATOR,
        ]
        window.collect_tab._append_worker_log("Docket 1: Error during scan — timeout")
        log_lines = window.collect_tab.scan_log.toPlainText().splitlines()
        assert log_lines[-3:] == [
            "[ERROR]",
            "Docket 1: Error during scan — timeout",
            window.collect_tab.LOG_SEPARATOR,
        ]

        assert window.collect_tab.expand_log_btn.text() == ""
        assert not window.collect_tab.expand_log_btn.icon().isNull()
        assert window.collect_tab.expand_log_btn.toolTip() == "Expand Scan Log"
        window.collect_tab.expand_log_btn.click()
        app.processEvents()

        dialog = window.collect_tab._expanded_log_dialog
        assert dialog is not None
        assert dialog.isVisible()
        assert message in dialog.log_view.toPlainText()
    finally:
        window.close()
        app.processEvents()


def test_scan_progress_dashboard_tracks_worker_updates(
    tmp_path: Path,
) -> None:
    app = _get_or_create_app()
    window = MainWindow(settings_path=tmp_path / "settings.json")
    try:
        collect = window.collect_tab
        collect._state = {
            "documents": {},
            "results": {
                "2023-01234": {"status": "HIT", "brief_count": 2},
                "2024-05678": {"status": "NO_BRIEF", "brief_count": 0},
            },
        }
        collect._start_run_tracking("scanning")
        collect._run_started_at = time.monotonic() - 10
        collect._on_worker_progress(1, 2, "2023-01234")

        assert collect.scan_status_label.text() == "Scanning (50%)"
        # When no rows selected, fall back to global scan progress (1 of 2 done)
        assert collect.detail_progress_bar.maximum() == 2
        assert collect.detail_progress_bar.value() == 1
        # progress_bar tracks global worker state
        assert collect.progress_bar.maximum() == 2
        assert collect.progress_bar.value() == 1
        assert collect.progress_count_label.text() == "1 of 2"
        assert collect.progress_docket_label.text() == "2023-01234"
        # Falls back to global progress instead of zeroing out
        assert "1 of 2 cases done • 50%" in collect.detail_progress_caption.text()
        assert "2023-01234" in collect.current_activity_label.text()
        # Falls back to all results when nothing selected: 1 HIT saved
        assert collect.pill_briefs.text() == "1 Saved"
        assert collect.pill_scanned.text() == "1 No Match"
        assert collect.pill_remaining.text() == "1 Left"
        assert collect.pill_elapsed.toolTip() == "Elapsed processing time"
    finally:
        window.close()
        app.processEvents()


def test_zero_pdf_cases_show_in_results_table(
    tmp_path: Path,
) -> None:
    """NO_BRIEF cases should appear in Matched Cases table with brief_count '0'."""
    app = _get_or_create_app()
    window = MainWindow(settings_path=tmp_path / "settings.json")
    try:
        collect = window.collect_tab
        collect._state = {
            "documents": {},
            "results": {
                "2023-01234": {"status": "HIT", "brief_count": 2, "titles": ["Brief 1", "Brief 2"], "source_date": "2023-01-15"},
                "2024-05678": {"status": "NO_BRIEF", "brief_count": 0, "titles": [], "source_date": "2024-02-20"},
            },
        }
        # Manually trigger the refresh
        collect._refresh_hit_table()
        app.processEvents()

        # Expect 2 rows: one HIT, one NO_BRIEF
        assert collect.hit_table.rowCount() == 2

        # Row 0: HIT docket
        assert collect.hit_table.item(0, 4).text() == "2023-01234"
        assert collect.hit_table.item(0, 5).text() == "2"  # Brief PDFs = 2

        # Row 1: NO_BRIEF docket - should show "0" in Brief PDFs column
        assert collect.hit_table.item(1, 4).text() == "2024-05678"
        assert collect.hit_table.item(1, 5).text() == "0"  # Brief PDFs = 0

        # Brief Documents column should be empty for NO_BRIEF
        assert collect.hit_table.item(1, 6).text() == ""
    finally:
        window.close()
        app.processEvents()


def test_gui_window_builds_with_theme_tabs_and_courts(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    app = _get_or_create_app()
    apply_dark_theme(app)

    class FakeSignal:
        def __init__(self) -> None:
            self._slots = []

        def connect(self, slot) -> None:
            self._slots.append(slot)

        def emit(self, *args) -> None:
            for slot in self._slots:
                slot(*args)

    class FakeConnectWorker:
        instances = []

        def __init__(self, config, parent=None) -> None:
            self.config = config
            self.parent = parent
            self.months_loaded = FakeSignal()
            self.log_message = FakeSignal()
            self.state_updated = FakeSignal()
            self.failed = FakeSignal()
            self.browser_closed = FakeSignal()
            self.verification_required = FakeSignal()
            self.verification_cleared = FakeSignal()
            self.finished = FakeSignal()
            self.running = False
            self.disconnect_requested = False

            self.instances.append(self)

        def start(self) -> None:
            self.running = True

        def isRunning(self) -> bool:
            return self.running

        def request_disconnect(self) -> None:
            self.disconnect_requested = True

        def wait(self, _timeout: int) -> bool:
            self.running = False
            return True

    monkeypatch.setattr(
        main_window_module, "ConnectBrowserWorker", FakeConnectWorker
    )
    settings_path = tmp_path / "settings.json"
    window = MainWindow(settings_path=settings_path)
    try:
        window.show()
        app.processEvents()
        assert window.windowTitle() == "BPM Court AutoScan"
        version_lbl = window.findChild(QLabel, "VersionLabel")
        assert version_lbl is not None
        assert version_lbl.text() == f"v{__version__} • Live"
        assert window.findChild(QLabel, "StatusLabel") is None
        # No network activity on launch or court selection: only Connect may fetch.
        assert FakeConnectWorker.instances == []
        assert window.court_combo.currentIndex() == 0
        # Connecting UI: Connect button, no status label or disconnect button.
        assert window.connect_btn.isEnabled() is False
        assert window.open_sites_btn.isEnabled() is False
        window.open_sites_btn.click()

        # Selecting a court still makes no request and arms Connect.
        window.court_combo.setCurrentIndex(1)
        app.processEvents()
        assert FakeConnectWorker.instances == []
        assert window.connect_btn.isEnabled() is True
        assert window.open_sites_btn.isEnabled() is True

        # Connect starts one worker and remains in the connecting state.
        window.connect_btn.click()
        app.processEvents()
        assert len(FakeConnectWorker.instances) == 1
        assert "Connecting" in window.connect_label.text()
        assert window.statusBar().isHidden() is True

        # A successful load keeps the connection active; the button then disconnects.
        worker = FakeConnectWorker.instances[0]
        worker.months_loaded.emit([])
        app.processEvents()
        assert window._connected is True
        assert window.connect_label.text() == "Connected"
        assert window.connect_btn.toolTip() == "Click to disconnect"
        window.connect_btn.click()
        assert worker.disconnect_requested is True
        assert window._connected is False
        assert window.connect_label.text() == "Connect"
        assert len(FakeConnectWorker.instances) == 1

        window.connect_btn.click()
        failed_worker = FakeConnectWorker.instances[1]
        failed_worker.failed.emit("navigation returned HTTP 503")
        failed_worker.running = False
        failed_worker.finished.emit()
        assert window._connected is False
        assert window._connect_failed is True
        assert window.connect_btn.isEnabled() is True
        assert "navigation returned HTTP 503" in window.collect_tab.scan_log.toPlainText()

        window.connect_btn.click()
        closed_worker = FakeConnectWorker.instances[2]
        closed_worker.months_loaded.emit([])
        assert window._connected is True
        assert window.connect_label.text() == "Connected"
        closed_worker.browser_closed.emit()
        closed_worker.running = False
        closed_worker.finished.emit()
        assert window._connected is True
        assert window.connect_label.text() == "Connected"

        # Application exit also explicitly stops an active connection worker.
        # The browser_closed scenario left us connected, so disconnect happens on close.
        assert window._connected is True
        assert window.close() is True

        # 4 tabs, NO Auto-Process tab.
        tab_titles = [window.tab_bar.tabText(i) for i in range(window.tab_bar.count())]
        assert tab_titles == [
            "Manual Court Collection",
            "Collected Hub",
            "Later Check   +0",
            "Accuracy   • 0",
        ]
        assert all("auto-process" not in t.lower() for t in tab_titles)

        # Court dropdown: blank default, NY enabled, KY & OH disabled
        assert window.court_combo.count() == 4
        assert window.court_combo.itemText(0) == "Select a court..."
        assert "New York" in window.court_combo.itemText(1)
        assert "Kentucky" in window.court_combo.itemText(2)
        assert "Ohio" in window.court_combo.itemText(3)

        model = window.court_combo.model()
        assert isinstance(model, QStandardItemModel)
        assert model.item(0).isEnabled() is True
        assert model.item(1).isEnabled() is True
        assert model.item(2).isEnabled() is False
        assert model.item(3).isEnabled() is False

        # Left panel, Hit-List, and bottom action buttons exist
        assert window.collect_tab.month_combo.count() == 0
        assert window.collect_tab.doc_table.columnCount() == 4
        assert window.collect_tab.hit_table.columnCount() == 7
        assert window.collect_tab.start_scan_btn.text() == "Scan && Download"
        assert window.collect_tab.stop_btn.isEnabled() is False
        assert "All (" in window.collect_tab.download_all_btn.text()
        assert window.collect_tab.download_all_btn.toolTip() == "Download All PDFs"
        assert window.collect_tab.open_month_btn.text() == "Open Site"
        assert window.collect_tab.open_month_btn.isEnabled() is False
        assert window.open_sites_btn.text() == "↗  Open Court Sites"
        window.open_sites_btn.click()

        window.collect_tab._on_verification_required("2016-06362")
        assert "resume automatically" in window.collect_tab.scan_log.toPlainText()
        assert window.statusBar().currentMessage() == ""
        window.collect_tab._on_verification_required("the handdowns page")
        assert "no checkbox may appear" in window.collect_tab.scan_log.toPlainText()
    finally:
        window.close()
