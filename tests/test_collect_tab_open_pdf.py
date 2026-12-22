"""Tests for opening source PDFs via double-click in the CollectTab document table."""

from __future__ import annotations

from pathlib import Path
from unittest.mock import patch

import pytest

from bpm_court_autoscan.gui.collect_tab import CollectTab
from bpm_court_autoscan.motion_list import (
    KIND_MOTION_LIST,
    HandDown,
    MonthOption,
)
from bpm_court_autoscan.state import new_month_state


pytest.importorskip("PySide6.QtWidgets")

from PySide6.QtCore import QUrl  # noqa: E402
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


def _doc(name: str, kind: str = KIND_MOTION_LIST) -> HandDown:
    return HandDown(
        kind=kind,
        date="DECEMBER 14, 2026",
        filename=name,
        url=f"https://example.test/{name}",
        date_iso="2026-12-14",
    )


def _load_state_with_document(tab: CollectTab, name: str, url: str) -> None:
    tab._current_month_key = "2026-12"
    tab._months = [_month(2026, 12)]
    tab._state = new_month_state("2026-12")
    tab._state["documents"][name] = {
        "kind": KIND_MOTION_LIST,
        "date": "DECEMBER 14, 2026",
        "filename": name,
        "url": url,
        "date_iso": "2026-12-14",
        "status": "Not scanned",
        "dockets": [],
    }
    tab._documents = [HandDown(
        kind=KIND_MOTION_LIST,
        date="DECEMBER 14, 2026",
        filename=name,
        url=url,
        date_iso="2026-12-14",
    )]
    tab._refresh_all_views()


def test_double_click_opens_local_copy(collect_tab: CollectTab, tmp_path: Path) -> None:
    name = "12-14-2026_MOTION_LIST.pdf"
    url = f"https://example.test/{name}"
    _load_state_with_document(collect_tab, name, url)
    listing_dir = tmp_path / "out" / "12-14-2026_MOTION_LIST"
    listing_dir.mkdir(parents=True, exist_ok=True)
    local_pdf = listing_dir / name
    local_pdf.write_bytes(b"%PDF-1.4 test")

    opened: list[QUrl] = []
    with patch(
        "bpm_court_autoscan.gui.collect_tab.QDesktopServices.openUrl",
        side_effect=lambda u: opened.append(u),
    ):
        collect_tab._on_doc_double_clicked(0, 2)

    assert opened == [QUrl.fromLocalFile(str(local_pdf))]


def test_double_click_opens_stored_url_without_local_copy(
    collect_tab: CollectTab, tmp_path: Path
) -> None:
    name = "12-14-2026_HANDDOWN_LIST.pdf"
    url = f"https://example.test/{name}"
    _load_state_with_document(collect_tab, name, url)

    opened: list[QUrl] = []
    with patch(
        "bpm_court_autoscan.gui.collect_tab.QDesktopServices.openUrl",
        side_effect=lambda u: opened.append(u),
    ):
        collect_tab._on_doc_double_clicked(0, 2)

    assert opened == [QUrl(url)]


def test_double_click_without_url_shows_status_message(
    collect_tab: CollectTab, tmp_path: Path
) -> None:
    name = "missing.pdf"
    _load_state_with_document(collect_tab, name, "")
    collect_tab._state["documents"][name]["url"] = ""

    status_messages: list[str] = []
    collect_tab._on_status = lambda msg, *a, **k: status_messages.append(msg)

    opened: list[QUrl] = []
    with patch(
        "bpm_court_autoscan.gui.collect_tab.QDesktopServices.openUrl",
        side_effect=lambda u: opened.append(u),
    ):
        collect_tab._on_doc_double_clicked(0, 2)

    assert opened == []
    assert status_messages == [f"No source PDF recorded for {name}"]


def test_double_click_local_copy_takes_precedence_over_url(
    collect_tab: CollectTab, tmp_path: Path
) -> None:
    name = "12-14-2026_MOTION_LIST.pdf"
    url = f"https://example.test/{name}"
    _load_state_with_document(collect_tab, name, url)
    listing_dir = tmp_path / "out" / "12-14-2026_MOTION_LIST"
    listing_dir.mkdir(parents=True, exist_ok=True)
    local_pdf = listing_dir / name
    local_pdf.write_bytes(b"%PDF-1.4 test")

    opened: list[QUrl] = []
    with patch(
        "bpm_court_autoscan.gui.collect_tab.QDesktopServices.openUrl",
        side_effect=lambda u: opened.append(u),
    ):
        collect_tab._on_doc_double_clicked(0, 2)

    assert len(opened) == 1
    assert opened[0].isLocalFile()
    assert not opened[0].toString().startswith("http")


def test_single_click_selection_still_works(collect_tab: CollectTab, tmp_path: Path) -> None:
    name = "12-14-2026_MOTION_LIST.pdf"
    url = f"https://example.test/{name}"
    _load_state_with_document(collect_tab, name, url)

    opened: list[QUrl] = []
    with patch(
        "bpm_court_autoscan.gui.collect_tab.QDesktopServices.openUrl",
        side_effect=lambda u: opened.append(u),
    ):
        collect_tab.doc_table.selectRow(0)
        QApplication.processEvents()

    assert collect_tab.doc_table.currentRow() == 0
    assert opened == []
