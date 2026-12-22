"""Tests for the hCaptcha / verification UI flow and stop-reason messaging."""

from __future__ import annotations

import os
import threading
from pathlib import Path
from types import SimpleNamespace

import pytest

pytest.importorskip("PySide6.QtWidgets")

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtWidgets import QApplication  # noqa: E402

from bpm_court_autoscan.gui.collect_tab import CollectTab  # noqa: E402
from bpm_court_autoscan.gui.worker import CollectorWorker  # noqa: E402
from bpm_court_autoscan.ny_ad2 import HumanVerificationRequired  # noqa: E402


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


def _stopped_summary(stop_reason: str) -> SimpleNamespace:
    return SimpleNamespace(stopped=True, stop_reason=stop_reason, status="")


# --- Flow (a): verification_required -> amber badge + "Action needed" -> cleared ---


def test_verification_required_switches_to_amber_waiting_state(collect_tab: CollectTab) -> None:
    collect_tab._start_run_tracking("scanning")

    collect_tab._on_verification_required("NYSCEF case search")

    assert collect_tab._active_mode == "verification"
    assert collect_tab.scan_status_label.text() == "Waiting for verification (0%)"
    activity = collect_tab.current_activity_label.text()
    assert "Waiting for verification" in activity
    assert "open Google Chrome window" in activity


def test_verification_cleared_resumes_scanning(collect_tab: CollectTab) -> None:
    collect_tab._start_run_tracking("scanning")
    collect_tab._on_verification_required("NYSCEF case search")
    assert collect_tab._active_mode == "verification"

    collect_tab._on_verification_cleared("NYSCEF case search")

    assert collect_tab._active_mode == "scanning"
    assert collect_tab.scan_status_label.text().startswith("Scanning (")
    assert "Action needed" not in collect_tab.current_activity_label.text()


def test_verification_required_ignored_when_idle(collect_tab: CollectTab) -> None:
    collect_tab._on_verification_required("NYSCEF case search")

    assert collect_tab._active_mode != "verification"


def test_verification_signals_are_wired_for_started_worker(
    collect_tab: CollectTab,
) -> None:
    worker = CollectorWorker(lambda stop_event: "ok")
    collect_tab._start_worker(worker, lambda result: None, mode="scanning")

    worker.verification_required.emit("NYSCEF case search")
    assert collect_tab._active_mode == "verification"

    worker.verification_cleared.emit("NYSCEF case search")
    assert collect_tab._active_mode == "scanning"

    worker.request_stop()
    worker.wait(2000)
    collect_tab._worker = None


# --- Flow (b): stop reason drives the final message, not "paused/stopped by user" ---


def test_verification_stop_maps_to_error_mode(collect_tab: CollectTab) -> None:
    collect_tab._start_run_tracking("scanning")

    final_mode = collect_tab._final_mode_for_summary(_stopped_summary("verification"))

    assert final_mode == "error"
    assert collect_tab._last_stop_reason == "verification"
    collect_tab._finish_run_tracking(final_mode)
    assert collect_tab._active_mode == "error"


def test_verification_stop_activity_shows_real_detail_not_user_message(
    collect_tab: CollectTab,
) -> None:
    collect_tab._start_run_tracking("scanning")
    collect_tab._on_status(
        "Scan stopped at 12345/2026 — Verification timed out after 5 minutes "
        "waiting for manual verification on 12345/2026. It will be retried next time."
    )

    final_mode = collect_tab._final_mode_for_summary(_stopped_summary("verification"))
    collect_tab._finish_run_tracking(final_mode)

    activity = collect_tab.current_activity_label.text()
    assert "Verification timed out" in activity
    assert "Scan paused/stopped by user" not in activity


def test_verification_stop_falls_back_to_generic_verification_message(
    collect_tab: CollectTab,
) -> None:
    collect_tab._start_run_tracking("scanning")

    final_mode = collect_tab._final_mode_for_summary(_stopped_summary("verification"))
    collect_tab._finish_run_tracking(final_mode)

    activity = collect_tab.current_activity_label.text()
    assert "Scan paused/stopped by user" not in activity
    assert "waiting for verification" in activity


def test_user_stop_keeps_user_message(collect_tab: CollectTab) -> None:
    collect_tab._start_run_tracking("scanning")

    final_mode = collect_tab._final_mode_for_summary(_stopped_summary("user"))
    collect_tab._finish_run_tracking(final_mode)

    assert final_mode == "stopped"
    assert collect_tab.scan_status_label.text().startswith("Stopped (")
    assert "Paused by user. Progress saved." in collect_tab.current_activity_label.text()


def test_user_stop_without_reason_keeps_user_message(collect_tab: CollectTab) -> None:
    collect_tab._start_run_tracking("scanning")

    final_mode = collect_tab._final_mode_for_summary(_stopped_summary(""))
    collect_tab._finish_run_tracking(final_mode)

    assert final_mode == "stopped"
    assert "Paused by user. Progress saved." in collect_tab.current_activity_label.text()


def test_clean_finish_maps_to_done(collect_tab: CollectTab) -> None:
    collect_tab._start_run_tracking("scanning")

    final_mode = collect_tab._final_mode_for_summary(
        SimpleNamespace(stopped=False, stop_reason="", status="")
    )

    assert final_mode == "done"
    collect_tab._finish_run_tracking(final_mode)
    assert collect_tab._active_mode == "done"


# --- Worker-level: wait_for_manual_verification emits and raises correctly ---


def test_worker_emits_required_and_cleared_on_success() -> None:
    app = _get_or_create_app()
    worker = CollectorWorker(lambda stop_event: None)
    events: list[tuple[str, str]] = []
    worker.verification_required.connect(lambda loc: events.append(("required", loc)))
    worker.verification_cleared.connect(lambda loc: events.append(("cleared", loc)))

    calls: list[bool] = [False, False, True]

    def is_complete() -> bool:
        return calls.pop(0)

    result = worker.wait_for_manual_verification("12345/2026", is_complete)

    assert result is True
    assert events == [("required", "12345/2026"), ("cleared", "12345/2026")]
    worker.deleteLater()
    app.processEvents()


def test_worker_raises_with_real_message_on_timeout(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    app = _get_or_create_app()
    worker = CollectorWorker(lambda stop_event: None)
    monkeypatch.setattr(
        "bpm_court_autoscan.gui.worker.VERIFICATION_TIMEOUT_SECONDS", 1
    )

    with pytest.raises(HumanVerificationRequired) as excinfo:
        worker.wait_for_manual_verification("12345/2026", lambda: False)

    message = str(excinfo.value)
    assert "Verification timed out" in message
    assert "12345/2026" in message
    assert "user" not in message.lower().replace("manual verification", "")
    worker.deleteLater()
    app.processEvents()


def test_worker_returns_false_on_stop_event() -> None:
    app = _get_or_create_app()
    worker = CollectorWorker(lambda stop_event: None)
    worker.stop_event.set()
    required: list[str] = []
    worker.verification_required.connect(required.append)

    result = worker.wait_for_manual_verification("12345/2026", lambda: False)

    assert result is False
    assert required == ["12345/2026"]
    worker.deleteLater()
    app.processEvents()
