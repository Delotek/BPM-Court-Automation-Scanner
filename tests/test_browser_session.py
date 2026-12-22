"""Unit tests for bpm_court_autoscan.browser_session (independent of ny_ad2)."""

from __future__ import annotations

from typing import Any

import pytest

import bpm_court_autoscan.browser_session as bsm


class FakeProcess:
    def __init__(self) -> None:
        self.argv: list[str] | None = None
        self.terminated = False
        self.killed = False

    def poll(self) -> int | None:
        return None

    def terminate(self) -> None:
        self.terminated = True

    def wait(self, timeout: float | None = None) -> int:
        return 0

    def kill(self) -> None:
        self.killed = True


class FakeBrowser:
    def __init__(self, context: "FakeContext") -> None:
        self.contexts = [context]
        self.closed = False

    def version(self) -> str:
        return "126.0.0.0"

    def close(self) -> None:
        self.closed = True


class FakeContext:
    def __init__(self) -> None:
        self.pages: list[Any] = []


class FakeChromium:
    def __init__(self, context: FakeContext) -> None:
        self._context = context
        self.urls: list[str] = []

    def connect_over_cdp(self, url: str) -> FakeBrowser:
        self.urls.append(url)
        return FakeBrowser(self._context)


class FakePlaywright:
    def __init__(self, context: FakeContext) -> None:
        self.chromium = FakeChromium(context)
        self.stopped = False

    def stop(self) -> None:
        self.stopped = True


class FakePlaywrightManager:
    def __init__(self, playwright: FakePlaywright) -> None:
        self.playwright = playwright

    def start(self) -> FakePlaywright:
        return self.playwright


class Logs:
    def __init__(self) -> None:
        self.lines: list[str] = []

    def __call__(self, message: str) -> None:
        self.lines.append(message)


@pytest.fixture()
def clean_registry():
    saved = dict(bsm._CDP_SESSIONS)
    bsm._CDP_SESSIONS.clear()
    yield
    bsm._CDP_SESSIONS.clear()
    bsm._CDP_SESSIONS.update(saved)


def _make_session(tmp_path, **kwargs) -> bsm.CDPBrowserSession:
    defaults = {"channel": "chrome", "profile_dir": tmp_path / "profile"}
    defaults.update(kwargs)
    return bsm.CDPBrowserSession(**defaults)


def _patch_launch(monkeypatch, executable=r"C:\fake\chrome.exe", alive=False):
    proc = FakeProcess()
    ports = iter([59310, 59311, 59312])
    manager = FakePlaywrightManager(FakePlaywright(FakeContext()))
    argvs: list[list[str]] = []

    def fake_popen(argv, **kwargs):
        argvs.append(list(argv))
        proc.argv = list(argv)
        return proc

    monkeypatch.setattr(bsm, "sync_playwright", lambda: manager)
    monkeypatch.setattr(bsm.subprocess, "Popen", fake_popen)
    monkeypatch.setattr(bsm, "free_tcp_port", lambda: next(ports))
    monkeypatch.setattr(bsm, "wait_for_cdp_endpoint", lambda port, timeout_s=15.0: None)
    monkeypatch.setattr(bsm, "cdp_endpoint_alive", lambda port: alive)
    monkeypatch.setattr(bsm, "resolve_browser_executable", lambda channel: executable)
    return proc, manager, argvs


def test_clean_launch_args_only(tmp_path, clean_registry, monkeypatch):
    proc, manager, argvs = _patch_launch(monkeypatch)
    session = _make_session(tmp_path)
    session.open()

    assert len(argvs) == 1
    argv = argvs[0]
    assert argv[0] == r"C:\fake\chrome.exe"
    assert argv[1] == "--remote-debugging-port=59310"
    assert argv[2].startswith(f"--user-data-dir=")
    assert sorted(argv[3:]) == ["--no-default-browser-check", "--no-first-run"]
    assert len(argv) == 5


def test_launch_args_never_contain_automation_flags(tmp_path, clean_registry, monkeypatch):
    proc, manager, argvs = _patch_launch(monkeypatch)
    session = _make_session(tmp_path)
    session.open()

    argv = " ".join(argvs[0])
    for flag in bsm._FORBIDDEN_LAUNCH_ARGS:
        assert flag not in argv
    assert "user_agent" not in argv


def test_no_custom_user_agent_passed(tmp_path, clean_registry, monkeypatch):
    proc, manager, argvs = _patch_launch(monkeypatch)
    session = _make_session(tmp_path)
    session.open()
    assert not any(arg.lower().startswith("--user-agent") for arg in argvs[0])


def test_registry_reattach_within_run(tmp_path, clean_registry, monkeypatch):
    proc, manager, argvs = _patch_launch(monkeypatch, alive=True)
    profile = tmp_path / "profile"

    first = _make_session(tmp_path, profile_dir=profile)
    context1 = first.open()
    assert len(argvs) == 1
    assert first.process is proc

    second = _make_session(tmp_path, profile_dir=profile)
    context2 = second.open()

    assert len(argvs) == 1  # no second launch
    assert second.process is proc
    assert second.port == first.port == 59310
    assert context2 is context1


def test_persisted_port_reattach_after_registry_loss(tmp_path, clean_registry, monkeypatch):
    proc, manager, argvs = _patch_launch(monkeypatch, alive=True)
    profile = tmp_path / "profile"
    profile.mkdir()

    first = _make_session(tmp_path, profile_dir=profile)
    first.open()
    assert (profile / "cdp_port.txt").read_text(encoding="ascii") == "59310"

    # Simulate an app restart: registry gone (new process), but the browser
    # from the previous run still answers on the persisted port.
    bsm._CDP_SESSIONS.clear()

    second = _make_session(tmp_path, profile_dir=profile)
    second.open()

    assert len(argvs) == 1  # re-attached, did not launch again
    assert second.process is None  # foreign process, not ours to kill
    assert second.port == 59310
    assert second.browser is not None


def test_stale_persisted_port_launches_fresh(tmp_path, clean_registry, monkeypatch):
    proc, manager, argvs = _patch_launch(monkeypatch)
    profile = tmp_path / "profile"
    profile.mkdir()
    (profile / "cdp_port.txt").write_text("59999", encoding="ascii")

    # Nothing alive on the persisted port -> ignore it and launch fresh.
    session = _make_session(tmp_path, profile_dir=profile)
    session.open()

    assert len(argvs) == 1
    assert session.port == 59310
    assert (profile / "cdp_port.txt").read_text(encoding="ascii") == "59310"


def test_garbage_persisted_port_launches_fresh(tmp_path, clean_registry, monkeypatch):
    proc, manager, argvs = _patch_launch(monkeypatch)
    profile = tmp_path / "profile"
    profile.mkdir()
    (profile / "cdp_port.txt").write_text("not-a-port", encoding="ascii")

    session = _make_session(tmp_path, profile_dir=profile)
    session.open()
    assert len(argvs) == 1
    assert session.port == 59310


def test_disconnect_leaves_browser_process_running(tmp_path, clean_registry, monkeypatch):
    proc, manager, argvs = _patch_launch(monkeypatch, alive=True)
    session = _make_session(tmp_path)
    session.open()
    assert session.browser is not None
    assert session.pw is not None

    session.disconnect()

    assert session.browser is None
    assert session.pw is None
    assert session.context is None
    assert not proc.terminated
    assert not proc.killed
    assert session.process is proc  # process handle untouched
    # Registry keeps the browser so a later session can re-attach.
    profile_key = str(tmp_path / "profile")
    assert profile_key in bsm._CDP_SESSIONS
    # Fresh session finds it without launching.
    again = _make_session(tmp_path)
    again.open()
    assert len(argvs) == 1
    assert again.process is proc


def test_terminate_kills_browser_and_clears_state(tmp_path, clean_registry, monkeypatch):
    proc, manager, argvs = _patch_launch(monkeypatch)
    session = _make_session(tmp_path)
    session.open()

    session.terminate()

    assert proc.terminated
    assert session.process is None
    assert session.port is None
    assert session.pw is None
    assert str(tmp_path / "profile") not in bsm._CDP_SESSIONS


def test_terminate_removes_persisted_cdp_port(tmp_path, clean_registry, monkeypatch):
    proc, manager, argvs = _patch_launch(monkeypatch)
    profile = tmp_path / "profile"
    profile.mkdir()
    session = _make_session(tmp_path, profile_dir=profile)
    session.open()
    assert (profile / "cdp_port.txt").exists()

    session.terminate()

    assert not (profile / "cdp_port.txt").exists()


def test_fresh_session_after_terminate_launches_new_browser(
    tmp_path, clean_registry, monkeypatch
):
    proc, manager, argvs = _patch_launch(monkeypatch, alive=True)
    profile = tmp_path / "profile"
    profile.mkdir()
    first = _make_session(tmp_path, profile_dir=profile)
    first.open()
    first.terminate()

    # The next action (e.g. Start Scan) must not re-attach to the dead port.
    second = _make_session(tmp_path, profile_dir=profile)
    second.open()

    assert len(argvs) == 2
    assert second.process is proc
    # The fresh launch consumed the next free port (59311).
    assert second.port == 59311
    assert (profile / "cdp_port.txt").read_text(encoding="ascii") == "59311"


def test_missing_browser_raises_with_guidance(tmp_path, clean_registry, monkeypatch):
    manager = FakePlaywrightManager(FakePlaywright(FakeContext()))
    monkeypatch.setattr(bsm, "sync_playwright", lambda: manager)
    monkeypatch.setattr(bsm, "resolve_browser_executable", lambda channel: None)

    session = _make_session(tmp_path)
    with pytest.raises(RuntimeError, match="Could not locate an installed browser"):
        session.open()
    assert session.pw is None  # client stopped on failure


def test_connect_failure_terminates_and_cleans_up(tmp_path, clean_registry, monkeypatch):
    proc, manager, argvs = _patch_launch(monkeypatch)

    def boom(port, timeout_s=15.0):
        raise RuntimeError("endpoint never came up")

    monkeypatch.setattr(bsm, "wait_for_cdp_endpoint", boom)

    session = _make_session(tmp_path)
    with pytest.raises(RuntimeError, match="Could not attach to the launched browser"):
        session.open()

    assert proc.terminated
    assert session.process is None
    assert session.port is None
    assert str(tmp_path / "profile") not in bsm._CDP_SESSIONS
    assert not (tmp_path / "profile" / "cdp_port.txt").exists()


def test_reattach_failure_clears_persisted_port(tmp_path, clean_registry, monkeypatch):
    proc, manager, argvs = _patch_launch(monkeypatch)
    profile = tmp_path / "profile"
    profile.mkdir()
    (profile / "cdp_port.txt").write_text("59310", encoding="ascii")

    monkeypatch.setattr(bsm, "cdp_endpoint_alive", lambda port: port == 59310)

    def boom(port, timeout_s=15.0):
        raise RuntimeError("gone")

    monkeypatch.setattr(bsm, "wait_for_cdp_endpoint", boom)

    session = _make_session(tmp_path, profile_dir=profile)
    with pytest.raises(RuntimeError):
        session.open()

    assert not (profile / "cdp_port.txt").exists()
    assert session.process is None  # foreign process never terminated


def test_no_context_raises(tmp_path, clean_registry, monkeypatch):
    proc, manager, argvs = _patch_launch(monkeypatch)
    empty_browser = FakeBrowser(FakeContext())
    empty_browser.contexts = []
    manager.playwright.chromium.connect_over_cdp = lambda url: empty_browser  # type: ignore[method-assign]

    session = _make_session(tmp_path)
    with pytest.raises(RuntimeError, match="no default context"):
        session.open()
    assert proc.terminated


def test_log_browser_info_format(tmp_path, clean_registry, monkeypatch):
    proc, manager, argvs = _patch_launch(monkeypatch)
    logs = Logs()
    session = _make_session(tmp_path, on_log=logs)
    session.open()

    assert any(
        line.startswith("Browser: Google Chrome 126.0.0.0 (CDP attach)")
        and "Mode: persistent profile" in line
        and "• Profile: profile" in line
        for line in logs.lines
    )


def test_missing_browser_raises_no_fallback(tmp_path, clean_registry, monkeypatch):
    proc, manager, argvs = _patch_launch(monkeypatch, executable=None)

    session = _make_session(tmp_path)
    with pytest.raises(RuntimeError, match="Could not locate an installed browser"):
        session.open()
    assert argvs == []
    assert session.process is None  # nothing was ever launched


def test_repeated_open_reuses_connection(tmp_path, clean_registry, monkeypatch):
    proc, manager, argvs = _patch_launch(monkeypatch)
    session = _make_session(tmp_path)
    context1 = session.open()
    context2 = session.open()
    assert context1 is context2
    assert len(argvs) == 1


def test_persisted_port_read_skips_dead_endpoint(tmp_path, monkeypatch):
    profile = tmp_path / "profile"
    profile.mkdir()
    (profile / "cdp_port.txt").write_text("60000", encoding="ascii")
    monkeypatch.setattr(bsm, "cdp_endpoint_alive", lambda port: False)
    assert bsm.read_persisted_cdp_port(profile) is None


def test_persisted_port_read_accepts_alive_endpoint(tmp_path, monkeypatch):
    profile = tmp_path / "profile"
    profile.mkdir()
    (profile / "cdp_port.txt").write_text("60000", encoding="ascii")
    monkeypatch.setattr(bsm, "cdp_endpoint_alive", lambda port: True)
    assert bsm.read_persisted_cdp_port(profile) == 60000


def test_persisted_port_missing_file(tmp_path):
    assert bsm.read_persisted_cdp_port(tmp_path / "nope") is None


def test_open_in_msedge_immediately_uses_popen_not_queue(monkeypatch):
    """open_in_msedge_immediately must launch Edge via Popen and never touch
    the court browser's navigation queue."""
    popen_calls: list[list[str]] = []

    class FakePopen:
        def __init__(self, args, **kwargs) -> None:
            popen_calls.append(list(args))

    monkeypatch.setattr(bsm.subprocess, "Popen", FakePopen)
    monkeypatch.setattr(bsm.shutil, "which", lambda name, **kw: r"C:\Edge\msedge.exe")

    urls = [
        "https://www.nycourts.gov/courts/ad2/handdowns.shtml",
        "https://iapps.courts.state.ny.us/nyscef/CaseSearch",
    ]
    bsm.open_in_msedge_immediately(urls)

    assert len(popen_calls) == 1
    assert popen_calls[0][0] == r"C:\Edge\msedge.exe"
    assert popen_calls[0][1:] == urls


def test_open_in_msedge_immediately_missing_edge_logs_no_popen(monkeypatch):
    """When msedge.exe is not found, no Popen call is made and an error is logged."""
    popen_calls: list[list[str]] = []
    monkeypatch.setattr(
        bsm.subprocess, "Popen", lambda *a, **k: popen_calls.append(list(a[0]))
    )
    monkeypatch.setattr(bsm.shutil, "which", lambda name, **kw: None)
    monkeypatch.setattr(bsm.Path, "is_file", lambda self: False)

    logged: list[str] = []
    monkeypatch.setattr(bsm.logger, "error", lambda msg, *a: logged.append(msg % a if a else msg))

    ok, message = bsm.open_in_msedge_immediately(["https://example.com"])

    assert ok is False
    assert popen_calls == []
    assert any("msedge.exe" in msg and "not installed" in msg for msg in logged)


def test_open_in_msedge_immediately_accepts_single_url_string(monkeypatch):
    """A single URL string must be opened as a one-element launch list."""
    popen_calls: list[list[str]] = []

    class FakePopen:
        def __init__(self, args, **kwargs) -> None:
            popen_calls.append(list(args))

    monkeypatch.setattr(bsm.subprocess, "Popen", FakePopen)
    monkeypatch.setattr(bsm.shutil, "which", lambda name, **kw: r"C:\Edge\msedge.exe")

    ok, message = bsm.open_in_msedge_immediately("https://www.nycourts.gov/courts/ad2/handdowns.shtml")

    assert ok is True
    assert len(popen_calls) == 1
    assert popen_calls[0][0] == r"C:\Edge\msedge.exe"
    assert popen_calls[0][1:] == ["https://www.nycourts.gov/courts/ad2/handdowns.shtml"]


def test_open_in_msedge_immediately_filters_blank_entries(monkeypatch):
    """Empty and whitespace-only entries must not reach Edge."""
    popen_calls: list[list[str]] = []

    class FakePopen:
        def __init__(self, args, **kwargs) -> None:
            popen_calls.append(list(args))

    monkeypatch.setattr(bsm.subprocess, "Popen", FakePopen)
    monkeypatch.setattr(bsm.shutil, "which", lambda name, **kw: r"C:\Edge\msedge.exe")

    ok, message = bsm.open_in_msedge_immediately(
        ["https://example.com/one", "", "   ", "https://example.com/two"]
    )

    assert ok is True
    assert len(popen_calls) == 1
    assert popen_calls[0][0] == r"C:\Edge\msedge.exe"
    assert popen_calls[0][1:] == ["https://example.com/one", "https://example.com/two"]


def test_open_in_msedge_immediately_all_empty_returns_error_without_popen(monkeypatch):
    """No usable URLs must fail without launching Edge."""
    popen_calls: list[list[str]] = []

    class FakePopen:
        def __init__(self, args, **kwargs) -> None:
            popen_calls.append(list(args))

    monkeypatch.setattr(bsm.subprocess, "Popen", FakePopen)
    monkeypatch.setattr(bsm.shutil, "which", lambda name, **kw: r"C:\Edge\msedge.exe")

    ok, message = bsm.open_in_msedge_immediately(["", "   "])

    assert ok is False
    assert "No URLs" in message
    assert popen_calls == []
