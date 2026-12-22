"""Multi-resolution responsive-layout tests (offscreen Qt platform).

Instantiates MainWindow at several target viewport sizes and asserts:
- the window width fits the requested viewport,
- no child widget overflows its parent's bounds,
- each horizontal toolbar row stays on a single line (sum of child
  minimum-widths fits the row).
"""

from __future__ import annotations

import os
from pathlib import Path
from types import SimpleNamespace

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest
from PySide6.QtCore import QSize
from PySide6.QtWidgets import QApplication, QHBoxLayout, QLabel, QPushButton, QWidget

from bpm_court_autoscan.gui.main_window import (
    MainWindow,
    NYWorkflowGuideDialog,
    NY_AD2_COURT_LABEL,
)
from bpm_court_autoscan.gui.responsive import compute_ui_scale

RESOLUTIONS = [
    (1280, 600),
    (1280, 720),
    (1366, 768),
    (1920, 1080),
    (2560, 1440),
]


def _get_or_create_app() -> QApplication:
    app = QApplication.instance()
    if app is None:
        try:
            app = QApplication([])
        except Exception as exc:
            pytest.skip(f"No display available for Qt GUI responsive test: {exc}")
    assert isinstance(app, QApplication)
    return app


def _assert_no_child_overflow(parent) -> list[str]:
    """Return descriptions of visible widgets whose geometry leaves their parent's rect."""
    problems: list[str] = []
    for child in parent.findChildren(QWidget):
        if child.isWindow() or not child.isVisible():
            continue
        p = child.parentWidget()
        if p is None:
            continue
        r = child.geometry()
        pr = p.rect()
        if (
            r.left() < pr.left() - 1
            or r.top() < pr.top() - 1
            or r.right() > pr.right() + 1
            or r.bottom() > pr.bottom() + 1
        ):
            problems.append(
                f"{type(child).__name__} '{child.objectName()}' "
                f"({r.right()}x{r.bottom()}) overflows {type(p).__name__} "
                f"'{p.objectName()}' ({pr.right()}x{pr.bottom()})"
            )
    return problems


def _row_fits(row: QHBoxLayout) -> bool:
    """A horizontal row fits when its layout minimum width fits its rect."""
    return row.minimumSize().width() <= row.geometry().width() + 1


def _toolbar_rows(window: MainWindow) -> list[tuple[str, QHBoxLayout]]:
    """Named toolbar rows that must stay single-line at every resolution."""
    ct = window.collect_tab
    rows: list[tuple[str, QHBoxLayout]] = []
    rows.append(("filter/search row", ct.top_row))
    rows.append(("hit-list action toolbar", ct.action_row))
    return rows


@pytest.mark.parametrize(
    ("width", "height", "upper_bound"),
    [
        (1280, 600, 0.72),
        (1280, 720, 0.90),
        (1366, 768, 0.92),
        (1920, 1080, 1.0),
        (2560, 1440, 1.0),
    ],
)
def test_scale_matches_compact_resolution_targets(
    width: int, height: int, upper_bound: float
) -> None:
    geometry = SimpleNamespace(width=lambda: width, height=lambda: height)
    screen = SimpleNamespace(availableGeometry=lambda: geometry)

    scale = compute_ui_scale(screen, QSize(width, height))

    assert 0.72 <= scale <= upper_bound


@pytest.mark.parametrize("width,height", RESOLUTIONS)
def test_window_fits_viewport_at_resolution(
    tmp_path: Path, width: int, height: int
) -> None:
    app = _get_or_create_app()
    window = MainWindow(settings_path=tmp_path / "settings.json")
    try:
        window.resize(width, height)
        app.processEvents()
        window.show()
        app.processEvents()

        assert window.width() <= width, (
            f"window width {window.width()} exceeds target {width}"
        )
        assert window._ui_scale <= 1.0

        for tab_index in range(4):
            window.tab_bar.setCurrentIndex(tab_index)
            app.processEvents()
            assert window.court_bar.isVisible() is (tab_index == 0)
            for index in range(window.tab_bar.count()):
                assert (
                    window.tab_bar.tabRect(index).width()
                    >= window.tab_bar.tabSizeHint(index).width()
                )

            overflow = _assert_no_child_overflow(window)
            assert not overflow, (
                f"child widgets overflow at {width}x{height}, tab {tab_index}: {overflow}"
            )

            if tab_index == 0:
                assert window.collect_tab.doc_table.isVisible()
                assert window.collect_tab.hit_table.isVisible()
                assert window.collect_tab.step2_pill.isVisible()
                assert window.collect_tab.step3_pill.isVisible()
                assert window.collect_tab.step2_pill.text() == (
                    "2. Select the month and year assigned to you"
                )
                assert window.collect_tab.step3_pill.text() == (
                    "3. Select the day and type to collect from the table, then start the scan"
                )

                for name, row in _toolbar_rows(window):
                    assert _row_fits(row), (
                        f"toolbar '{name}' does not fit on one line at {width}x{height}"
                    )

                collect = window.collect_tab
                assert collect.doc_table.height() > 0
                assert (
                    collect.doc_table.geometry().bottom()
                    < collect.step3_pill.geometry().top()
                )
                assert (
                    collect.step3_pill.geometry().bottom()
                    < collect.start_scan_btn.geometry().top()
                )
                for legacy_progress_widget in (
                    collect.progress_bar,
                    collect.progress_count_label,
                    collect.progress_docket_label,
                ):
                    assert legacy_progress_widget.parent() is None
                assert collect.hit_counter_label.width() >= (
                    collect.hit_counter_label.sizeHint().width()
                )
                for button in (
                    collect.download_all_btn,
                    collect.download_selected_btn,
                    collect.open_pdfs_btn,
                    collect.scan_downloads_btn,
                    collect.mark_btn,
                    collect.copy_case_btn,
                ):
                    assert button.isVisible()
                    assert button.width() >= button.sizeHint().width(), (
                        f"{button.text()} is clipped at {width}x{height}"
                    )
                for label in (
                    collect.step2_pill,
                    collect.step3_pill,
                    collect.hit_counter_label,
                ):
                    assert label.isVisible()
                    if label.wordWrap():
                        assert label.height() >= label.heightForWidth(label.width())
            elif tab_index == 1:
                assert window.hub_tab.table.isVisible()
            elif tab_index == 2:
                assert window.later_check_tab.table.isVisible()
            else:
                assert window.accuracy_tab.manual_csv_edit.isVisible()

            for button in window.findChildren(QPushButton):
                if button.isVisible():
                    assert button.width() >= button.sizeHint().width(), (
                        f"{button.text()} is clipped at {width}x{height}, tab {tab_index}"
                    )
            for label in window.findChildren(QLabel):
                if not label.isVisible():
                    continue
                if label.wordWrap():
                    assert label.height() >= label.heightForWidth(label.width())
                else:
                    assert label.width() >= label.sizeHint().width(), (
                        f"{label.text()} is clipped at {width}x{height}, tab {tab_index}"
                    )

    finally:
        window.close()
        app.processEvents()


@pytest.mark.parametrize("width,height", [(1280, 720), (1920, 1080)])
def test_workflow_guide_button_visible_and_dialog_fits(
    tmp_path: Path, width: int, height: int
) -> None:
    app = _get_or_create_app()
    window = MainWindow(settings_path=tmp_path / "settings.json")
    try:
        window.resize(width, height)
        app.processEvents()
        window.show()
        app.processEvents()

        # Button should be hidden by default (any court other than NY AD2)
        btn = window.workflow_guide_btn
        assert not btn.isVisible()
        assert btn.parentWidget() is window.court_bar

        # Switch to NY AD2 court to make button visible
        window.court_combo.setCurrentIndex(
            window.court_combo.findText("New York — AD2 (NYSCEF)")
        )
        app.processEvents()
        window._set_connect_buttons()
        assert btn.isVisible()
        assert btn.parentWidget() is window.court_bar
        assert btn.width() >= btn.sizeHint().width(), (
            f"workflow guide button is clipped at {width}x{height}"
        )

        dialog = NYWorkflowGuideDialog(parent=window)
        dialog.show()
        app.processEvents()
        # Scroll-area viewports may legitimately be smaller than their scrollable
        # content; exclude those from the overflow check.
        overflow = [
            problem
            for problem in _assert_no_child_overflow(dialog)
            if "qt_scrollarea_viewport" not in problem
        ]
        assert not overflow, (
            f"guide dialog overflows at {width}x{height}: {overflow}"
        )
        for _type in (QPushButton,):
            for button in dialog.findChildren(_type):
                if button.isVisible():
                    assert button.width() >= button.sizeHint().width(), (
                        f"{button.text()} is clipped in guide dialog at {width}x{height}"
                    )
        for label in dialog.findChildren(QLabel):
            if not label.isVisible():
                continue
            assert label.height() >= label.heightForWidth(label.width()), (
                f"{label.text()[:40]!r} is clipped in guide dialog at {width}x{height}"
            )
        dialog.close()
        app.processEvents()
    finally:
        window.close()
        app.processEvents()
