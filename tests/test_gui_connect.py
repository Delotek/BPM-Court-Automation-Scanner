from __future__ import annotations

import threading

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QApplication

import bpm_court_autoscan.gui.worker as worker_module
from bpm_court_autoscan.gui.worker import ConnectBrowserWorker


class TargetClosedError(Exception):
    pass


class _FakePage:
    def __init__(self) -> None:
        self.closed = False

    def is_closed(self) -> bool:
        return self.closed


class _FakeAdapter:
    instances: list[_FakeAdapter] = []
    fetch_error: Exception | None = None
    close_page_after_fetch = False
    close_page_on_fetch_error = False

    def __init__(self, config, headless, on_human_verification, on_log=None) -> None:
        self.config = config
        self.headless = headless
        self.on_human_verification = on_human_verification
        self.on_log = on_log
        self.page = _FakePage()
        self.opened = False
        self.closed = False
        self.terminated = False
        self.instances.append(self)

    def open(self) -> None:
        self.opened = True

    def _require_page(self) -> _FakePage:
        return self.page

    def fetch_available_months(self) -> list:
        if self.fetch_error is not None:
            if self.close_page_on_fetch_error:
                self.page.closed = True
            raise self.fetch_error
        if self.close_page_after_fetch:
            self.page.closed = True
        return []

    def list_all_months_documents(self) -> dict:
        if self.fetch_error is not None:
            raise self.fetch_error
        return {}

    def terminate_browser(self) -> None:
        self.terminated = True

    def close(self) -> None:
        self.closed = True


class _FakeCollect:
    retrieve_error: Exception | None = None
    calls: list[tuple] = []

    @staticmethod
    def retrieve_all_months_documents(
        config, *, adapter, stop_event, on_log, on_state_updated,
        on_human_verification,
    ) -> None:
        _FakeCollect.calls.append(adapter)
        if _FakeCollect.retrieve_error is not None:
            raise _FakeCollect.retrieve_error


def test_connect_worker_keeps_browser_open_after_success(monkeypatch) -> None:
    _FakeAdapter.instances = []
    _FakeAdapter.fetch_error = None
    _FakeCollect.calls = []
    _FakeCollect.retrieve_error = None
    monkeypatch.setattr(worker_module, "NYAD2Adapter", _FakeAdapter)
    monkeypatch.setattr(worker_module.collect, "retrieve_all_months_documents",
                        _FakeCollect.retrieve_all_months_documents)
    worker = ConnectBrowserWorker({})
    months_loaded = threading.Event()
    failures: list[str] = []
    worker.months_loaded.connect(
        lambda _months: months_loaded.set(), Qt.ConnectionType.DirectConnection
    )
    worker.failed.connect(
        lambda error: (failures.append(error), months_loaded.set()),
        Qt.ConnectionType.DirectConnection,
    )
    thread = threading.Thread(target=worker.run)

    thread.start()
    assert months_loaded.wait(5), "Connect worker did not report a result"
    # After success the worker stays alive in its wait loop: the browser
    # stays open until an explicit disconnect.
    still_alive = threading.Event()
    for _ in range(10):
        if not thread.is_alive():
            still_alive.clear()
            break
        still_alive.set()
        threading.Event().wait(0.05)
    assert still_alive.is_set(), "Connect worker exited on its own after success"
    adapter = _FakeAdapter.instances[0]
    assert adapter.terminated is False
    assert failures == []

    worker.request_disconnect()
    thread.join(2)
    assert not thread.is_alive()
    assert adapter.terminated is False
    assert adapter.closed is True


def test_connect_worker_failure_keeps_browser_open_until_disconnect(
    monkeypatch,
) -> None:
    _FakeAdapter.instances = []
    _FakeAdapter.fetch_error = None
    _FakeCollect.calls = []
    _FakeCollect.retrieve_error = RuntimeError("retrieval failed")
    monkeypatch.setattr(worker_module, "NYAD2Adapter", _FakeAdapter)
    monkeypatch.setattr(worker_module.collect, "retrieve_all_months_documents",
                        _FakeCollect.retrieve_all_months_documents)
    worker = ConnectBrowserWorker({})
    months_loaded = threading.Event()
    failures: list[str] = []
    worker.months_loaded.connect(
        lambda _months: months_loaded.set(), Qt.ConnectionType.DirectConnection
    )
    worker.failed.connect(
        lambda error: (failures.append(error), months_loaded.set()),
        Qt.ConnectionType.DirectConnection,
    )
    thread = threading.Thread(target=worker.run)

    thread.start()
    assert months_loaded.wait(5), "Connect worker did not report a result"
    adapter = _FakeAdapter.instances[0]
    # The failed signal arrives just after months_loaded; wait for it.
    failure_arrived = threading.Event()
    for _ in range(100):
        if failures:
            failure_arrived.set()
            break
        threading.Event().wait(0.05)
    assert failure_arrived.is_set(), "Connect worker did not report the failure"
    assert failures == ["RuntimeError: retrieval failed"]
    assert adapter.terminated is False
    assert adapter.closed is False
    assert thread.is_alive()

    worker.request_disconnect()
    thread.join(2)
    assert not thread.is_alive()
    assert adapter.closed is True
    assert adapter.terminated is False


def test_connect_worker_closes_browser_after_failed_navigation(
    monkeypatch,
) -> None:
    _FakeAdapter.instances = []
    _FakeAdapter.fetch_error = RuntimeError("navigation failed")
    monkeypatch.setattr(worker_module, "NYAD2Adapter", _FakeAdapter)
    worker = ConnectBrowserWorker({})
    failures: list[str] = []
    worker.failed.connect(failures.append)

    worker.run()

    assert failures == ["RuntimeError: navigation failed"]
    assert _FakeAdapter.instances[0].closed is True
    _FakeAdapter.fetch_error = None


def test_connect_worker_ignores_close_after_connected(monkeypatch) -> None:
    _FakeAdapter.instances = []
    _FakeAdapter.fetch_error = None
    monkeypatch.setattr(worker_module, "NYAD2Adapter", _FakeAdapter)
    worker = ConnectBrowserWorker({})
    months_loaded = threading.Event()
    finished = threading.Event()
    closed_flag = threading.Event()
    failures: list[str] = []
    worker.months_loaded.connect(
        lambda _months: months_loaded.set(), Qt.ConnectionType.DirectConnection
    )
    worker.browser_closed.connect(
        closed_flag.set, Qt.ConnectionType.DirectConnection
    )
    worker.failed.connect(
        lambda error: (failures.append(error), months_loaded.set()),
        Qt.ConnectionType.DirectConnection,
    )
    worker.finished.connect(
        lambda: finished.set(), Qt.ConnectionType.DirectConnection
    )
    thread = threading.Thread(target=worker.run)

    thread.start()
    assert months_loaded.wait(5)
    adapter = _FakeAdapter.instances[0]
    adapter.page.closed = True

    finished.wait(2)
    thread.join(2)
    assert not thread.is_alive()
    assert closed_flag.is_set() is False
    assert failures == []
    assert adapter.closed is True


def test_connect_worker_fails_when_browser_closed_during_connect(
    monkeypatch,
) -> None:
    _FakeAdapter.instances = []
    _FakeAdapter.fetch_error = TargetClosedError("Target closed")
    monkeypatch.setattr(worker_module, "NYAD2Adapter", _FakeAdapter)
    worker = ConnectBrowserWorker({})
    browser_closed = threading.Event()
    failures: list[str] = []
    worker.browser_closed.connect(
        browser_closed.set, Qt.ConnectionType.DirectConnection
    )
    worker.failed.connect(failures.append, Qt.ConnectionType.DirectConnection)
    thread = threading.Thread(target=worker.run)
    thread.start()

    thread.join(5)
    assert not thread.is_alive()
    assert failures == [worker_module.BROWSER_CLOSED_MESSAGE]
    assert browser_closed.is_set() is False
    assert _FakeAdapter.instances[0].closed is True
    assert len(_FakeAdapter.instances) == 1
    _FakeAdapter.fetch_error = None


def test_connect_worker_fails_if_page_closes_before_months_load(
    monkeypatch,
) -> None:
    _FakeAdapter.instances = []
    _FakeAdapter.fetch_error = None
    monkeypatch.setattr(worker_module, "NYAD2Adapter", _FakeAdapter)
    monkeypatch.setattr(_FakeAdapter, "close_page_after_fetch", True)
    worker = ConnectBrowserWorker({})
    months: list[list] = []
    failures: list[str] = []
    worker.months_loaded.connect(months.append, Qt.ConnectionType.DirectConnection)
    worker.failed.connect(failures.append, Qt.ConnectionType.DirectConnection)

    worker.run()

    assert months == []
    assert failures == [worker_module.BROWSER_CLOSED_MESSAGE]
    assert _FakeAdapter.instances[0].closed is True


def test_connect_worker_recognizes_closed_page_with_generic_error(
    monkeypatch,
) -> None:
    _FakeAdapter.instances = []
    _FakeAdapter.fetch_error = RuntimeError("navigation was interrupted")
    monkeypatch.setattr(worker_module, "NYAD2Adapter", _FakeAdapter)
    monkeypatch.setattr(_FakeAdapter, "close_page_on_fetch_error", True)
    worker = ConnectBrowserWorker({})
    failures: list[str] = []
    worker.failed.connect(failures.append, Qt.ConnectionType.DirectConnection)

    worker.run()

    assert failures == [worker_module.BROWSER_CLOSED_MESSAGE]
    assert _FakeAdapter.instances[0].closed is True
    _FakeAdapter.fetch_error = None


def test_disconnect_court_browser_terminates_browser_process(tmp_path) -> None:
    from types import SimpleNamespace

    from bpm_court_autoscan.gui.main_window import MainWindow

    app = QApplication.instance()
    if app is None:
        app = QApplication([])

    class _FakeDisconnectWorker:
        def __init__(self) -> None:
            self.adapter = SimpleNamespace(terminated=False)

            def terminate_browser() -> None:
                self.adapter.terminated = True
                self.events.append("terminate")

            self.adapter.terminate_browser = terminate_browser
            self.events: list[str] = []
            self.disconnect_requested = False
            self.running = True

        def isRunning(self) -> bool:
            return self.running

        def request_disconnect(self) -> None:
            self.disconnect_requested = True
            self.events.append("request_disconnect")

        def wait(self, _timeout: int) -> bool:
            self.running = False
            self.events.append("wait_finished")
            return True

    worker = _FakeDisconnectWorker()
    window = MainWindow(settings_path=tmp_path / "settings.json")
    try:
        window.show()
        app.processEvents()
        window._connect_worker = worker

        assert window._disconnect_court_browser() is True

        assert worker.disconnect_requested is True
        assert worker.adapter.terminated is True
        assert window._connect_worker is None
        assert worker.events == [
            "request_disconnect",
            "wait_finished",
            "terminate",
        ]
    finally:
        window._connect_worker = None
        window.close()
        app.processEvents()
