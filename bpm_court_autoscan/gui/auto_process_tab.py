"""Auto-Process(Include/Exclude) tab: batch sorting, Lexis CDP, rules, and audit results."""

from __future__ import annotations

import html
import os
import re
import tempfile
from pathlib import Path
from typing import Any, Callable

from PySide6.QtCore import Qt, QTimer, QUrl, Signal
from PySide6.QtGui import QColor, QDesktopServices, QPainter, QPen, QPixmap, QTextCursor
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QDialog,
    QFileDialog,
    QFrame,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QLineEdit,
    QMessageBox,
    QPlainTextEdit,
    QProgressBar,
    QPushButton,
    QSizePolicy,
    QSplitter,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from bpm_court_autoscan.gui.theme import (
    TEXT_PRIMARY,
    TEXT_SECONDARY,
    mono_font,
)
from bpm_court_autoscan.gui.worker import (
    LexisConnectWorker,
    LexisStatusWorker,
    ProcessorWorker,
)
from bpm_court_autoscan.include_exclude_process.folder_verifier import (
    move_between_categories,
)
from bpm_court_autoscan.include_exclude_process.lexis_profile import lexis_profile_dir
from bpm_court_autoscan.include_exclude_process.pipeline import run_auto_process
from bpm_court_autoscan.include_exclude_process.rules_engine import _humanize_reason

LEXIS_SITES: dict[str, dict[str, str]] = {
    "Lexis Advance  —  Classic / Light (advance.lexis.com)": {
        "key": "lexis_advance",
        "url": "https://advance.lexis.com/usresearchhome/",
        "hint": "Classic white-themed interface with top 'Search for / starting in / within' bar.",
    },
    "Lexis+  —  New UI / Dark (plus.lexis.com)": {
        "key": "lexis_plus",
        "url": "https://plus.lexis.com/zhome/",
        "hint": "Newer dark-themed interface with left sidebar (Legal Research, Folders, History).",
    },
}

_SPINNER_FRAMES = ("⠋", "⠙", "⠹", "⠸", "⠼", "⠴", "⠦", "⠧", "⠇", "⠏")

_LOG_LEVEL_COLORS = {
    "INFO": "#34d399",
    "PROCESSING": "#38bdf8",
    "OK": "#34d399",
    "SUCCESS": "#34d399",
    "WARNING": "#fbbf24",
    "ERROR": "#fca5a5",
}

_STATUS_BADGE_STYLES: dict[str, tuple[str, str, str, str]] = {
    # category: (display_text, text_color, bg_rgba, border_color)
    "INCLUDED": ("INCLUDED", "#34d399", "rgba(16, 185, 129, 0.12)", "rgba(16, 185, 129, 0.35)"),
    "EXCLUDED": ("EXCLUDED", "#fca5a5", "rgba(239, 68, 68, 0.16)", "rgba(239, 68, 68, 0.55)"),
    "NEEDS_REVIEW": ("NEEDS REVIEW", "#fbbf24", "rgba(245, 158, 11, 0.14)", "#78350f"),
}


class _MetricCard(QFrame):
    """Compact summary KPI card styled to match the Ohio slate & emerald palette."""

    def __init__(
        self,
        title: str,
        value: str,
        subtitle: str,
        accent_color: str,
        *,
        active: bool = False,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        self.setMinimumHeight(74)
        self._accent = accent_color
        self._active = active
        self._apply_style()

        layout = QVBoxLayout(self)
        layout.setContentsMargins(12, 10, 12, 10)
        layout.setSpacing(4)

        top_row = QHBoxLayout()
        top_row.setSpacing(6)
        self.title_lbl = QLabel(title)
        self.title_lbl.setStyleSheet(
            f"color: {TEXT_PRIMARY}; font-size: 11px; font-weight: 600; "
            "background: transparent; border: none;"
        )
        top_row.addWidget(self.title_lbl)
        top_row.addStretch(1)

        dot = QLabel("●")
        dot.setStyleSheet(
            f"color: {accent_color}; font-size: 8px; background: transparent; border: none;"
        )
        top_row.addWidget(dot)
        layout.addLayout(top_row)

        val_color = "#f8fafc" if active else accent_color
        self.value_lbl = QLabel(value)
        self.value_lbl.setStyleSheet(
            f"color: {val_color}; font-size: 20px; font-weight: 700; "
            "background: transparent; border: none;"
        )
        layout.addWidget(self.value_lbl)

        self.sub_lbl = QLabel(subtitle)
        self.sub_lbl.setStyleSheet(
            "color: #94a3b8; font-size: 10px; background: transparent; border: none;"
        )
        self.sub_lbl.setAlignment(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter)
        layout.addWidget(self.sub_lbl)

    def _apply_style(self) -> None:
        border = "#10b981" if self._active else "#1e293b"
        bg = "#0f172a" if self._active else "#0b1220"
        self.setStyleSheet(
            f"QFrame {{"
            f"  background-color: {bg};"
            f"  border: 1px solid {border};"
            f"  border-radius: 8px;"
            f"}}"
            "QFrame:hover {"
            "  background-color: #172033;"
            "  border-color: #334155;"
            "}"
        )

    def set_active(self, active: bool) -> None:
        self._active = active
        self._apply_style()

    def set_value(self, value: str) -> None:
        self.value_lbl.setText(value)


class _StatusBadgeCell(QWidget):
    """Centered pill badge widget for the Status column (prevents overlapping text)."""

    def __init__(self, category: str, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setStyleSheet("background: transparent; border: none;")
        layout = QHBoxLayout(self)
        layout.setContentsMargins(8, 6, 8, 6)
        layout.setSpacing(0)

        cat = (category or "UNKNOWN").upper().replace(" ", "_")
        text, fg, bg, border = _STATUS_BADGE_STYLES.get(
            cat,
            (cat.replace("_", " "), "#cbd5e1", "rgba(148, 163, 184, 0.14)", "#475569"),
        )
        pill = QLabel(text)
        pill.setAlignment(Qt.AlignmentFlag.AlignCenter)
        pill.setStyleSheet(
            f"QLabel {{"
            f"  color: {fg};"
            f"  background-color: {bg};"
            f"  border: 1px solid {border};"
            f"  border-radius: 10px;"
            f"  font-size: 10px;"
            f"  font-weight: 700;"
            f"  padding: 3px 9px;"
            f"}}"
        )
        layout.addStretch(1)
        layout.addWidget(pill, 0, Qt.AlignmentFlag.AlignCenter)
        layout.addStretch(1)


class _DeveloperProcessorLogDialog(QDialog):
    """Popup dialog matching the Ohio slate & emerald palette."""

    def __init__(self, log_widget: QPlainTextEdit, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setWindowTitle("Developer Processor Log")
        self.resize(780, 480)
        self.setStyleSheet(
            "QDialog {"
            "  background-color: #0f172a;"
            "  color: #e2e8f0;"
            "}"
        )

        layout = QVBoxLayout(self)
        layout.setContentsMargins(14, 14, 14, 14)
        layout.setSpacing(12)

        self.log_view = log_widget
        self.log_view.setStyleSheet(
            "QPlainTextEdit {"
            "  background-color: #0b1220;"
            "  border: 1px solid #1e293b;"
            "  border-radius: 6px;"
            "  color: #34d399;"
            "  padding: 10px;"
            "  selection-background-color: #065f46;"
            "}"
        )
        layout.addWidget(self.log_view, 1)

        btn_row = QHBoxLayout()
        btn_row.setSpacing(8)

        btn_style = (
            "QPushButton {"
            "  background-color: #1e293b;"
            "  border: 1px solid #334155;"
            "  border-radius: 6px;"
            "  color: #e2e8f0;"
            "  font-size: 12px;"
            "  font-weight: 600;"
            "  padding: 6px 14px;"
            "}"
            "QPushButton:hover {"
            "  background-color: #273549;"
            "  border-color: #475569;"
            "  color: #f8fafc;"
            "}"
        )

        self.clear_btn = QPushButton("🗑  Clear Log")
        self.clear_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.clear_btn.setStyleSheet(btn_style)
        self.clear_btn.clicked.connect(self.log_view.clear)
        btn_row.addWidget(self.clear_btn)

        btn_row.addStretch(1)

        self.close_btn = QPushButton("Close")
        self.close_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.close_btn.setStyleSheet(btn_style)
        self.close_btn.clicked.connect(self.close)
        btn_row.addWidget(self.close_btn)

        layout.addLayout(btn_row)


class AutoProcessTab(QWidget):
    """Tab for Auto-Process (Include/Exclude) batch sorting and BPM audit results."""

    folders_changed = Signal(str, str)
    lexis_site_changed = Signal(str, str)
    run_requested = Signal()
    stop_requested = Signal()

    def __init__(
        self,
        config: dict[str, Any],
        on_status: Callable[[str], None] | None = None,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self.config = config
        self._on_status = on_status
        self.processor_log = QPlainTextEdit()
        self.processor_log.setReadOnly(True)
        self.processor_log.setFont(mono_font(9))
        self.processor_log.setPlaceholderText(
            "Developer processor log ready — events will appear here..."
        )
        self._log_dialog: _DeveloperProcessorLogDialog | None = None

        self._spinner_idx = 0
        self._lexis_state = "disconnected"
        self._connecting_message = "Connecting to Lexis via Chrome CDP..."
        self._lexis_spinner_timer = QTimer(self)
        self._lexis_spinner_timer.setInterval(90)
        self._lexis_spinner_timer.timeout.connect(self._tick_lexis_spinner)

        self._records: list[dict[str, Any]] = []
        self._elapsed_timer = QTimer(self)
        self._elapsed_timer.setInterval(1000)
        self._elapsed_timer.timeout.connect(self._tick_elapsed)
        self._elapsed_seconds = 0
        self._processor_worker: ProcessorWorker | None = None
        self._lexis_worker: LexisConnectWorker | LexisStatusWorker | None = None

        # Per-process counters synchronized with the 3 BPM checkboxes
        self._dupla_checked_count = 0
        self._dupla_match_count = 0
        self._attach_deleted_pages = 0
        self._attach_cleaned_pdfs = 0
        self._body_violation_count = 0
        self._current_total_pdfs = 0
        self._current_index = 0
        self._current_status_text = ""

        self._build_ui()
        self.set_lexis_state("disconnected")

        # --- Wire up signals -------------------------------------------------
        self.run_btn.clicked.connect(self._on_run_requested)
        self.stop_btn.clicked.connect(self._on_stop_requested)
        self.open_pdf_btn.clicked.connect(self._open_selected_pdf)
        self.open_output_btn.clicked.connect(self._open_output_folder)
        self.exclude_btn.clicked.connect(self._exclude_selected)
        self.approve_btn.clicked.connect(self._approve_selected)
        self.filter_combo.currentTextChanged.connect(lambda _t: self._apply_filters())
        self.search_edit.textChanged.connect(lambda _t: self._apply_filters())
        self.results_table.itemSelectionChanged.connect(self._on_row_selection_changed)

        self._connect_kpi_card(self.card_total, "ALL")
        self._connect_kpi_card(self.card_included, "INCLUDED")
        self._connect_kpi_card(self.card_excluded, "EXCLUDED")
        self._connect_kpi_card(self.card_needs_review, "NEEDS_REVIEW")
        self._connect_kpi_card(self.card_cleaned, "CLEANED")
        self._connect_kpi_card(self.card_sticky, "STICKY_NOTES")

    def _build_ui(self) -> None:
        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)

        self.splitter = QSplitter(Qt.Orientation.Horizontal)
        self.splitter.setHandleWidth(12)
        self.splitter.addWidget(self._build_left_panel())
        self.splitter.addWidget(self._build_right_panel())
        self.splitter.setStretchFactor(0, 38)
        self.splitter.setStretchFactor(1, 62)
        self.splitter.setChildrenCollapsible(False)
        root.addWidget(self.splitter, 1)

    # --- Left Panel ---------------------------------------------------------

    def _build_green_checkbox_qss(self) -> str:
        """Return QSS with pixel-identical unchecked and checked green checkbox icons."""
        tmp = Path(tempfile.gettempdir())
        unchecked_path = tmp / "bpm_chk_green_unchecked.png"
        hover_path = tmp / "bpm_chk_green_hover.png"
        checked_path = tmp / "bpm_chk_green_checked.png"

        def _render_box(path: Path, border: str, fill: QColor, checked: bool = False) -> None:
            if path.exists():
                return
            pix = QPixmap(32, 32)
            pix.fill(Qt.GlobalColor.transparent)
            p = QPainter(pix)
            p.setRenderHint(QPainter.RenderHint.Antialiasing)
            p.setBrush(fill)
            p.setPen(QPen(QColor(border), 2.4))
            p.drawRoundedRect(2, 2, 28, 28, 6, 6)
            if checked:
                check_pen = QPen(QColor("#34d399"), 3.6)
                check_pen.setCapStyle(Qt.PenCapStyle.RoundCap)
                check_pen.setJoinStyle(Qt.PenJoinStyle.RoundJoin)
                p.setPen(check_pen)
                p.drawLine(8, 16, 14, 22)
                p.drawLine(14, 22, 24, 10)
            p.end()
            pix.save(str(path), "PNG")

        _render_box(unchecked_path, "#475569", QColor("#0f172a"), checked=False)
        _render_box(hover_path, "#10b981", QColor("#0f172a"), checked=False)
        _render_box(checked_path, "#10b981", QColor(16, 185, 129, 38), checked=True)

        return (
            "QCheckBox {"
            "  color: #e2e8f0;"
            "  font-size: 12px;"
            "  spacing: 8px;"
            "  background: transparent;"
            "}"
            "QCheckBox::indicator {"
            "  width: 16px;"
            "  height: 16px;"
            "  border: none;"
            "  background: transparent;"
            f"  image: url('{unchecked_path.as_posix()}');"
            "}"
            "QCheckBox::indicator:hover {"
            f"  image: url('{hover_path.as_posix()}');"
            "}"
            "QCheckBox::indicator:checked {"
            f"  image: url('{checked_path.as_posix()}');"
            "}"
        )

    def _build_left_panel(self) -> QWidget:
        container = QWidget()
        col = QVBoxLayout(container)
        col.setContentsMargins(0, 0, 0, 0)
        col.setSpacing(10)

        control_h = 32
        btn_w = 88

        # 1. Lexis Connection (Chrome CDP)
        lexis_card = QFrame()
        lexis_card.setObjectName("PanelFrame")
        ll = QVBoxLayout(lexis_card)
        ll.setContentsMargins(14, 12, 14, 12)
        ll.setSpacing(8)

        lexis_hdr = QHBoxLayout()
        sec1 = QLabel("1. Lexis Connection (Chrome CDP)")
        sec1.setObjectName("StepGuidePill")
        lexis_hdr.addWidget(sec1)
        lexis_hdr.addStretch(1)

        port_lbl = QLabel("Port:")
        port_lbl.setObjectName("SecondaryLabel")
        lexis_hdr.addWidget(port_lbl)

        self.cdp_port_edit = QLineEdit("9222")
        self.cdp_port_edit.setReadOnly(True)
        self.cdp_port_edit.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.cdp_port_edit.setFixedSize(56, control_h - 4)
        self.cdp_port_edit.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.cdp_port_edit.setToolTip("Default Chrome DevTools Protocol (CDP) port (read-only)")
        self.cdp_port_edit.setStyleSheet(
            "QLineEdit {"
            "  background-color: #111827;"
            "  border: 1px solid #334155;"
            "  border-radius: 6px;"
            "  color: #94a3b8;"
            "  font-size: 11px;"
            "  font-weight: 600;"
            "}"
        )
        lexis_hdr.addWidget(self.cdp_port_edit)
        ll.addLayout(lexis_hdr)

        site_row = QHBoxLayout()
        site_row.setSpacing(8)
        site_lbl = QLabel("Lexis Site:")
        site_lbl.setObjectName("SecondaryLabel")
        site_lbl.setStyleSheet("font-weight: 600; color: #cbd5e1;")
        site_row.addWidget(site_lbl)

        self.lexis_site_combo = QComboBox()
        self.lexis_site_combo.addItems(list(LEXIS_SITES.keys()))
        self.lexis_site_combo.setMinimumHeight(control_h)
        self.lexis_site_combo.setSizePolicy(
            QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed
        )
        self.lexis_site_combo.currentTextChanged.connect(self._on_lexis_site_changed)
        site_row.addWidget(self.lexis_site_combo, 1)
        ll.addLayout(site_row)

        self.lexis_site_hint_lbl = QLabel()
        self.lexis_site_hint_lbl.setStyleSheet(
            "color: #94a3b8; font-size: 10px; background: transparent; border: none;"
        )
        self.lexis_site_hint_lbl.setWordWrap(True)
        ll.addWidget(self.lexis_site_hint_lbl)
        self._apply_lexis_site_hint(self.lexis_site_combo.currentText())

        self.lexis_status_lbl = QLabel()
        self.lexis_status_lbl.setWordWrap(True)
        ll.addWidget(self.lexis_status_lbl)

        lexis_hint = QLabel(
            "Connects to the selected Lexis site via Chrome CDP "
            "(your login stays saved for next time)."
        )
        lexis_hint.setObjectName("SecondaryLabel")
        lexis_hint.setWordWrap(True)
        ll.addWidget(lexis_hint)

        lexis_btn_row = QHBoxLayout()
        lexis_btn_row.setSpacing(6)
        self.open_lexis_btn = QPushButton("1. Connect to Lexis")
        self.open_lexis_btn.setObjectName("OutlineGreenButton")
        self.open_lexis_btn.setMinimumHeight(control_h)
        self.open_lexis_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.open_lexis_btn.clicked.connect(self._on_connect_btn_clicked)
        lexis_btn_row.addWidget(self.open_lexis_btn)

        self.check_lexis_btn = QPushButton("↻  2. Check Status")
        self.check_lexis_btn.setMinimumHeight(control_h)
        self.check_lexis_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.check_lexis_btn.clicked.connect(self._on_check_status_clicked)
        lexis_btn_row.addWidget(self.check_lexis_btn)

        lexis_btn_row.addStretch(1)
        ll.addLayout(lexis_btn_row)

        col.addWidget(lexis_card)

        # 2. Batch & Output Folders
        batch_card = QFrame()
        batch_card.setObjectName("PanelFrame")
        bl = QVBoxLayout(batch_card)
        bl.setContentsMargins(14, 12, 14, 12)
        bl.setSpacing(8)

        sec2 = QLabel("2. Collected and Processed Documents Folder")
        sec2.setObjectName("StepGuidePill")
        bl.addWidget(sec2, 0, Qt.AlignmentFlag.AlignLeft)

        collected_lbl = QLabel("Collected Documents:")
        collected_lbl.setObjectName("SecondaryLabel")
        collected_lbl.setStyleSheet("font-weight: 600; color: #34d399;")
        bl.addWidget(collected_lbl)

        collected_path_row = QHBoxLayout()
        collected_path_row.setSpacing(8)
        self.collected_dir_combo = QComboBox()
        self.collected_dir_combo.setEditable(True)
        self.collected_dir_combo.setInsertPolicy(QComboBox.InsertPolicy.NoInsert)
        self.collected_dir_combo.setMinimumHeight(control_h)
        self.collected_dir_combo.setSizePolicy(
            QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed
        )
        self.collected_dir_combo.lineEdit().setReadOnly(True)
        self.collected_dir_combo.lineEdit().setPlaceholderText(
            "Select collected documents folder..."
        )
        self.collected_dir_combo.currentTextChanged.connect(self._on_folder_selection_changed)
        collected_path_row.addWidget(self.collected_dir_combo, 1)

        self.browse_collected_btn = QPushButton("Browse...")
        self.browse_collected_btn.setFixedSize(btn_w, control_h)
        self.browse_collected_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.browse_collected_btn.clicked.connect(self._browse_collected_dir)
        collected_path_row.addWidget(self.browse_collected_btn)
        bl.addLayout(collected_path_row)

        dest_lbl = QLabel("Processed Documents Destination:")
        dest_lbl.setObjectName("SecondaryLabel")
        bl.addWidget(dest_lbl)

        dest_path_row = QHBoxLayout()
        dest_path_row.setSpacing(8)
        self.processed_dir_combo = QComboBox()
        self.processed_dir_combo.addItems(
            [
                "Safe Copy -> <Batch>_PROCESSED (Keep source untouched)",
                "Sort In-Place -> Directly inside Source Folder",
            ]
        )
        self.processed_dir_combo.setMinimumHeight(control_h)
        self.processed_dir_combo.setSizePolicy(
            QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed
        )
        self.processed_dir_combo.currentTextChanged.connect(self._on_folder_selection_changed)
        dest_path_row.addWidget(self.processed_dir_combo, 1)

        self.browse_processed_btn = QPushButton("Output...")
        self.browse_processed_btn.setFixedSize(btn_w, control_h)
        self.browse_processed_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.browse_processed_btn.clicked.connect(self._browse_processed_dir)
        dest_path_row.addWidget(self.browse_processed_btn)
        bl.addLayout(dest_path_row)

        col.addWidget(batch_card)

        # 3. BPM Rules & Process Options
        rules_card = QFrame()
        rules_card.setObjectName("PanelFrame")
        rl = QVBoxLayout(rules_card)
        rl.setContentsMargins(14, 10, 14, 10)
        rl.setSpacing(6)

        rules_hdr = QHBoxLayout()
        rules_hdr.setSpacing(8)
        sec3 = QLabel("3. BPM Rules & Process Options")
        sec3.setObjectName("StepGuidePill")
        rules_hdr.addWidget(sec3)
        rules_hdr.addStretch(1)

        court_lbl = QLabel("Jurisdiction:")
        court_lbl.setObjectName("SecondaryLabel")
        court_lbl.setStyleSheet("font-weight: 600; color: #cbd5e1; font-size: 11px;")
        rules_hdr.addWidget(court_lbl)

        self.court_mode_combo = QComboBox()
        self.court_mode_combo.addItems(["AUTO", "NY", "KY", "OH"])
        self.court_mode_combo.setMinimumWidth(86)
        self.court_mode_combo.setMaximumWidth(96)
        self.court_mode_combo.setSizeAdjustPolicy(
            QComboBox.SizeAdjustPolicy.AdjustToContents
        )
        self.court_mode_combo.setFixedHeight(28)
        self.court_mode_combo.setStyleSheet(
            "QComboBox {"
            "  padding: 2px 10px 2px 10px;"
            "  min-width: 64px;"
            "}"
            "QComboBox::drop-down {"
            "  width: 20px;"
            "  border: none;"
            "}"
        )
        self.court_mode_combo.setToolTip(
            "Select the appellate court rule profile (AUTO detects from each PDF)."
        )
        rules_hdr.addWidget(self.court_mode_combo)
        rl.addLayout(rules_hdr)

        self.chk_lexis_dupla = QCheckBox("Check for Lexis Advance Duplicates (DupLA)")
        self.chk_lexis_dupla.setChecked(True)
        self.chk_lexis_dupla.setCursor(Qt.CursorShape.PointingHandCursor)
        self.chk_lexis_dupla.setToolTip(
            "Matches docket, court, title, and date via port 9222 before sorting."
        )
        rl.addWidget(self.chk_lexis_dupla)

        self.chk_delete_appendix = QCheckBox("Auto-Delete Removable Attachment Pages")
        self.chk_delete_appendix.setChecked(True)
        self.chk_delete_appendix.setCursor(Qt.CursorShape.PointingHandCursor)
        self.chk_delete_appendix.setToolTip(
            "Deletes flagged Westlaw, medical, bank, personal-info, photo, and reverse-side scan "
            "pages from removable appendices/attachments when the brief stays intact."
        )
        rl.addWidget(self.chk_delete_appendix)

        self.chk_exclude_body = QCheckBox("Exclude Body Violations (Full Address / PII / Illegible)")
        self.chk_exclude_body.setChecked(True)
        self.chk_exclude_body.setCursor(Qt.CursorShape.PointingHandCursor)
        self.chk_exclude_body.setToolTip(
            "Excludes the entire PDF if prohibited content (full residential address, victim name, "
            "graphic descriptions, or illegible text) appears in the document body."
        )
        rl.addWidget(self.chk_exclude_body)

        self.chk_clean_mode = QCheckBox("Upload-Ready Output (Clean Mode)")
        self.chk_clean_mode.setChecked(True)
        self.chk_clean_mode.setCursor(Qt.CursorShape.PointingHandCursor)
        self.chk_clean_mode.setToolTip(
            "Outputs only INCLUDED/ and EXCLUDED/ folders with no extra backup files."
        )
        rl.addWidget(self.chk_clean_mode)

        chk_style = self._build_green_checkbox_qss()
        for chk in (
            self.chk_lexis_dupla,
            self.chk_delete_appendix,
            self.chk_exclude_body,
            self.chk_clean_mode,
        ):
            chk.setStyleSheet(chk_style)

        col.addWidget(rules_card)

        # Action row: Start Check & Sort / Stop
        run_row = QHBoxLayout()
        run_row.setSpacing(8)
        self.run_btn = QPushButton("▶  Start Check && Sort")
        self.run_btn.setObjectName("PrimaryButton")
        self.run_btn.setMinimumHeight(control_h)
        self.run_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.run_btn.setStyleSheet(
            "QPushButton#PrimaryButton {"
            "  background-color: #10b981;"
            "  border: 1px solid #34d399;"
            "  border-radius: 6px;"
            "  color: #052e16;"
            "  font-size: 12px;"
            "  font-weight: 700;"
            "  padding: 0px 16px;"
            "}"
            "QPushButton#PrimaryButton:hover {"
            "  background-color: #34d399;"
            "  border-color: #6ee7b7;"
            "  color: #052e16;"
            "}"
            "QPushButton#PrimaryButton:pressed {"
            "  background-color: #059669;"
            "  border-color: #10b981;"
            "  color: #ecfdf5;"
            "}"
            "QPushButton#PrimaryButton:disabled {"
            "  background-color: #164e3d;"
            "  border-color: #1f6b53;"
            "  color: #6ee7b7;"
            "}"
        )
        self.run_btn.clicked.connect(self.run_requested.emit)
        run_row.addWidget(self.run_btn)

        self.stop_btn = QPushButton("☐  Stop")
        self.stop_btn.setEnabled(False)
        self.stop_btn.setMinimumHeight(control_h)
        self.stop_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.stop_btn.clicked.connect(self.stop_requested.emit)
        run_row.addWidget(self.stop_btn)

        run_row.addStretch(1)
        col.addLayout(run_row)

        # 4. Scan Progress card with live 3-process telemetry & square expand button
        progress_card = QFrame()
        progress_card.setObjectName("PanelFrame")
        pl = QVBoxLayout(progress_card)
        pl.setContentsMargins(14, 12, 14, 12)
        pl.setSpacing(8)

        prog_hdr = QHBoxLayout()
        prog_hdr.setSpacing(8)
        self.progress_label = QLabel("Idle — select a batch folder and click Start Check & Sort")
        self.progress_label.setStyleSheet(
            "color: #cbd5e1; font-size: 11px; font-weight: 600; background: transparent;"
        )
        prog_hdr.addWidget(self.progress_label, 1)

        self.progress_meta = QLabel("00:00  •  0%")
        self.progress_meta.setStyleSheet(
            "color: #94a3b8; font-size: 11px; font-weight: 600; background: transparent;"
        )
        prog_hdr.addWidget(self.progress_meta)

        self.expand_log_btn = QPushButton("↗")
        self.expand_log_btn.setToolTip("Open Developer Processor Log")
        self.expand_log_btn.setFixedSize(26, 26)
        self.expand_log_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.expand_log_btn.setStyleSheet(
            "QPushButton {"
            "  background-color: #1e293b;"
            "  border: 1px solid #334155;"
            "  border-radius: 6px;"
            "  color: #cbd5e1;"
            "  font-size: 12px;"
            "  font-weight: 700;"
            "  min-width: 24px; max-width: 24px;"
            "  min-height: 24px; max-height: 24px;"
            "  padding: 0px;"
            "}"
            "QPushButton:hover {"
            "  background-color: #273549;"
            "  border-color: #475569;"
            "  color: #f8fafc;"
            "}"
        )
        self.expand_log_btn.clicked.connect(self._open_log_dialog)
        prog_hdr.addWidget(self.expand_log_btn)
        pl.addLayout(prog_hdr)

        self.progress_bar = QProgressBar()
        self.progress_bar.setRange(0, 100)
        self.progress_bar.setValue(0)
        self.progress_bar.setTextVisible(False)
        self.progress_bar.setFixedHeight(8)
        self.progress_bar.setStyleSheet(
            "QProgressBar {"
            "  background-color: #1e293b;"
            "  border: none;"
            "  border-radius: 4px;"
            "}"
            "QProgressBar::chunk {"
            "  background-color: #10b981;"
            "  border-radius: 4px;"
            "}"
        )
        pl.addWidget(self.progress_bar)

        steps_row = QHBoxLayout()
        steps_row.setSpacing(6)
        self._step_pill_dupla = QLabel()
        self._step_pill_attach = QLabel()
        self._step_pill_body = QLabel()
        for lbl in (self._step_pill_dupla, self._step_pill_attach, self._step_pill_body):
            lbl.setAlignment(Qt.AlignmentFlag.AlignCenter)
            lbl.setWordWrap(True)
            steps_row.addWidget(lbl, 1)
        pl.addLayout(steps_row)

        self.progress_detail_lbl = QLabel(
            "DupLA: ready  •  Attachments: ready  •  Body Rules: ready"
        )
        self.progress_detail_lbl.setWordWrap(True)
        self.progress_detail_lbl.setStyleSheet(
            "color: #94a3b8; font-size: 10px; background: transparent; border: none;"
        )
        pl.addWidget(self.progress_detail_lbl)

        col.addWidget(progress_card)
        col.addStretch(1)

        for chk in (self.chk_lexis_dupla, self.chk_delete_appendix, self.chk_exclude_body):
            chk.toggled.connect(self._refresh_process_telemetry)
        self._refresh_process_telemetry()

        return container

    # --- Right Panel (Responsive, Aligned UI/UX) ----------------------------

    def _build_right_panel(self) -> QFrame:
        panel = QFrame()
        panel.setObjectName("PanelFrame")
        layout = QVBoxLayout(panel)
        layout.setContentsMargins(16, 14, 16, 14)
        layout.setSpacing(12)

        util_btn_style = (
            "QPushButton {"
            "  background-color: #1e293b;"
            "  border: 1px solid #334155;"
            "  border-radius: 6px;"
            "  color: #e2e8f0;"
            "  font-size: 11px;"
            "  font-weight: 600;"
            "  padding: 0px 12px;"
            "}"
            "QPushButton:hover {"
            "  background-color: #273549;"
            "  border-color: #475569;"
            "  color: #f8fafc;"
            "}"
        )

        green_outline_style = (
            "QPushButton {"
            "  background-color: rgba(16, 185, 129, 0.12);"
            "  border: 1px solid rgba(16, 185, 129, 0.35);"
            "  border-radius: 6px;"
            "  color: #34d399;"
            "  font-size: 11px;"
            "  font-weight: 600;"
            "  padding: 0px 12px;"
            "}"
            "QPushButton:hover {"
            "  background-color: rgba(16, 185, 129, 0.20);"
            "  border-color: #10b981;"
            "  color: #6ee7b7;"
            "}"
        )

        # 1. Top header bar
        hdr = QHBoxLayout()
        hdr.setSpacing(8)
        title = QLabel("Include & Exclude Results")
        title.setObjectName("TitleLabel")
        title.setStyleSheet(
            "color: #f8fafc; font-weight: 700; font-size: 15px; background: transparent;"
        )
        hdr.addWidget(title)
        hdr.addStretch(1)
        layout.addLayout(hdr)

        # 2. Single-row equal-width 6 KPI metric cards
        cards_row = QHBoxLayout()
        cards_row.setSpacing(10)

        self.card_total = _MetricCard("Total PDFs", "0", "All scanned", "#10b981", active=True)
        self.card_included = _MetricCard("INCLUDED", "0", "In INCLUDED/", "#10b981")
        self.card_excluded = _MetricCard("EXCLUDED", "0", "In EXCLUDED/", "#ef4444")
        self.card_needs_review = _MetricCard("NEEDS REVIEW", "0", "In NEEDS_REVIEW/", "#f59e0b")
        self.card_cleaned = _MetricCard("CLEANED PAGES", "0", "Subset w/ deletions", "#06b6d4")
        self.card_sticky = _MetricCard("STICKY NOTES", "0", "On INCLUDED p.1", "#a855f7")

        for card in (
            self.card_total,
            self.card_included,
            self.card_excluded,
            self.card_needs_review,
            self.card_cleaned,
            self.card_sticky,
        ):
            cards_row.addWidget(card, 1)
        layout.addLayout(cards_row)

        # 3. Clean two-row toolbar: (a) Filter + Search, (b) Row Actions
        toolbar_frame = QFrame()
        toolbar_frame.setStyleSheet(
            "QFrame {"
            "  background-color: #0b1220;"
            "  border: 1px solid #1e293b;"
            "  border-radius: 8px;"
            "}"
        )
        tb = QVBoxLayout(toolbar_frame)
        tb.setContentsMargins(10, 8, 10, 8)
        tb.setSpacing(8)

        # Row A: Filter + Search
        filter_row = QHBoxLayout()
        filter_row.setSpacing(8)

        filter_lbl = QLabel("Filter:")
        filter_lbl.setStyleSheet(
            "color: #94a3b8; font-size: 11px; font-weight: 600; background: transparent; border: none;"
        )
        filter_row.addWidget(filter_lbl)

        self.filter_combo = QComboBox()
        self.filter_combo.addItems(
            ["ALL", "INCLUDED", "EXCLUDED", "NEEDS_REVIEW", "CLEANED", "STICKY_NOTES"]
        )
        self.filter_combo.setMinimumWidth(140)
        self.filter_combo.setFixedHeight(30)
        filter_row.addWidget(self.filter_combo)

        search_lbl = QLabel("Search:")
        search_lbl.setStyleSheet(
            "color: #94a3b8; font-size: 11px; font-weight: 600; background: transparent; border: none;"
        )
        filter_row.addWidget(search_lbl)

        self.search_edit = QLineEdit()
        self.search_edit.setPlaceholderText("Filter filename or reason...")
        self.search_edit.setFixedHeight(30)
        self.search_edit.setClearButtonEnabled(True)
        filter_row.addWidget(self.search_edit, 1)

        tb.addLayout(filter_row)

        # Row B: Selected row actions
        action_row = QHBoxLayout()
        action_row.setSpacing(8)

        self.open_pdf_btn = QPushButton("Open PDF")
        self.open_pdf_btn.setFixedHeight(30)
        self.open_pdf_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.open_pdf_btn.setStyleSheet(util_btn_style)
        action_row.addWidget(self.open_pdf_btn)

        self.open_output_btn = QPushButton("Open Output")
        self.open_output_btn.setFixedHeight(30)
        self.open_output_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.open_output_btn.setStyleSheet(util_btn_style)
        action_row.addWidget(self.open_output_btn)

        action_row.addStretch(1)

        self.exclude_btn = QPushButton("✕  Exclude...")
        self.exclude_btn.setObjectName("DangerButton")
        self.exclude_btn.setFixedHeight(30)
        self.exclude_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.exclude_btn.setStyleSheet(
            "QPushButton#DangerButton {"
            "  background-color: rgba(239, 68, 68, 0.16);"
            "  border: 1px solid rgba(239, 68, 68, 0.55);"
            "  border-radius: 6px;"
            "  color: #fca5a5;"
            "  font-size: 11px;"
            "  font-weight: 600;"
            "  padding: 0px 12px;"
            "}"
            "QPushButton#DangerButton:hover {"
            "  background-color: rgba(239, 68, 68, 0.24);"
            "  border-color: rgba(239, 68, 68, 0.75);"
            "  color: #fecaca;"
            "}"
        )
        action_row.addWidget(self.exclude_btn)

        self.approve_btn = QPushButton("✓  Approve -> INCLUDED")
        self.approve_btn.setObjectName("OutlineGreenButton")
        self.approve_btn.setFixedHeight(30)
        self.approve_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.approve_btn.setStyleSheet(green_outline_style)
        action_row.addWidget(self.approve_btn)
        tb.addLayout(action_row)

        layout.addWidget(toolbar_frame)

        # 4. Results table (5 clean columns + styled '#' numbering column)
        self.results_table = QTableWidget(0, 5)
        self.results_table.setHorizontalHeaderLabels(
            [
                "Status",
                "Filename",
                "Lexis (DupLA)",
                "Deleted Pages",
                "Reason",
            ]
        )
        self.results_table.setSelectionBehavior(QTableWidget.SelectionBehavior.SelectRows)
        self.results_table.setSelectionMode(QTableWidget.SelectionMode.SingleSelection)
        self.results_table.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        self.results_table.setAlternatingRowColors(True)
        self.results_table.setShowGrid(False)
        self.results_table.setWordWrap(True)
        self.results_table.verticalHeader().setVisible(True)
        self.results_table.setCornerButtonEnabled(False)

        v_header = self.results_table.verticalHeader()
        v_header.setDefaultAlignment(Qt.AlignmentFlag.AlignCenter)
        v_header.setFixedWidth(40)
        v_header.setSectionResizeMode(QHeaderView.ResizeMode.ResizeToContents)
        v_header.setMinimumSectionSize(44)

        self.results_table.setStyleSheet(
            "QTableWidget {"
            "  background-color: #0b1220;"
            "  alternate-background-color: #0f172a;"
            "  border: 1px solid #1e293b;"
            "  border-radius: 8px;"
            "  color: #e2e8f0;"
            "  font-size: 12px;"
            "  outline: none;"
            "}"
            "QTableWidget::item {"
            "  padding: 6px 10px;"
            "  border-bottom: 1px solid #1e293b;"
            "  border-right: 1px solid #172033;"
            "}"
            "QTableWidget::item:selected {"
            "  background-color: rgba(16, 185, 129, 0.20);"
            "  color: #ecfdf5;"
            "}"
            "QTableWidget::item:hover {"
            "  background-color: #172033;"
            "}"
            "QHeaderView::section:horizontal {"
            "  background-color: #172033;"
            "  color: #cbd5e1;"
            "  font-size: 11px;"
            "  font-weight: 700;"
            "  padding: 9px 10px;"
            "  border: none;"
            "  border-bottom: 1px solid #334155;"
            "  border-right: 1px solid #1e293b;"
            "}"
            "QHeaderView::section:horizontal:last {"
            "  border-right: none;"
            "}"
            "QHeaderView::section:vertical {"
            "  background-color: #0f172a;"
            "  color: #94a3b8;"
            "  font-size: 11px;"
            "  font-weight: 600;"
            "  padding: 0px 4px;"
            "  border: none;"
            "  border-bottom: 1px solid #1e293b;"
            "  border-right: 1px solid #1e293b;"
            "}"
            "QTableCornerButton::section {"
            "  background-color: #172033;"
            "  border: none;"
            "  border-bottom: 1px solid #334155;"
            "  border-right: 1px solid #1e293b;"
            "  border-top-left-radius: 7px;"
            "}"
        )

        # Overlay a crisp centered '#' label in the top-left corner cell
        corner_lbl = QLabel("#", self.results_table)
        corner_lbl.setAlignment(Qt.AlignmentFlag.AlignCenter)
        corner_lbl.setGeometry(1, 1, 39, 32)
        corner_lbl.setStyleSheet(
            "QLabel {"
            "  color: #cbd5e1;"
            "  font-size: 11px;"
            "  font-weight: 700;"
            "  background: transparent;"
            "  border: none;"
            "}"
        )
        corner_lbl.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        self._table_corner_lbl = corner_lbl

        hdr_view = self.results_table.horizontalHeader()
        hdr_view.setStretchLastSection(True)
        hdr_view.setMinimumHeight(33)
        hdr_view.setSectionResizeMode(0, QHeaderView.ResizeMode.Fixed)
        hdr_view.setSectionResizeMode(1, QHeaderView.ResizeMode.Interactive)
        hdr_view.setSectionResizeMode(2, QHeaderView.ResizeMode.Interactive)
        hdr_view.setSectionResizeMode(3, QHeaderView.ResizeMode.Interactive)
        hdr_view.setSectionResizeMode(4, QHeaderView.ResizeMode.Stretch)
        self.results_table.setColumnWidth(0, 118)
        self.results_table.setColumnWidth(1, 225)
        self.results_table.setColumnWidth(2, 175)
        self.results_table.setColumnWidth(3, 145)
        self.results_table.itemSelectionChanged.connect(self._update_detail_box)
        layout.addWidget(self.results_table, 1)

        # 5. Selected PDF decision breakdown bar (styled after Ohio HintBanner)
        detail_frame = QFrame()
        detail_frame.setObjectName("HintBanner")
        detail_frame.setStyleSheet(
            "QFrame#HintBanner {"
            "  background-color: #0b1220;"
            "  border: 1px solid #1e293b;"
            "  border-left: 3px solid #10b981;"
            "  border-radius: 6px;"
            "}"
        )
        dl = QHBoxLayout(detail_frame)
        dl.setContentsMargins(12, 8, 12, 8)
        dl.setSpacing(10)

        info_icon = QLabel("ⓘ")
        info_icon.setStyleSheet(
            "color: #34d399; font-size: 14px; background: transparent; border: none;"
        )
        info_icon.setAlignment(Qt.AlignmentFlag.AlignCenter)
        dl.addWidget(info_icon)

        self.detail_body = QLabel(
            "Click any row above to view its full BPM decision breakdown, renamed filename, and deleted pages"
        )
        self.detail_body.setWordWrap(True)
        self.detail_body.setStyleSheet(
            "color: #cbd5e1; font-size: 11px; background: transparent; border: none;"
        )
        dl.addWidget(self.detail_body, 1)
        layout.addWidget(detail_frame)

        return panel

    # --- Handlers -----------------------------------------------------------

    # ------------------------------------------------------------------ Lexis

    def _on_connect_btn_clicked(self) -> None:
        if self._lexis_worker is not None and self._lexis_worker.isRunning():
            return
        self.set_lexis_state("connecting", f"Connecting to {self.lexis_site_short_name()}...")
        self.append_log(f"Connecting to Lexis ({self.lexis_site_key()}) on port {self.cdp_port_edit.text().strip() or '9222'}", "PROCESSING")
        port = int(self.cdp_port_edit.text().strip() or "9222")
        profile = lexis_profile_dir()
        self._lexis_worker = LexisConnectWorker(
            port=port,
            profile_dir=profile,
            site_url=self.lexis_site_url(),
            parent=self,
        )
        self._lexis_worker.log_message.connect(self.append_log)
        self._lexis_worker.finished.connect(self._on_lexis_connect_finished)
        self._lexis_worker.failed.connect(self._on_lexis_connect_failed)
        self._lexis_worker.start()

    def _on_check_status_clicked(self) -> None:
        if self._lexis_worker is not None and self._lexis_worker.isRunning():
            return
        self.set_lexis_state("connecting", f"Checking {self.lexis_site_short_name()} status...")
        self.append_log(f"Checking Lexis status on port {self.cdp_port_edit.text().strip() or '9222'}", "PROCESSING")
        port = int(self.cdp_port_edit.text().strip() or "9222")
        profile = lexis_profile_dir()
        self._lexis_worker = LexisStatusWorker(port=port, profile_dir=profile, parent=self)
        self._lexis_worker.log_message.connect(self.append_log)
        self._lexis_worker.finished.connect(self._on_lexis_status_finished)
        self._lexis_worker.failed.connect(self._on_lexis_check_failed)
        self._lexis_worker.start()

    def _on_lexis_connect_finished(self, state: Any) -> None:
        from bpm_court_autoscan.include_exclude_process.lexis_status import (
            LexisState,
            state_to_message,
        )
        st = str(state.value) if hasattr(state, "value") else str(state)
        connected = st == LexisState.READY.value
        self.set_lexis_state(
            "connected" if connected else "error",
            state_to_message(state) if hasattr(state, "value") else str(state),
        )
        self.append_log(f"Lexis connect finished: {st}", "INFO" if connected else "ERROR")

    def _on_lexis_connect_failed(self, error: str) -> None:
        self.set_lexis_state("error", error)
        self.append_log(f"Lexis connect failed: {error}", "ERROR")

    def _on_lexis_status_finished(self, state: Any) -> None:
        from bpm_court_autoscan.include_exclude_process.lexis_status import (
            LexisState,
            state_to_message,
        )
        st = str(state.value) if hasattr(state, "value") else str(state)
        self.set_lexis_state(
            "connected" if st == LexisState.READY.value else "disconnected",
            state_to_message(state) if hasattr(state, "value") else str(state),
        )
        self.append_log(f"Lexis status: {st}", "INFO")

    def _on_lexis_check_failed(self, error: str) -> None:
        self.set_lexis_state("error", error)
        self.append_log(f"Lexis status check failed: {error}", "ERROR")

    # ------------------------------------------------------------------ Run / Stop

    def _set_step_pill(self, label: QLabel, text: str, state: str) -> None:
        """Style a compact process-step pill: 'disabled' | 'idle' | 'active' | 'done'."""
        styles = {
            "disabled": ("#64748b", "#0f172a", "#1e293b"),
            "idle":     ("#94a3b8", "#0b1220", "#1e293b"),
            "active":   ("#38bdf8", "rgba(56, 189, 248, 0.14)", "#0284c7"),
            "done":     ("#34d399", "rgba(16, 185, 129, 0.12)", "rgba(16, 185, 129, 0.35)"),
        }
        fg, bg, border = styles.get(state, styles["idle"])
        label.setText(text)
        label.setStyleSheet(
            f"QLabel {{"
            f"  color: {fg};"
            f"  background-color: {bg};"
            f"  border: 1px solid {border};"
            f"  border-radius: 5px;"
            f"  font-size: 10px;"
            f"  font-weight: 600;"
            f"  padding: 3px 6px;"
            f"}}"
        )

    def _recompute_process_counters(self) -> None:
        dupla_checked = 0
        dupla_matches = 0
        attach_pages = 0
        attach_pdfs = 0
        body_violations = 0

        for r in self._records:
            cite = str(r.get("lexis_cite") or r.get("cite") or "").strip()
            reason = str(r.get("reason") or "").lower()
            cat = str(r.get("category") or "").upper()
            pages = r.get("deleted_pages")
            deleted_range = str(r.get("deleted_range") or "").strip()

            if self.chk_lexis_dupla.isChecked():
                dupla_checked += 1
                if cite or "lexis duplicate" in reason or "dupla" in reason:
                    dupla_matches += 1

            page_cnt = len(pages) if isinstance(pages, (list, tuple)) else (1 if deleted_range else 0)
            if page_cnt > 0:
                attach_pdfs += 1
                attach_pages += page_cnt

            if cat == "EXCLUDED" and not (cite or "lexis duplicate" in reason):
                if any(k in reason for k in ("address", "pii", "illegible", "body", "violation", "victim", "graphic")):
                    body_violations += 1
                elif reason and reason != "n/a":
                    body_violations += 1

        self._dupla_checked_count = dupla_checked
        self._dupla_match_count = dupla_matches
        self._attach_deleted_pages = attach_pages
        self._attach_cleaned_pdfs = attach_pdfs
        self._body_violation_count = body_violations

    def _refresh_process_telemetry(
        self,
        current_status: str = "",
        *,
        running: bool = False,
        finished: bool = False,
        stopped: bool = False,
    ) -> None:
        """Synchronize the 3 step pills and detail line with the 3 BPM checkboxes & counts."""
        self._recompute_process_counters()
        s = (current_status or self._current_status_text or "").lower()

        dupla_on = self.chk_lexis_dupla.isChecked()
        attach_on = self.chk_delete_appendix.isChecked()
        body_on = self.chk_exclude_body.isChecked()

        dupla_active = running and any(k in s for k in ("dupla", "lexis", "cdp", "match"))
        attach_active = running and any(k in s for k in ("attach", "appendix", "delet", "clean", "page"))
        body_active = running and any(k in s for k in ("body", "pii", "address", "illegible", "rule", "scan"))

        if not dupla_on:
            self._set_step_pill(self._step_pill_dupla, "— 1. DupLA (Off)", "disabled")
            dupla_summary = "DupLA: off"
        elif finished:
            self._set_step_pill(
                self._step_pill_dupla, f"✓ 1. DupLA ({self._dupla_match_count} dup)", "done"
            )
            dupla_summary = f"DupLA: {self._dupla_match_count}/{self._dupla_checked_count} matched"
        elif dupla_active:
            self._set_step_pill(self._step_pill_dupla, "● 1. DupLA Check", "active")
            dupla_summary = f"DupLA: checking ({self._dupla_match_count} dup)"
        else:
            self._set_step_pill(self._step_pill_dupla, "○ 1. DupLA Check", "idle")
            dupla_summary = "DupLA: ready"

        if not attach_on:
            self._set_step_pill(self._step_pill_attach, "— 2. Attachments (Off)", "disabled")
            attach_summary = "Attachments: off"
        elif finished:
            self._set_step_pill(
                self._step_pill_attach,
                f"✓ 2. Attachments (-{self._attach_deleted_pages}p)",
                "done",
            )
            attach_summary = (
                f"Attachments: {self._attach_deleted_pages} page(s) removed in {self._attach_cleaned_pdfs} PDF(s)"
            )
        elif attach_active:
            self._set_step_pill(self._step_pill_attach, "● 2. Attachments", "active")
            attach_summary = f"Attachments: cleaning (-{self._attach_deleted_pages}p)"
        else:
            self._set_step_pill(self._step_pill_attach, "○ 2. Attachments", "idle")
            attach_summary = "Attachments: ready"

        if not body_on:
            self._set_step_pill(self._step_pill_body, "— 3. Body Rules (Off)", "disabled")
            body_summary = "Body Rules: off"
        elif finished:
            self._set_step_pill(
                self._step_pill_body,
                f"✓ 3. Body Rules ({self._body_violation_count} excl)",
                "done",
            )
            body_summary = f"Body Rules: {self._body_violation_count} violation(s)"
        elif body_active:
            self._set_step_pill(self._step_pill_body, "● 3. Body Rules", "active")
            body_summary = f"Body Rules: scanning ({self._body_violation_count} excl)"
        else:
            self._set_step_pill(self._step_pill_body, "○ 3. Body Rules", "idle")
            body_summary = "Body Rules: ready"

        if stopped:
            self.progress_detail_lbl.setText(
                f"Stopped early  •  {dupla_summary}  •  {attach_summary}  •  {body_summary}"
            )
        else:
            self.progress_detail_lbl.setText(
                f"{dupla_summary}  •  {attach_summary}  •  {body_summary}"
            )

    def _tick_elapsed(self) -> None:
        self._elapsed_seconds += 1
        mm, ss = divmod(self._elapsed_seconds, 60)
        self.progress_meta.setText(f"{mm:02d}:{ss:02d}  •  {int(self.progress_bar.value())}%")

    def _resolve_output_root(self) -> tuple[str, str | None]:
        """Resolve the processed output root and a possible error message."""
        collected = self.collected_dir()
        if not collected or not Path(collected).is_dir():
            return "", "Collected Documents folder is not set or does not exist."
        mode_text = self.processed_dir()
        if mode_text == "Safe Copy -> Auto-create <collected>_PROCESSED" or mode_text.startswith("Safe Copy"):
            root = Path(collected).parent / f"{Path(collected).name}_PROCESSED"
            return str(root), None
        if mode_text.startswith("Sort In-Place"):
            return collected, None
        custom = Path(mode_text)
        if custom.is_dir():
            return str(custom), None
        return str(custom), f"Output folder does not exist: {custom}"

    def _on_run_requested(self) -> None:
        if self._processor_worker is not None and self._processor_worker.isRunning():
            return
        collected = self.collected_dir()
        if not collected or not Path(collected).is_dir():
            QMessageBox.warning(
                self,
                "Run Auto-Process",
                "Please select a valid Collected Documents folder first.",
            )
            return
        pdfs = list(Path(collected).rglob("*.pdf"))
        if not pdfs:
            QMessageBox.warning(
                self,
                "Run Auto-Process",
                "No PDFs found in the selected Collected Documents folder.",
            )
            return

        root, err = self._resolve_output_root()
        if err:
            QMessageBox.warning(self, "Run Auto-Process", err)
            return

        self._records.clear()
        self._dupla_checked_count = 0
        self._dupla_match_count = 0
        self._attach_deleted_pages = 0
        self._attach_cleaned_pdfs = 0
        self._body_violation_count = 0
        self._current_total_pdfs = len(pdfs)
        self._current_index = 0
        self._current_status_text = ""

        self.results_table.setRowCount(0)
        self._update_kpi_cards()
        self._apply_filters()

        self.run_btn.setEnabled(False)
        self.stop_btn.setEnabled(True)
        self.progress_bar.setValue(0)
        self.progress_label.setText(f"Starting 0/{len(pdfs)} PDF(s)...")
        self._elapsed_seconds = 0
        self.progress_meta.setText("00:00  •  0%")
        self._elapsed_timer.start()
        self._refresh_process_telemetry(running=True)

        mode_text = self.processed_dir()
        if mode_text.startswith("Sort In-Place"):
            mode = "sort_in_place"
        elif mode_text.startswith("Safe Copy"):
            mode = "safe_copy"
        else:
            mode = "safe_copy"
        self._processor_worker = ProcessorWorker(
            collected_dir=collected,
            mode=mode,
            court_mode=self.court_mode_combo.currentText(),
            delete_appendix=self.chk_delete_appendix.isChecked(),
            clean_mode=self.chk_clean_mode.isChecked(),
            enable_lexis_dupla=self.chk_lexis_dupla.isChecked(),
            exclude_body_violations=self.chk_exclude_body.isChecked(),
            lexis_port=int(self.cdp_port_edit.text().strip() or "9222"),
            parent=self,
        )
        self._processor_worker.progress.connect(self._on_processor_progress)
        self._processor_worker.log.connect(self.append_log)
        self._processor_worker.item_processed.connect(self._on_processor_item)
        self._processor_worker.finished.connect(self._on_processor_finished)
        self._processor_worker.failed.connect(self._on_processor_failed)
        self._processor_worker.start()
        self.append_log(f"Auto-Process started: {len(pdfs)} PDF(s), mode={mode}, court={self.court_mode_combo.currentText()}, exclude_body={self.chk_exclude_body.isChecked()}", "PROCESSING")

    def _on_stop_requested(self) -> None:
        if self._processor_worker is not None and self._processor_worker.isRunning():
            self._processor_worker.request_stop()
            self.append_log("Stop requested — finishing current PDF, then halting.", "WARNING")
        if self._lexis_worker is not None and self._lexis_worker.isRunning():
            self._lexis_worker.request_stop()

    def _normalize_record(self, record: dict[str, Any]) -> dict[str, Any]:
        """Normalize incoming pipeline record keys so KPI cards and table always populate."""
        r = dict(record)

        # Category / status
        raw_cat = (
            r.get("category")
            or r.get("status")
            or r.get("action")
            or r.get("folder")
            or "UNKNOWN"
        )
        cat = str(raw_cat).strip().upper().replace(" ", "_")
        if cat in ("INCLUDE", "APPROVED"):
            cat = "INCLUDED"
        elif cat in ("EXCLUDE", "DUPLA", "DUPLICATE"):
            cat = "EXCLUDED"
        elif cat in ("REVIEW", "MANUAL_REVIEW"):
            cat = "NEEDS_REVIEW"
        r["category"] = cat

        # Final filename
        if not r.get("final_name"):
            dst = r.get("dst") or r.get("output_path") or r.get("src") or ""
            r["final_name"] = Path(str(dst)).name if dst else ""

        # Lexis (DupLA) cite
        if not r.get("lexis_cite"):
            r["lexis_cite"] = (
                r.get("cite")
                or r.get("dupla_cite")
                or r.get("lexis_match")
                or ""
            )

        # Deleted pages
        if not r.get("deleted_pages"):
            r["deleted_pages"] = r.get("deleted_page_numbers") or r.get("removed_pages") or []
        if not r.get("deleted_range"):
            r["deleted_range"] = r.get("deleted_summary") or ""

        # Sticky notes flag
        if "sticky_notes" not in r:
            r["sticky_notes"] = bool(r.get("has_sticky_note") or r.get("sticky_note_added"))

        return r

    def _on_processor_progress(self, current: int, total: int, status: str) -> None:
        pct = int(current / total * 100) if total else 0
        self._current_index = current
        self._current_total_pdfs = total
        self._current_status_text = status or ""
        self.progress_bar.setValue(pct)
        detail = f" — {status}" if status else ""
        self.progress_label.setText(f"Processing {current}/{total}{detail}")
        self.progress_meta.setText(
            f"{self._elapsed_seconds // 60:02d}:{self._elapsed_seconds % 60:02d}  •  {pct}%"
        )
        self._refresh_process_telemetry(current_status=status, running=True)

    def _on_processor_log(self, message: str, level: str) -> None:
        self.append_log(message, level)

    def _on_processor_item(self, record: dict[str, Any]) -> None:
        normalized = self._normalize_record(record)
        self._records.append(normalized)
        self._add_result_row(normalized)
        self._update_kpi_cards()
        self._apply_filters()
        self._refresh_process_telemetry(running=True)
        # Scroll to the newly added row when it is visible under the active filter.
        last_row = self.results_table.rowCount() - 1
        if last_row >= 0 and not self.results_table.isRowHidden(last_row):
            self.results_table.scrollToBottom()
        self.results_table.viewport().update()

    def _on_processor_finished(self, report: dict[str, Any]) -> None:
        self._elapsed_timer.stop()
        self.run_btn.setEnabled(True)
        self.stop_btn.setEnabled(False)
        stopped = bool(report.get("stopped_early"))
        if stopped:
            self.progress_label.setText("Stopped early — partial results shown.")
            self.append_log("Auto-Process stopped early (user requested stop).", "WARNING")
        else:
            self.progress_bar.setValue(100)
            self.progress_label.setText("Auto-Process complete.")
            self.append_log("Auto-Process complete.", "SUCCESS")

        # Sync final records from report if present and non-empty
        report_records = report.get("records") or report.get("results") or []
        if report_records and not self._records:
            self._records = [self._normalize_record(r) for r in report_records]

        self._refresh_results_table()
        self._update_kpi_cards()
        self._apply_filters()
        self._refresh_process_telemetry(finished=not stopped, stopped=stopped)

        # Fallback: if report has authoritative metrics and table is empty
        metrics = report.get("metrics", {})
        if not self._records and metrics:
            self.card_total.set_value(str(metrics.get("total", 0)))
            self.card_included.set_value(str(metrics.get("included", 0)))
            self.card_excluded.set_value(str(metrics.get("excluded", 0)))
            self.card_needs_review.set_value(str(metrics.get("needs_review", 0)))
            self.card_cleaned.set_value(str(metrics.get("cleaned", 0)))
            self.card_sticky.set_value(str(metrics.get("sticky", 0)))

        self._processor_worker = None

    def _on_processor_failed(self, error: str) -> None:
        self._elapsed_timer.stop()
        self.run_btn.setEnabled(True)
        self.stop_btn.setEnabled(False)
        self.progress_label.setText("Auto-Process failed.")
        self._refresh_process_telemetry()
        self.append_log(f"Auto-Process failed: {error}", "ERROR")
        self._processor_worker = None

    # ------------------------------------------------------------------ KPI cards, filter, search, table

    def _connect_kpi_card(self, card: _MetricCard, category: str) -> None:
        def _handler(_event: Any) -> None:
            self._set_active_kpi(category)
            self.filter_combo.setCurrentText(category.upper())
            self._apply_filters()
        card.mousePressEvent = _handler  # type: ignore[method-assign]

    def _set_active_kpi(self, category: str) -> None:
        for card, cat in (
            (self.card_total, "ALL"),
            (self.card_included, "INCLUDED"),
            (self.card_excluded, "EXCLUDED"),
            (self.card_needs_review, "NEEDS_REVIEW"),
            (self.card_cleaned, "CLEANED"),
            (self.card_sticky, "STICKY_NOTES"),
        ):
            card.set_active(cat == category)

    def _update_kpi_cards(self) -> None:
        metrics = {
            "total": len(self._records),
            "included": 0,
            "excluded": 0,
            "needs_review": 0,
            "cleaned": 0,
            "sticky": 0,
        }
        for r in self._records:
            cat = (r.get("category") or "").upper()
            if cat == "INCLUDED":
                metrics["included"] += 1
            elif cat == "EXCLUDED":
                metrics["excluded"] += 1
            elif cat == "NEEDS_REVIEW":
                metrics["needs_review"] += 1
            if r.get("deleted_pages") or r.get("deleted_range"):
                metrics["cleaned"] += 1
            if r.get("sticky_notes"):
                metrics["sticky"] += 1

        self.card_total.set_value(str(metrics["total"]))
        self.card_included.set_value(str(metrics["included"]))
        self.card_excluded.set_value(str(metrics["excluded"]))
        self.card_needs_review.set_value(str(metrics["needs_review"]))
        self.card_cleaned.set_value(str(metrics["cleaned"]))
        self.card_sticky.set_value(str(metrics["sticky"]))

    def _format_filename_cell(self, record: dict[str, Any]) -> str:
        """Return original filename stem before renaming (no .pdf extension)."""
        src = str(record.get("src") or "").strip()
        if src:
            return Path(src).stem
        final_name = str(record.get("final_name") or "").strip()
        stem = Path(final_name).stem if final_name else ""
        stem = re.split(
            r"(?:[-_]DupLA[-_\s]+|\s+-\s+)", stem, maxsplit=1, flags=re.IGNORECASE
        )[0]
        return stem.strip()

    def _format_lexis_cell(self, record: dict[str, Any]) -> str:
        """Build clean text for the Lexis (DupLA) column without 'DupLA:' prefix."""
        if not self.chk_lexis_dupla.isChecked():
            return "Skipped"
        cite = str(record.get("lexis_cite") or record.get("cite") or "").strip()
        if cite:
            return cite
        final_name = str(record.get("final_name") or "")
        m = re.search(r"(?:[-_]DupLA[-_\s]+)(.+?)\.pdf$", final_name, re.IGNORECASE)
        if m:
            return m.group(1).strip()
        return "No Match"

    def _format_deleted_cell(self, record: dict[str, Any]) -> str:
        """Build clean text for the Deleted Pages column."""
        pages = record.get("deleted_pages")
        deleted_range = str(record.get("deleted_range") or "").strip()
        if isinstance(pages, (list, tuple)) and pages:
            count = len(pages)
            compact = deleted_range or ", ".join(str(p) for p in pages[:4])
            compact = re.sub(r"^Deleted\s+pp?\.\s*", "", compact, flags=re.IGNORECASE)
            if len(compact) > 22:
                compact = compact[:22].rstrip(", -") + "..."
            return f"{count} pp. ({compact})" if compact else f"{count} pp."
        if deleted_range:
            return deleted_range
        return "None"

    def _format_reason_cell(self, record: dict[str, Any]) -> str:
        """Return plain-English violation reason, or 'N/A' for Lexis DupLA matches."""
        raw = str(record.get("reason") or "").strip()
        if "LEXIS_ONLY_MODE" in raw:
            raw = re.sub(
                r"LEXIS_ONLY_MODE\s*:\s*Pass 1 RuleEngine exclusions bypassed\s*\|?\s*",
                "",
                raw,
                flags=re.IGNORECASE,
            )
        # Leave Body Violation / Reason as N/A when the row is a Lexis DupLA match
        if raw.lower().startswith("lexis duplicate match"):
            return "N/A"
        cleaned = _humanize_reason(raw).strip(" |")
        # Remove leading "Body violation:" prefix for cleaner display
        cleaned = re.sub(r"^\s*body\s+violation\s*:\s*", "", cleaned, flags=re.IGNORECASE)
        if not cleaned:
            if raw:
                return re.sub(r"^\s*body\s+violation\s*:\s*", "", raw, flags=re.IGNORECASE).strip() or "N/A"
            return "N/A"
        return cleaned

    def _add_result_row(self, record: dict[str, Any]) -> None:
        row = self.results_table.rowCount()
        self.results_table.insertRow(row)

        folder = (record.get("category") or "UNKNOWN").upper()
        display_name = self._format_filename_cell(record)
        final_name = str(record.get("final_name") or display_name)
        lexis_text = self._format_lexis_cell(record)
        deleted_text = self._format_deleted_cell(record)
        reason_text = self._format_reason_cell(record)

        # Column 0: ONLY pill widget (no underlying item text -> zero overlapping text)
        empty_item = QTableWidgetItem("")
        empty_item.setData(Qt.ItemDataRole.UserRole, folder)
        self.results_table.setItem(row, 0, empty_item)
        self.results_table.setCellWidget(row, 0, _StatusBadgeCell(folder, self.results_table))

        # Columns 1–4
        name_item = QTableWidgetItem(display_name)
        name_item.setData(Qt.ItemDataRole.UserRole, record)
        name_item.setToolTip(final_name)
        self.results_table.setItem(row, 1, name_item)

        lexis_item = QTableWidgetItem(lexis_text)
        lexis_item.setToolTip(lexis_text)
        self.results_table.setItem(row, 2, lexis_item)

        deleted_item = QTableWidgetItem(deleted_text)
        deleted_item.setToolTip(str(record.get("deleted_range") or deleted_text))
        self.results_table.setItem(row, 3, deleted_item)

        reason_item = QTableWidgetItem(reason_text)
        reason_item.setToolTip(reason_text)
        self.results_table.setItem(row, 4, reason_item)

    def _refresh_results_table(self) -> None:
        self.results_table.setRowCount(0)
        for record in self._records:
            self._add_result_row(record)

    def _apply_filters(self) -> None:
        category = self.filter_combo.currentText().upper()
        query = self.search_edit.text().strip().lower()
        visible_idx = 0
        for row in range(self.results_table.rowCount()):
            name_item = self.results_table.item(row, 1)
            record = (name_item.data(Qt.ItemDataRole.UserRole) if name_item else None) or {}
            cat = (record.get("category") or "").upper()
            haystack = " ".join(
                str(record.get(k, ""))
                for k in ("final_name", "reason", "docket", "court", "date", "lexis_cite", "deleted_range")
            ).lower()
            show = True
            if category != "ALL":
                if category == "CLEANED":
                    show = bool(record.get("deleted_pages") or record.get("deleted_range"))
                elif category == "STICKY_NOTES":
                    show = bool(record.get("sticky_notes"))
                else:
                    show = cat == category
            if show and query:
                show = query in haystack
            self.results_table.setRowHidden(row, not show)
            if show:
                visible_idx += 1
                num_item = QTableWidgetItem(str(visible_idx))
                num_item.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
                self.results_table.setVerticalHeaderItem(row, num_item)
            else:
                self.results_table.setVerticalHeaderItem(row, QTableWidgetItem(""))

    def _on_row_selection_changed(self) -> None:
        has_selection = bool(self.results_table.selectionModel().selectedRows())
        self.open_pdf_btn.setEnabled(has_selection)
        self.exclude_btn.setEnabled(has_selection)
        self.approve_btn.setEnabled(has_selection)
        self._update_detail_box()

    # ------------------------------------------------------------------ Table actions

    def _selected_record(self) -> dict[str, Any] | None:
        rows = self.results_table.selectionModel().selectedRows()
        if not rows:
            return None
        row = rows[0].row()
        name_item = self.results_table.item(row, 1)
        return (name_item.data(Qt.ItemDataRole.UserRole) if name_item else None) or {}

    def _open_selected_pdf(self) -> None:
        record = self._selected_record()
        if not record:
            return
        path = Path(record.get("dst", "") or record.get("src", ""))
        if not path.is_file():
            QMessageBox.warning(self, "Open PDF", "The PDF file could not be found on disk.")
            return
        QDesktopServices.openUrl(QUrl.fromLocalFile(str(path)))

    def _open_output_folder(self) -> None:
        root, err = self._resolve_output_root()
        if err or not Path(root).is_dir():
            if not err:
                Path(root).mkdir(parents=True, exist_ok=True)
            QDesktopServices.openUrl(QUrl.fromLocalFile(root))
            return
        QDesktopServices.openUrl(QUrl.fromLocalFile(root))

    def _prompt_exclusion_reason(self) -> str | None:
        dlg = QDialog(self)
        dlg.setWindowTitle("Exclude PDF")
        dlg.setMinimumWidth(420)
        layout = QVBoxLayout(dlg)
        lbl = QLabel("Enter a reason for excluding this PDF:")
        lbl.setStyleSheet("color: #cbd5e1; font-size: 11px;")
        layout.addWidget(lbl)
        edit = QLineEdit()
        edit.setPlaceholderText("e.g. Not a brief, duplicate, etc.")
        edit.setStyleSheet(
            "QLineEdit {"
            "  background-color: #111827;"
            "  border: 1px solid #334155;"
            "  border-radius: 6px;"
            "  color: #f1f5f9;"
            "  padding: 6px 10px;"
            "}"
        )
        layout.addWidget(edit)
        btn_row = QHBoxLayout()
        btn_row.setSpacing(8)
        cancel_btn = QPushButton("Cancel")
        cancel_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        cancel_btn.clicked.connect(dlg.reject)
        ok_btn = QPushButton("Exclude")
        ok_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        ok_btn.setDefault(True)
        ok_btn.clicked.connect(dlg.accept)
        btn_row.addStretch(1)
        btn_row.addWidget(cancel_btn)
        btn_row.addWidget(ok_btn)
        layout.addLayout(btn_row)
        if dlg.exec() != QDialog.DialogCode.Accepted:
            return None
        return edit.text().strip() or "excluded"

    def _move_selected_to_category(self, target_category: str) -> None:
        record = self._selected_record()
        if not record:
            return
        root, err = self._resolve_output_root()
        if err or not Path(root).is_dir():
            QMessageBox.warning(self, "Move PDF", err or f"Output folder does not exist: {root}")
            return
        src = Path(record.get("dst", "") or record.get("src", ""))
        if not src.is_file():
            QMessageBox.warning(self, "Move PDF", "The source PDF could not be found on disk.")
            return
        reason = record.get("reason", "")
        if target_category == "EXCLUDED":
            reason = self._prompt_exclusion_reason() or reason
        new_dst = move_between_categories(src, target_category, Path(root))
        if new_dst is None:
            QMessageBox.warning(self, "Move PDF", f"Failed to move the PDF to {target_category}.")
            return
        record["dst"] = str(new_dst)
        record["category"] = target_category
        record["final_name"] = new_dst.name
        if target_category == "EXCLUDED":
            record["reason"] = reason
        self._refresh_results_table()
        self._apply_filters()
        self._update_kpi_cards()
        self._refresh_process_telemetry()
        self.append_log(f"Moved {src.name} → {target_category}/", "INFO")

    def _exclude_selected(self) -> None:
        self._move_selected_to_category("EXCLUDED")

    def _approve_selected(self) -> None:
        self._move_selected_to_category("INCLUDED")

    # ------------------------------------------------------------------ Lexis helpers (restored from original UI)

    def _tick_lexis_spinner(self) -> None:
        self._spinner_idx = (self._spinner_idx + 1) % len(_SPINNER_FRAMES)
        frame = _SPINNER_FRAMES[self._spinner_idx]
        self.lexis_status_lbl.setText(f"{frame}  {self._connecting_message}")

    def lexis_state(self) -> str:
        return self._lexis_state

    def set_lexis_state(self, state: str, message: str | None = None) -> None:
        """Update the Lexis CDP connection status color, text, button, and spinner.

        state: 'disconnected' | 'connecting' | 'connected' | 'error'
        """
        st = state.lower()
        self._lexis_state = st
        if st == "connecting":
            self._connecting_message = message or "Connecting to Lexis via Chrome CDP..."
            self.lexis_status_lbl.setStyleSheet(
                "color: #38bdf8; font-weight: 600; font-size: 11px; background: transparent;"
            )
            self._tick_lexis_spinner()
            if not self._lexis_spinner_timer.isActive():
                self._lexis_spinner_timer.start()
            self.open_lexis_btn.setEnabled(False)
            self.open_lexis_btn.setText("Connecting...")
            self.check_lexis_btn.setEnabled(False)
            return

        self._lexis_spinner_timer.stop()
        self.open_lexis_btn.setEnabled(True)
        self.check_lexis_btn.setEnabled(True)

        if st == "connected":
            msg = message or f"Connected to {self.lexis_site_short_name()} via Chrome CDP"
            self.lexis_status_lbl.setStyleSheet(
                "color: #34d399; font-weight: 600; font-size: 11px; background: transparent;"
            )
            self.lexis_status_lbl.setText(f"●  {msg}")
            self.open_lexis_btn.setText("↻  Reconnect")
        elif st == "error":
            msg = message or "Connection failed — check port and try again"
            self.lexis_status_lbl.setStyleSheet(
                "color: #fca5a5; font-weight: 600; font-size: 11px; background: transparent;"
            )
            self.lexis_status_lbl.setText(f"●  {msg}")
            self.open_lexis_btn.setText("1. Connect to Lexis")
        else:
            msg = message or "Not connected — click '1. Connect to Lexis' below"
            self.lexis_status_lbl.setStyleSheet(
                "color: #fbbf24; font-weight: 600; font-size: 11px; background: transparent;"
            )
            self.lexis_status_lbl.setText(f"○  {msg}")
            self.open_lexis_btn.setText("1. Connect to Lexis")

    def _apply_lexis_site_hint(self, label: str) -> None:
        entry = LEXIS_SITES.get(label)
        if not entry:
            self.lexis_site_hint_lbl.clear()
            self.lexis_site_combo.setToolTip("")
            return
        self.lexis_site_hint_lbl.setText(entry["hint"])
        self.lexis_site_combo.setToolTip(f"{entry['url']}\n{entry['hint']}")

    def _on_lexis_site_changed(self, label: str) -> None:
        self._apply_lexis_site_hint(label)
        url = self.lexis_site_url()
        self.lexis_site_changed.emit(label, url)
        self.append_log(f"Lexis site switched to: {label} ({url})", "INFO")
        if self._on_status:
            self._on_status(f"Lexis site set to: {label}")

    def _open_log_dialog(self) -> None:
        if self._log_dialog is None:
            self._log_dialog = _DeveloperProcessorLogDialog(self.processor_log, parent=self)
        self.processor_log.moveCursor(QTextCursor.MoveOperation.End)
        self.processor_log.ensureCursorVisible()
        self._log_dialog.exec()

    def _add_and_select_folder(self, combo: QComboBox, folder: str) -> None:
        idx = combo.findText(folder)
        if idx < 0:
            combo.insertItem(0, folder)
            idx = 0
        combo.setCurrentIndex(idx)

    def _on_folder_selection_changed(self, _text: str) -> None:
        self.folders_changed.emit(self.collected_dir(), self.processed_dir())

    def _browse_collected_dir(self) -> None:
        start_dir = self.collected_dir() or str(Path.home())
        folder = QFileDialog.getExistingDirectory(
            self, "Select Collected Documents Folder", start_dir
        )
        if not folder:
            return
        self._add_and_select_folder(self.collected_dir_combo, folder)
        if self._on_status:
            self._on_status(f"Collected Documents folder set to: {folder}")
        self.append_log(f"Collected Documents folder set: {folder}", "INFO")

    def _browse_processed_dir(self) -> None:
        current = self.processed_dir()
        start_dir = current if Path(current).is_dir() else (self.collected_dir() or str(Path.home()))
        folder = QFileDialog.getExistingDirectory(
            self, "Select Processed Documents Destination Folder", start_dir
        )
        if not folder:
            return
        self._add_and_select_folder(self.processed_dir_combo, folder)
        if self._on_status:
            self._on_status(f"Processed Documents Destination folder set to: {folder}")
        self.append_log(f"Processed Documents Destination folder set: {folder}", "INFO")

    def _update_detail_box(self) -> None:
        rows = self.results_table.selectionModel().selectedRows()
        if not rows:
            self.detail_body.setText(
                "Click any row above to view its full BPM decision breakdown, "
                "renamed filename, and deleted pages"
            )
            return
        row = rows[0].row()
        status_item = self.results_table.item(row, 0)
        fname = self.results_table.item(row, 1)
        lexis_col = self.results_table.item(row, 2)
        deleted_col = self.results_table.item(row, 3)
        reason_col = self.results_table.item(row, 4)
        status_text = (status_item.data(Qt.ItemDataRole.UserRole) if status_item else "") or ""
        parts = [
            p for p in (
                str(status_text).replace("_", " "),
                fname.text() if fname else "",
                f"Lexis: {lexis_col.text()}" if lexis_col else "",
                f"Deleted: {deleted_col.text()}" if deleted_col and deleted_col.text() != "None" else "",
                reason_col.text() if reason_col and reason_col.text() not in ("—", "N/A") else "",
            )
            if p
        ]
        self.detail_body.setText(" — ".join(parts))

    def lexis_site_short_name(self) -> str:
        return "Lexis+" if self.lexis_site_key() == "lexis_plus" else "Lexis Advance"

    def lexis_site_key(self) -> str:
        entry = LEXIS_SITES.get(self.lexis_site_combo.currentText())
        return entry["key"] if entry else "lexis_plus"

    def lexis_site_url(self) -> str:
        entry = LEXIS_SITES.get(self.lexis_site_combo.currentText())
        return entry["url"] if entry else "https://plus.lexis.com/zhome/"

    def collected_dir(self) -> str:
        return self.collected_dir_combo.currentText().strip()

    def processed_dir(self) -> str:
        return self.processed_dir_combo.currentText().strip()

    def append_log(self, message: str, level: str = "INFO") -> None:
        lvl = level.upper()
        color = _LOG_LEVEL_COLORS.get(lvl, "#34d399")
        safe_msg = html.escape(message)
        sep = "-" * 48
        self.processor_log.appendHtml(
            f'<span style="color:{color};">[{lvl}]</span><br>'
            f'<span style="color:{color};">{safe_msg}</span><br>'
            f'<span style="color:#10b981;">{sep}</span>'
        )
        if self._log_dialog is not None and self._log_dialog.isVisible():
            self.processor_log.moveCursor(QTextCursor.MoveOperation.End)
            self.processor_log.ensureCursorVisible()

    def update_config(self, new_config: dict[str, Any]) -> None:
        self.config = new_config