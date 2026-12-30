"""Frozen-aware path resolution for the default user-data root.

The data root must live next to BPMCourtAutoScan.exe (``sys.executable``
parent), never inside ``sys._MEIPASS`` which is a per-run temp extraction dir
for read-only bundled assets and is wiped between runs.
"""

from __future__ import annotations

import types
from pathlib import Path

import pytest


def _make_frozen(monkeypatch: pytest.MonkeyPatch, exe: str, meipass: str) -> None:
    fake_sys = types.SimpleNamespace(frozen=True, executable=exe, _MEIPASS=meipass)
    monkeypatch.setattr("bpm_court_autoscan.sys", fake_sys)


def _make_source(monkeypatch: pytest.MonkeyPatch) -> None:
    fake_sys = types.SimpleNamespace(frozen=False)
    monkeypatch.setattr("bpm_court_autoscan.sys", fake_sys)


def test_frozen_data_root_is_next_to_exe_not_meipass(monkeypatch: pytest.MonkeyPatch) -> None:
    _make_frozen(
        monkeypatch,
        r"C:\Tools\BPMCourtAutoScan.exe",
        r"C:\Users\app\AppData\Local\Temp\_MEI12345",
    )

    from bpm_court_autoscan import default_data_root, default_output_dir

    root = default_data_root()
    assert root == Path(r"C:\Tools\BPMCourtAutoScan_Data")
    assert root != Path(r"C:\Users\app\AppData\Local\Temp\_MEI12345") / "BPMCourtAutoScan_Data"

    out = default_output_dir()
    assert out == Path(r"C:\Tools\BPMCourtAutoScan_Data\Manual Collect Download\New York")


def test_frozen_app_dir_is_exe_parent(monkeypatch: pytest.MonkeyPatch) -> None:
    _make_frozen(
        monkeypatch,
        r"C:\Tools\BPMCourtAutoScan.exe",
        r"C:\Users\app\AppData\Local\Temp\_MEI12345",
    )

    from bpm_court_autoscan import app_dir

    assert app_dir() == Path(r"C:\Tools")


def test_source_mode_data_root_is_project_root(monkeypatch: pytest.MonkeyPatch) -> None:
    _make_source(monkeypatch)

    from bpm_court_autoscan import default_data_root

    expected = Path(__file__).resolve().parents[1] / "BPMCourtAutoScan_Data"
    assert default_data_root() == expected
