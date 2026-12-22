"""Tests for the Connect month-fetch worker: adapter reuse (C1) and read-only config (C2)."""

from __future__ import annotations

import threading
import types
from pathlib import Path

import pytest

import bpm_court_autoscan.collect as collect
import bpm_court_autoscan.gui.worker as worker_module
from bpm_court_autoscan.gui.worker import make_fetch_months_worker
from bpm_court_autoscan.store import SelectorNotVerified


class _FakePage:
    def is_closed(self) -> bool:
        return False

    def wait_for_selector(self, selector: str, timeout: int) -> None:
        pass

    def evaluate(self, script: str) -> list:
        return [
            {"tag": "a", "href": "Handdowns/January_2026/", "text": "January 2026"}
        ]


class _RecordingAdapter:
    """Stands in for NYAD2Adapter and records how it is used."""

    instances: list[_RecordingAdapter] = []

    def __init__(self, config, headless=False, on_human_verification=None, on_log=None):
        self.config = config
        self.headless = headless
        self.on_human_verification = on_human_verification
        self.on_log = on_log
        self.open_calls = 0
        self.close_calls = 0
        self.page = _FakePage()
        self.page_url = None
        _RecordingAdapter.instances.append(self)

    def open(self) -> None:
        self.open_calls += 1

    def _require_page(self) -> _FakePage:
        return self.page

    def _open_handdowns_page(self, page, url: str) -> None:
        self.page_url = url

    def wait_for_selector(self, selector: str, timeout: int) -> None:
        pass

    def close(self) -> None:
        self.close_calls += 1


@pytest.fixture()
def fake_adapter(monkeypatch):
    _RecordingAdapter.instances = []
    monkeypatch.setattr(worker_module, "NYAD2Adapter", _RecordingAdapter)
    return _RecordingAdapter


def _ban_playwright_launch(monkeypatch) -> None:
    """Any separate playwright launch fails the test (C1)."""

    def _launch(*args, **kwargs):
        raise AssertionError(
            "A separate browser launch was attempted; month discovery must "
            "reuse the NYAD2Adapter persistent session only."
        )

    module = types.ModuleType("playwright.sync_api")
    module.chromium = types.SimpleNamespace(
        launch=_launch,
        launch_persistent_context=_launch,
        connect_over_cdp=_launch,
    )
    module.sync_playwright = lambda: types.SimpleNamespace(
        __enter__=lambda self: self,
        __exit__=lambda self, *exc: None,
        chromium=types.SimpleNamespace(
            launch=_launch,
            launch_persistent_context=_launch,
            connect_over_cdp=_launch,
        ),
    )
    monkeypatch.setitem(__import__("sys").modules, "playwright.sync_api", module)


def _raise_unverified(cfg, **kwargs):
    raise SelectorNotVerified("handdowns", ["month_links"])


def _test_config(tmp_path: Path) -> dict:
    return {
        "urls": {"handdowns": "https://example.test/handdowns.shtml"},
        "timeouts_ms": {"action": 500, "navigation": 1000, "download": 1000},
        "output": {"log_dir": str(tmp_path / "logs")},
    }


def _run_task(worker) -> None:
    # Run the task function directly (no QThread) so assertions are synchronous.
    worker._task_fn(threading.Event())


def test_diagnostics_reuse_adapter_without_extra_launch(tmp_path, fake_adapter, monkeypatch) -> None:
    """C1: SelectorNotVerified diagnostics run recon through the adapter session."""
    _ban_playwright_launch(monkeypatch)
    monkeypatch.setattr(collect, "fetch_available_months", _raise_unverified)
    # Force the inline (adapter-routed) recon path instead of the subprocess.
    monkeypatch.setattr(worker_module.sys, "frozen", True, raising=False)

    worker = make_fetch_months_worker(_test_config(tmp_path), parent=None)
    with pytest.raises(SelectorNotVerified):
        _run_task(worker)

    assert len(fake_adapter.instances) == 1, (
        "recon should create exactly one adapter instance"
    )
    adapter = fake_adapter.instances[0]
    assert adapter.open_calls == 1
    assert adapter.close_calls == 1
    assert adapter.page_url == "https://example.test/handdowns.shtml"

    recon_out = tmp_path / "logs" / "recon" / "run_manual"
    assert (recon_out / "handdowns_elements.json").exists()


def test_config_yaml_never_modified_at_runtime(tmp_path, fake_adapter, monkeypatch) -> None:
    """C2: the discovery path never writes to config/ny_ad2.yaml."""
    repo_config = Path(__file__).resolve().parent.parent / "config" / "ny_ad2.yaml"
    before_repo = repo_config.read_bytes()

    config_copy = tmp_path / "ny_ad2.yaml"
    config_copy.write_bytes(before_repo)
    before_copy = config_copy.read_bytes()

    monkeypatch.setattr(collect, "fetch_available_months", _raise_unverified)
    monkeypatch.setattr(worker_module.sys, "frozen", True, raising=False)

    config = _test_config(tmp_path)
    config["config_path"] = str(config_copy)

    worker = make_fetch_months_worker(config, parent=None)
    with pytest.raises(SelectorNotVerified):
        _run_task(worker)

    assert config_copy.read_bytes() == before_copy, (
        "config/ny_ad2.yaml was modified at runtime"
    )
    assert repo_config.read_bytes() == before_repo, (
        "the repo config/ny_ad2.yaml was modified at runtime"
    )


def test_fetch_months_succeeds_without_discovery_call(tmp_path, fake_adapter, monkeypatch) -> None:
    """Happy path: fetch succeeds and spawns no discovery adapter."""
    months = [object()]
    monkeypatch.setattr(collect, "fetch_available_months", lambda cfg, **kwargs: months)

    config = _test_config(tmp_path)
    worker = make_fetch_months_worker(config, parent=None)
    result = worker._task_fn(threading.Event())

    assert result == months
    assert fake_adapter.instances == [], (
        "successful fetch must not spawn a discovery adapter"
    )
