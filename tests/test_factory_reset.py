"""Tests for bpm_court_autoscan.reset.factory_reset."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from bpm_court_autoscan.reset import factory_reset, factory_reset_paths
from bpm_court_autoscan.settings import DEFAULT_SETTINGS, load_settings


@pytest.fixture()
def dirs(tmp_path: Path) -> dict[str, Path]:
    log_dir = tmp_path / "logs"
    output_dir = tmp_path / "collect"
    settings_path = tmp_path / "settings.json"
    log_dir.mkdir()
    (log_dir / "state").mkdir()
    (log_dir / "state" / "2026-01.json").write_text("{}", encoding="utf-8")
    (log_dir / "screenshots").mkdir()
    (log_dir / "screenshots" / "shot.png").write_bytes(b"x")
    # Legacy profile folder under the log dir — reset no longer touches it.
    (log_dir / "chrome_profile").mkdir()
    (log_dir / "chrome_profile" / "Cookies").write_bytes(b"x")
    (log_dir / "browser_profile").mkdir()
    (log_dir / "browser_profile" / "Cookies").write_bytes(b"x")
    # Current NY AD2 profile location (data root chrome_profile/), injected
    # into factory_reset via profile_dir so tests never touch the real root.
    profile_dir = tmp_path / "ny_ad2_chrome_profile"
    profile_dir.mkdir()
    (profile_dir / "Cookies").write_bytes(b"x")
    (log_dir / "later_check.csv").write_text("a,b\n", encoding="utf-8")
    (log_dir / "app.log").write_text("log", encoding="utf-8")
    output_dir.mkdir()
    (output_dir / "brief.pdf").write_bytes(b"%PDF")
    (output_dir / "sub").mkdir()
    (output_dir / "sub" / "nested.pdf").write_bytes(b"%PDF")
    settings_path.write_text(
        json.dumps({"output_dir": "C:/custom", "last_court": "NY_AD2"}), encoding="utf-8"
    )
    return {
        "log": log_dir,
        "out": output_dir,
        "settings": settings_path,
        "profile": profile_dir,
    }


def test_factory_reset_clears_log_dir_and_restores_defaults(dirs: dict[str, Path]) -> None:
    removed = factory_reset(
        log_dir=dirs["log"], settings_path=dirs["settings"], profile_dir=dirs["profile"]
    )

    assert not (dirs["log"] / "state").exists()
    assert not (dirs["log"] / "screenshots").exists()
    # The current NY AD2 profile (chrome_profile/) is removed via profile_dir.
    assert not dirs["profile"].exists()
    # Legacy profile folders under the log dir are intentionally left alone.
    assert (dirs["log"] / "chrome_profile").exists()
    assert (dirs["log"] / "browser_profile").exists()
    assert not (dirs["log"] / "later_check.csv").exists()
    assert not (dirs["log"] / "app.log").exists()
    # Log dir itself kept so the app can recreate subfolders on next run.
    assert dirs["log"].exists()

    restored, notice = load_settings(dirs["settings"])
    assert restored == dict(DEFAULT_SETTINGS)
    assert notice is None

    assert any(p.endswith("state") for p in removed)


def test_factory_reset_without_output_dir_keeps_pdfs(dirs: dict[str, Path]) -> None:
    factory_reset(
        log_dir=dirs["log"],
        settings_path=dirs["settings"],
        profile_dir=dirs["profile"],
    )

    assert (dirs["out"] / "brief.pdf").exists()
    assert (dirs["out"] / "sub" / "nested.pdf").exists()


def test_factory_reset_with_output_dir_deletes_pdfs(dirs: dict[str, Path]) -> None:
    factory_reset(
        log_dir=dirs["log"], output_dir=dirs["out"], settings_path=dirs["settings"]
    )

    assert not dirs["out"].exists()


def test_factory_reset_creates_missing_settings_file(tmp_path: Path) -> None:
    settings_path = tmp_path / "nested" / "settings.json"

    factory_reset(
        log_dir=tmp_path / "logs",
        settings_path=settings_path,
        profile_dir=tmp_path / "no_such_profile",
    )

    restored, notice = load_settings(settings_path)
    assert restored == dict(DEFAULT_SETTINGS)
    assert notice is None


def test_factory_reset_paths_lists_existing_targets(dirs: dict[str, Path]) -> None:
    paths = factory_reset_paths(dirs["log"], dirs["out"], dirs["profile"])

    names = {p.name for p in paths}
    assert {"state", "screenshots", "ny_ad2_chrome_profile", "collect"} == names
    assert all(p.exists() for p in paths)
    # Legacy profile folder is not a reset target.
    assert all(p.name != "browser_profile" for p in paths)
