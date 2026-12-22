"""Update-check tests (mocked responses, zero live network)."""

from __future__ import annotations

import json
import socket
import urllib.error

import pytest

from bpm_court_autoscan import updater
from bpm_court_autoscan.gui import worker

RELEASE_PAYLOAD = {
    "tag_name": "v1.2.3",
    "html_url": "https://github.com/Delotek/BPM-Court-Automation-Scanner/releases/tag/v1.2.3",
}


class FakeUrlopen:
    """Stand-in for urllib.request.urlopen returning a fake HTTP response."""

    def __init__(self, status: int, body: bytes | None = None) -> None:
        self.status = status
        self.body = body or b"{}"

    def read(self) -> bytes:
        return self.body

    def __enter__(self):
        return self

    def __exit__(self, *args):
        return False


def _fake_json_response(tag: str) -> FakeUrlopen:
    payload = dict(RELEASE_PAYLOAD)
    payload["tag_name"] = tag
    payload["html_url"] = f"https://github.com/Delotek/BPM-Court-Automation-Scanner/releases/tag/{tag}"
    return FakeUrlopen(200, json.dumps(payload).encode("utf-8"))


def test_parse_version_strips_v_prefix() -> None:
    assert updater.parse_version("v1.2.3") == (1, 2, 3)
    assert updater.parse_version("V1.2.3") == (1, 2, 3)
    assert updater.parse_version("1.2.3") == (1, 2, 3)


def test_parse_version_zero_padding() -> None:
    assert updater.parse_version("1.2") == (1, 2)
    assert updater.parse_version("1.2.0") == (1, 2, 0)


def test_parse_version_garbage() -> None:
    assert updater.parse_version("") == (0,)
    assert updater.parse_version("not-a-version") == (0,)


def test_is_newer() -> None:
    assert updater.is_newer("v1.2.3", "1.2.2")
    assert not updater.is_newer("v1.2.2", "1.2.3")
    assert not updater.is_newer("v1.2.3", "1.2.3")
    assert updater.is_newer("v1.2.3", "1.2")
    assert not updater.is_newer("v1.2", "1.2.3")


def test_is_newer_width_normalization() -> None:
    assert updater.is_newer("1.2.0", "1.2") is False
    assert updater.is_newer("1.2.1", "1.2") is True


def test_check_for_updates_newer(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(updater.urllib.request, "urlopen", lambda *a, **k: _fake_json_response("v1.2.3"))

    info = updater.check_for_updates(current_version="1.0.0")
    assert info is not None
    assert info.version == "1.2.3"
    assert info.release_url == "https://github.com/Delotek/BPM-Court-Automation-Scanner/releases/tag/v1.2.3"


def test_check_for_updates_up_to_date(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(updater.urllib.request, "urlopen", lambda *a, **k: _fake_json_response("v1.0.0"))

    assert updater.check_for_updates(current_version="1.0.0") is None


def test_check_for_updates_older_release(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(updater.urllib.request, "urlopen", lambda *a, **k: _fake_json_response("v0.9.0"))

    assert updater.check_for_updates(current_version="1.0.0") is None


def test_check_for_updates_error(monkeypatch: pytest.MonkeyPatch) -> None:
    def boom(*args, **kwargs):
        raise urllib.error.URLError("network down")

    monkeypatch.setattr(updater.urllib.request, "urlopen", boom)

    with pytest.raises(urllib.error.URLError):
        updater.check_for_updates(current_version="1.0.0")


def test_check_for_updates_uses_default_version_when_empty(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(
        updater.urllib.request, "urlopen", lambda *a, **k: _fake_json_response("v2.0.0")
    )
    monkeypatch.setattr(updater, "__version__", "1.0.0", raising=False)

    info = updater.check_for_updates(current_version="")
    assert info is not None
    assert info.version == "2.0.0"


def test_check_for_updates_request_headers(monkeypatch: pytest.MonkeyPatch) -> None:
    captured: dict = {}

    def fake_urlopen(request, *args, **kwargs):
        captured["url"] = request.full_url
        captured["headers"] = dict(request.headers)
        return _fake_json_response("v99.0.0")

    monkeypatch.setattr(updater.urllib.request, "urlopen", fake_urlopen)

    updater.check_for_updates(current_version="1.0.0")
    assert captured["url"] == f"{updater.GITHUB_API_BASE}/{updater.REPO}/releases/latest"
    headers = {k.lower(): v for k, v in captured["headers"].items()}
    assert headers["user-agent"] == "BPMCourtAutoScan/1.0.0"
    assert headers["accept"] == "application/vnd.github+json"


def test_check_for_updates_build_date(monkeypatch: pytest.MonkeyPatch) -> None:
    payload = dict(RELEASE_PAYLOAD)
    payload["tag_name"] = "v2.0.0"
    payload["html_url"] = "https://example.com/v2.0.0"
    payload["published_at"] = "2026-12-19T15:04:05Z"
    monkeypatch.setattr(
        updater.urllib.request, "urlopen", lambda *a, **k: FakeUrlopen(200, json.dumps(payload).encode("utf-8"))
    )

    info = updater.check_for_updates(current_version="1.0.0")
    assert info is not None
    assert info.build_date == "2026-12-19"


def test_check_for_updates_build_date_missing(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(
        updater.urllib.request, "urlopen", lambda *a, **k: _fake_json_response("v2.0.0")
    )

    info = updater.check_for_updates(current_version="1.0.0")
    assert info is not None
    assert info.build_date == ""


def test_describe_update_check_failure_http_404() -> None:
    exc = urllib.error.HTTPError("https://api.github.com", 404, "Not Found", {}, None)  # type: ignore[arg-type]
    message = worker.describe_update_check_failure(exc)
    assert "release" in message.lower()


def test_describe_update_check_failure_http_403() -> None:
    exc = urllib.error.HTTPError("https://api.github.com", 403, "Forbidden", {}, None)  # type: ignore[arg-type]
    message = worker.describe_update_check_failure(exc)
    assert "rate limit" in message.lower()


def test_describe_update_check_failure_timeout() -> None:
    message = worker.describe_update_check_failure(socket.timeout())
    assert "timed out" in message.lower()


def test_describe_update_check_failure_url_error() -> None:
    message = worker.describe_update_check_failure(urllib.error.URLError("no route to host"))
    assert "could not reach github" in message.lower()


FULL_RELEASE_PAYLOAD = {
    "tag_name": "v2.0.0",
    "html_url": "https://github.com/Delotek/BPM-Court-Automation-Scanner/releases/tag/v2.0.0",
    "body": "## What's New\n- Faster collection\n- Bug fixes",
    "published_at": "2026-12-19T10:00:00Z",
    "assets": [
        {
            "name": "BPMCourtAutoScan.exe",
            "browser_download_url": "https://github.com/Delotek/BPM-Court-Automation-Scanner/releases/download/v2.0.0/BPMCourtAutoScan.exe",
            "size": 97497493,
        },
        {
            "name": "CHANGELOG.md",
            "browser_download_url": "https://github.com/Delotek/BPM-Court-Automation-Scanner/releases/download/v2.0.0/CHANGELOG.md",
            "size": 1234,
        },
    ],
}


def _payload_response(payload: dict) -> FakeUrlopen:
    return FakeUrlopen(200, json.dumps(payload).encode("utf-8"))


def test_check_for_updates_parses_body_and_asset(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(
        updater.urllib.request, "urlopen", lambda *a, **k: _payload_response(FULL_RELEASE_PAYLOAD)
    )
    info = updater.check_for_updates(current_version="1.0.0")
    assert info is not None
    assert info.body.startswith("## What's New")
    assert info.asset_name == "BPMCourtAutoScan.exe"
    assert info.asset_url.endswith("/releases/download/v2.0.0/BPMCourtAutoScan.exe")
    assert info.asset_size == 97497493


def test_check_for_updates_skips_non_exe_assets(monkeypatch: pytest.MonkeyPatch) -> None:
    payload = dict(FULL_RELEASE_PAYLOAD)
    payload["assets"] = [
        {"name": "CHANGELOG.md", "browser_download_url": "https://example.com/CHANGELOG.md", "size": 10}
    ]
    monkeypatch.setattr(
        updater.urllib.request, "urlopen", lambda *a, **k: _payload_response(payload)
    )
    info = updater.check_for_updates(current_version="1.0.0")
    assert info is not None
    assert info.asset_name == ""
    assert info.asset_url == ""
    assert info.asset_size == 0


def test_find_windows_asset_prefers_first_exe() -> None:
    asset = updater.find_windows_asset(FULL_RELEASE_PAYLOAD)
    assert asset is not None
    assert asset["name"] == "BPMCourtAutoScan.exe"
    assert updater.find_windows_asset({"assets": []}) is None
    assert updater.find_windows_asset({}) is None


class FakeDownloadResponse:
    """Fake urlopen response streaming fixed chunks with a Content-Length."""

    def __init__(self, chunks: list[bytes]) -> None:
        self._chunks = list(chunks)
        self.headers = {
            "Content-Length": str(sum(len(c) for c in self._chunks))
        }

    def read(self, size: int = -1) -> bytes:
        if not self._chunks:
            return b""
        chunk = self._chunks.pop(0)
        return chunk[:size] if size and size > 0 else chunk

    def __enter__(self):
        return self

    def __exit__(self, *args):
        return False


def test_download_asset_writes_file_and_reports_progress(
    tmp_path, monkeypatch: pytest.MonkeyPatch
) -> None:
    chunks = [b"a" * 100, b"b" * 50]
    monkeypatch.setattr(
        updater.urllib.request,
        "urlopen",
        lambda *a, **k: FakeDownloadResponse(chunks),
    )
    progress_calls: list[tuple[int, int]] = []
    dest = tmp_path / "BPMCourtAutoScan.exe"
    result = updater.download_asset(
        "https://example.com/x.exe", dest, expected_size=150,
        progress=lambda done, total: progress_calls.append((done, total)),
    )
    assert result == dest
    assert dest.read_bytes() == b"a" * 100 + b"b" * 50
    assert progress_calls[-1] == (150, 150)
    assert not dest.with_name(dest.name + ".part").exists()


def test_download_asset_size_mismatch_raises_and_cleans_up(
    tmp_path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(
        updater.urllib.request,
        "urlopen",
        lambda *a, **k: FakeDownloadResponse([b"a" * 100]),
    )
    dest = tmp_path / "BPMCourtAutoScan.exe"
    with pytest.raises(updater.UpdateDownloadError):
        updater.download_asset("https://example.com/x.exe", dest, expected_size=999)
    assert not dest.exists()
    assert not dest.with_name(dest.name + ".part").exists()


def test_download_asset_empty_download_raises(
    tmp_path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(
        updater.urllib.request,
        "urlopen",
        lambda *a, **k: FakeDownloadResponse([b""]),
    )
    dest = tmp_path / "BPMCourtAutoScan.exe"
    with pytest.raises(updater.UpdateDownloadError):
        updater.download_asset("https://example.com/x.exe", dest)
    assert not dest.exists()


def test_download_asset_stop_event_cancels(
    tmp_path, monkeypatch: pytest.MonkeyPatch
) -> None:
    import threading

    monkeypatch.setattr(
        updater.urllib.request,
        "urlopen",
        lambda *a, **k: FakeDownloadResponse([b"a" * 100, b"b" * 100]),
    )
    stop = threading.Event()
    stop.set()
    dest = tmp_path / "BPMCourtAutoScan.exe"
    with pytest.raises(updater.DownloadCancelled):
        updater.download_asset("https://example.com/x.exe", dest, stop_event=stop)
    assert not dest.exists()
    assert not dest.with_name(dest.name + ".part").exists()


def test_build_update_bat_contents() -> None:
    script = updater.build_update_bat(
        r"C:\App\BPMCourtAutoScan.exe",
        r"C:\App\BPMCourtAutoScan.exe.new",
        pid=4242,
    )
    assert ":wait_loop_4242" in script
    assert 'tasklist /FI "PID eq 4242"' in script
    assert 'move /y "C:\\App\\BPMCourtAutoScan.exe.new" "C:\\App\\BPMCourtAutoScan.exe"' in script
    assert 'start "" "C:\\App\\BPMCourtAutoScan.exe"' in script
    assert 'del "%~f0"' in script


def test_write_update_bat_creates_file(tmp_path) -> None:
    bat = updater.write_update_bat(
        tmp_path,
        tmp_path / "BPMCourtAutoScan.exe",
        tmp_path / "BPMCourtAutoScan.exe.new",
        pid=7,
    )
    assert bat == tmp_path / updater.UPDATE_BAT_NAME
    text = bat.read_text(encoding="ascii")
    assert ":wait_loop_7" in text
    assert "BPMCourtAutoScan.exe.new" in text
