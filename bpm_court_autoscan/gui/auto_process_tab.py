"""Auto-Process(Include/Exclude) tab: batch sorting, Lexis CDP, rules, and audit results."""

from __future__ import annotations

import html
from pathlib import Path
from typing import Any, Callable

from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QTextCursor
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QDialog,
    QFileDialog,
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QLineEdit,
    QPlainTextEdit,
    QProgressBar,
    QPushButton,
    QSizePolicy,
    QSplitter,
    QTableWidget,
    QVBoxLayout,
    QWidget,
)

from bpm_court_autoscan.gui.theme import (
    TEXT_PRIMARY,
    TEXT_SECONDARY,
    mono_font,
)

_LOG_LEVEL_COLORS = {
    "INFO": "#34d399",
    "PROCESSING": "#38bdf8",
    "OK": "#34d399",
    "SUCCESS": "#34d399",
    "WARNING": "#fbbf24",
    "ERROR": "#f87171",
}


class _MetricCard(QFrame):
    """Compact summary KPI card styled to match the CollectTab dark slate palette."""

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
        self.setMinimumHeight(54)
        self._accent = accent_color
        self._active = active
        self._apply_style()

        layout = QVBoxLayout(self)
        layout.setContentsMargins(10, 5, 10, 5)
        layout.setSpacing(1)

        top_row = QHBoxLayout()
        top_row.setSpacing(4)
        self.title_lbl = QLabel(title)
        self.title_lbl.setStyleSheet(
            f"color: {TEXT_SECONDARY}; font-size: 10px; font-weight: 600; "
            "background: transparent; border: none;"
        )
        top_row.addWidget(self.title_lbl)
        top_row.addStretch(1)

        dot = QLabel("●")
        dot.setStyleSheet(
            f"color: {accent_color}; font-size: 7px; background: transparent; border: none;"
        )
        top_row.addWidget(dot)
        layout.addLayout(top_row)

        val_row = QHBoxLayout()
        val_row.setSpacing(6)
        self.value_lbl = QLabel(value)
        self.value_lbl.setStyleSheet(
            f"color: {accent_color}; font-size: 16px; font-weight: 700; "
            "background: transparent; border: none;"
        )
        val_row.addWidget(self.value_lbl)

        self.sub_lbl = QLabel(subtitle)
        self.sub_lbl.setStyleSheet(
            "color: #64748b; font-size: 9px; background: transparent; border: none;"
        )
        self.sub_lbl.setAlignment(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter)
        val_row.addWidget(self.sub_lbl, 1)
        layout.addLayout(val_row)

    def _apply_style(self) -> None:
        border = "#10b981" if self._active else "#2e3848"
        bg = "#182230" if self._active else "#151b26"
        self.setStyleSheet(
            f"QFrame {{"
            f"  background-color: {bg};"
            f"  border: 1px solid {border};"
            "  border-radius: 6px;"
            "}"
            "QFrame:hover {"
            "  background-color: #1e2838;"
            "  border-color: #3d4b61;"
            "}"
        )

    def set_active(self, active: bool) -> None:
        self._active = active
        self._apply_style()

    def set_value(self, value: str) -> None:
        self.value_lbl.setText(value)


class _DeveloperProcessorLogDialog(QDialog):
    """Popup dialog matching the Developer Scan Log appearance."""

    def __init__(self, log_widget: QPlainTextEdit, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setWindowTitle("Developer Processor Log")
        self.resize(780, 480)
        self.setStyleSheet(
            "QDialog {"
            "  background-color: #141a23;"
            "  color: #e2e8f0;"
            "}"
        )

        layout = QVBoxLayout(self)
        layout.setContentsMargins(14, 14, 14, 14)
        layout.setSpacing(12)

        self.log_view = log_widget
        self.log_view.setStyleSheet(
            "QPlainTextEdit {"
            "  background-color: #0b0f17;"
            "  border: 1px solid #2e3848;"
            "  border-radius: 6px;"
            "  color: #34d399;"
            "  padding: 10px;"
            "  selection-background-color: #1e3a5f;"
            "}"
        )
        layout.addWidget(self.log_view, 1)

        btn_row = QHBoxLayout()
        btn_row.setSpacing(8)

        btn_style = (
            "QPushButton {"
            "  background-color: #212936;"
            "  border: 1px solid #2e3848;"
            "  border-radius: 6px;"
            "  color: #e2e8f0;"
            "  font-size: 12px;"
            "  font-weight: 500;"
            "  padding: 6px 14px;"
            "}"
            "QPushButton:hover {"
            "  background-color: #283242;"
            "  border-color: #3d4b61;"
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
        self._build_ui()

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

    def _build_left_panel(self) -> QWidget:
        container = QWidget()
        col = QVBoxLayout(container)
        col.setContentsMargins(0, 0, 0, 0)
        col.setSpacing(10)

        control_h = 32
        btn_w = 88

        # 1. Lexis Advance Connection (Chrome CDP)
        lexis_card = QFrame()
        lexis_card.setObjectName("PanelFrame")
        ll = QVBoxLayout(lexis_card)
        ll.setContentsMargins(14, 12, 14, 12)
        ll.setSpacing(8)

        lexis_hdr = QHBoxLayout()
        sec1 = QLabel("1. Lexis Advance Connection (Chrome CDP)")
        sec1.setObjectName("StepGuidePill")
        lexis_hdr.addWidget(sec1)
        lexis_hdr.addStretch(1)

        port_lbl = QLabel("Port:")
        port_lbl.setObjectName("SecondaryLabel")
        lexis_hdr.addWidget(port_lbl)

        self.cdp_port_edit = QLineEdit("9222")
        self.cdp_port_edit.setFixedSize(56, control_h - 2)
        self.cdp_port_edit.setAlignment(Qt.AlignmentFlag.AlignCenter)
        lexis_hdr.addWidget(self.cdp_port_edit)
        ll.addLayout(lexis_hdr)

        self.lexis_status_lbl = QLabel("○  Step 1 Needed: Click '1. Open Lexis Browser' below")
        self.lexis_status_lbl.setStyleSheet("color: #fbbf24; font-weight: 600; font-size: 11px;")
        self.lexis_status_lbl.setWordWrap(True)
        ll.addWidget(self.lexis_status_lbl)

        lexis_hint = QLabel(
            "Opens a dedicated Chrome window for the scanner (your login stays saved for next time)."
        )
        lexis_hint.setObjectName("SecondaryLabel")
        lexis_hint.setWordWrap(True)
        ll.addWidget(lexis_hint)

        lexis_btn_row = QHBoxLayout()
        lexis_btn_row.setSpacing(6)
        self.open_lexis_btn = QPushButton("1. Open Lexis Browser")
        self.open_lexis_btn.setObjectName("OutlineGreenButton")
        self.open_lexis_btn.setMinimumHeight(control_h)
        self.open_lexis_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        lexis_btn_row.addWidget(self.open_lexis_btn)

        self.check_lexis_btn = QPushButton("↻  2. Check Status")
        self.check_lexis_btn.setMinimumHeight(control_h)
        self.check_lexis_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        lexis_btn_row.addWidget(self.check_lexis_btn)

        lexis_btn_row.addStretch(1)
        self.lexis_help_btn = QPushButton("?  Why / Help")
        self.lexis_help_btn.setMinimumHeight(control_h)
        self.lexis_help_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        lexis_btn_row.addWidget(self.lexis_help_btn)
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

        # 3. BPM Rules & Output Options
        rules_card = QFrame()
        rules_card.setObjectName("PanelFrame")
        rl = QVBoxLayout(rules_card)
        rl.setContentsMargins(14, 12, 14, 12)
        rl.setSpacing(6)

        rules_hdr = QHBoxLayout()
        sec3 = QLabel("3. BPM Rules & Output Options")
        sec3.setObjectName("StepGuidePill")
        rules_hdr.addWidget(sec3)
        rules_hdr.addStretch(1)

        court_lbl = QLabel("Court (All 50 States):")
        court_lbl.setObjectName("SecondaryLabel")
        rules_hdr.addWidget(court_lbl)

        self.court_mode_combo = QComboBox()
        self.court_mode_combo.addItems(["AUTO", "NY", "KY", "OH"])
        self.court_mode_combo.setFixedWidth(78)
        self.court_mode_combo.setMinimumHeight(control_h - 4)
        rules_hdr.addWidget(self.court_mode_combo)
        rl.addLayout(rules_hdr)

        self.chk_delete_appendix = QCheckBox(
            "Auto-delete sensitive appendix pages & place cleaned PDFs in INCLUDED/"
        )
        self.chk_delete_appendix.setChecked(True)
        rl.addWidget(self.chk_delete_appendix)

        self.chk_clean_mode = QCheckBox(
            "Upload-Ready Clean Mode (INCLUDED + EXCLUDED only, no backup clutter)"
        )
        self.chk_clean_mode.setChecked(True)
        rl.addWidget(self.chk_clean_mode)


        col.addWidget(rules_card)

        # Action row: Run Auto-Process / Stop / Verify Folder
        run_row = QHBoxLayout()
        run_row.setSpacing(8)
        self.run_btn = QPushButton("▶  Run Auto-Process")
        self.run_btn.setObjectName("PrimaryButton")
        self.run_btn.setMinimumHeight(control_h)
        self.run_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.run_btn.clicked.connect(self.run_requested.emit)
        run_row.addWidget(self.run_btn)

        self.stop_btn = QPushButton("☐  Stop")
        self.stop_btn.setEnabled(False)
        self.stop_btn.setMinimumHeight(control_h)
        self.stop_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.stop_btn.clicked.connect(self.stop_requested.emit)
        run_row.addWidget(self.stop_btn)

        self.verify_btn = QPushButton("✓  Verify Folder")
        self.verify_btn.setMinimumHeight(control_h)
        self.verify_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        run_row.addWidget(self.verify_btn)
        run_row.addStretch(1)
        col.addLayout(run_row)

        # 4. Scan Progress card with popup expand button (matching CollectTab)
        progress_card = QFrame()
        progress_card.setObjectName("PanelFrame")
        pl = QVBoxLayout(progress_card)
        pl.setContentsMargins(14, 12, 14, 12)
        pl.setSpacing(8)

        prog_hdr = QHBoxLayout()
        prog_hdr.setSpacing(8)
        self.progress_label = QLabel("Idle — select a batch folder and click Run Auto-Process")
        self.progress_label.setStyleSheet(
            "color: #cbd5e1; font-size: 11px; font-weight: 600; background: transparent;"
        )
        prog_hdr.addWidget(self.progress_label)
        prog_hdr.addStretch(1)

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
            "  background-color: #212936;"
            "  border: 1px solid #2e3848;"
            "  border-radius: 5px;"
            "  color: #cbd5e1;"
            "  font-size: 12px;"
            "  font-weight: 600;"
            "  padding: 0px;"
            "}"
            "QPushButton:hover {"
            "  background-color: #283242;"
            "  border-color: #3d4b61;"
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
            "  background-color: #0b0f17;"
            "  border: 1px solid #2e3848;"
            "  border-radius: 4px;"
            "}"
            "QProgressBar::chunk {"
            "  background-color: #10b981;"
            "  border-radius: 3px;"
            "}"
        )
        pl.addWidget(self.progress_bar)

        col.addWidget(progress_card)
        col.addStretch(1)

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
            "  background-color: #212936;"
            "  border: 1px solid #2e3848;"
            "  border-radius: 6px;"
            "  color: #cbd5e1;"
            "  font-size: 11px;"
            "  font-weight: 600;"
            "  padding: 0px 12px;"
            "}"
            "QPushButton:hover {"
            "  background-color: #283242;"
            "  border-color: #3d4b61;"
            "  color: #f8fafc;"
            "}"
        )

        green_outline_style = (
            "QPushButton {"
            "  background-color: rgba(16, 185, 129, 0.10);"
            "  border: 1px solid #10b981;"
            "  border-radius: 6px;"
            "  color: #34d399;"
            "  font-size: 11px;"
            "  font-weight: 600;"
            "  padding: 0px 12px;"
            "}"
            "QPushButton:hover {"
            "  background-color: rgba(16, 185, 129, 0.18);"
            "  border-color: #34d399;"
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

        self.open_output_btn = QPushButton("Open Output")
        self.open_output_btn.setFixedHeight(30)
        self.open_output_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.open_output_btn.setStyleSheet(util_btn_style)
        hdr.addWidget(self.open_output_btn)

        self.batch_report_btn = QPushButton("Batch Report")
        self.batch_report_btn.setObjectName("OutlineGreenButton")
        self.batch_report_btn.setFixedHeight(30)
        self.batch_report_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.batch_report_btn.setStyleSheet(green_outline_style)
        hdr.addWidget(self.batch_report_btn)

        self.rtf_extractor_btn = QPushButton(".RTF Extractor")
        self.rtf_extractor_btn.setFixedHeight(30)
        self.rtf_extractor_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.rtf_extractor_btn.setStyleSheet(util_btn_style)
        hdr.addWidget(self.rtf_extractor_btn)

        self.bpm_guide_btn = QPushButton("BPM Guide")
        self.bpm_guide_btn.setFixedHeight(30)
        self.bpm_guide_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.bpm_guide_btn.setStyleSheet(util_btn_style)
        hdr.addWidget(self.bpm_guide_btn)

        self.help_btn = QPushButton("?  Help")
        self.help_btn.setObjectName("OutlineGreenButton")
        self.help_btn.setFixedHeight(30)
        self.help_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.help_btn.setStyleSheet(green_outline_style)
        hdr.addWidget(self.help_btn)
        layout.addLayout(hdr)

        # 2. Equal-width 2x4 KPI metric cards grid
        cards_grid = QGridLayout()
        cards_grid.setHorizontalSpacing(10)
        cards_grid.setVerticalSpacing(10)
        for c in range(4):
            cards_grid.setColumnStretch(c, 1)

        self.card_total = _MetricCard("Total PDFs", "0", "All scanned", "#f8fafc", active=True)
        self.card_included = _MetricCard("INCLUDED", "0", "In INCLUDED/", "#34d399")
        self.card_dupla = _MetricCard("DupLA (Lexis)", "0", "In EXCLUDED/", "#fbbf24")
        self.card_excluded = _MetricCard("Excluded (Other)", "0", "In EXCLUDED/", "#f87171")
        self.card_needs_review = _MetricCard("Needs Review", "0", "In NEEDS_REVIEW/", "#fbbf24")
        self.card_ai_review = _MetricCard("AI Review", "0", "In AI_REVIEW/", "#94a3b8")
        self.card_cleaned = _MetricCard("Cleaned Pages", "0", "Subset w/ deletions", "#34d399")
        self.card_sticky = _MetricCard("Sticky Notes", "0", "On INCLUDED p.1", "#cbd5e1")

        cards = (
            self.card_total,
            self.card_included,
            self.card_dupla,
            self.card_excluded,
            self.card_needs_review,
            self.card_ai_review,
            self.card_cleaned,
            self.card_sticky,
        )
        for i, card in enumerate(cards):
            cards_grid.addWidget(card, i // 4, i % 4)
        layout.addLayout(cards_grid)

        # 3. Clean two-row toolbar: (a) Filter + Search + Count, (b) Row Actions
        toolbar_frame = QFrame()
        toolbar_frame.setStyleSheet(
            "QFrame {"
            "  background-color: #151b26;"
            "  border: 1px solid #252f3f;"
            "  border-radius: 8px;"
            "}"
        )
        tb = QVBoxLayout(toolbar_frame)
        tb.setContentsMargins(10, 8, 10, 8)
        tb.setSpacing(8)

        # Row A: Filter + Search + PDF Count pill
        filter_row = QHBoxLayout()
        filter_row.setSpacing(8)

        filter_lbl = QLabel("Filter:")
        filter_lbl.setStyleSheet(
            "color: #94a3b8; font-size: 11px; font-weight: 600; background: transparent; border: none;"
        )
        filter_row.addWidget(filter_lbl)

        self.filter_combo = QComboBox()
        self.filter_combo.addItems(
            ["ALL", "INCLUDED", "EXCLUDED", "NEEDS_REVIEW", "AI_REVIEW", "CLEANED"]
        )
        self.filter_combo.setMinimumWidth(130)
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

        self.pdf_count_label = QLabel("0 PDFs")
        self.pdf_count_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.pdf_count_label.setFixedHeight(26)
        self.pdf_count_label.setStyleSheet(
            "QLabel {"
            "  background-color: #1e293b;"
            "  border: 1px solid #334155;"
            "  border-radius: 13px;"
            "  color: #cbd5e1;"
            "  font-size: 11px;"
            "  font-weight: 600;"
            "  padding: 0px 10px;"
            "}"
        )
        filter_row.addWidget(self.pdf_count_label)
        tb.addLayout(filter_row)

        # Row B: Selected row actions (grouped cleanly, no orphan Exclude button)
        action_row = QHBoxLayout()
        action_row.setSpacing(8)

        self.open_pdf_btn = QPushButton("Open PDF")
        self.open_pdf_btn.setFixedHeight(30)
        self.open_pdf_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.open_pdf_btn.setStyleSheet(util_btn_style)
        action_row.addWidget(self.open_pdf_btn)

        self.quick_review_btn = QPushButton("Quick Review")
        self.quick_review_btn.setFixedHeight(30)
        self.quick_review_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.quick_review_btn.setStyleSheet(util_btn_style)
        action_row.addWidget(self.quick_review_btn)

        action_row.addStretch(1)

        self.exclude_btn = QPushButton("✕  Exclude...")
        self.exclude_btn.setObjectName("DangerButton")
        self.exclude_btn.setFixedHeight(30)
        self.exclude_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.exclude_btn.setStyleSheet(
            "QPushButton#DangerButton {"
            "  background-color: #2c1820;"
            "  border: 1px solid #5c2633;"
            "  border-radius: 6px;"
            "  color: #f87171;"
            "  font-size: 11px;"
            "  font-weight: 600;"
            "  padding: 0px 12px;"
            "}"
            "QPushButton#DangerButton:hover {"
            "  background-color: #3b1e29;"
            "  border-color: #7f2d3f;"
            "  color: #fca5a5;"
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

        # 4. Results table (responsive columns, crisp dark styling)
        self.results_table = QTableWidget(0, 3)
        self.results_table.setHorizontalHeaderLabels(
            ["Folder / Action", "Final Filename", "Lexis Cite / Exclusion Reason / Deleted Pages"]
        )
        self.results_table.setSelectionBehavior(QTableWidget.SelectionBehavior.SelectRows)
        self.results_table.setSelectionMode(QTableWidget.SelectionMode.SingleSelection)
        self.results_table.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        self.results_table.setAlternatingRowColors(True)
        self.results_table.setShowGrid(False)
        self.results_table.verticalHeader().setVisible(False)
        self.results_table.setStyleSheet(
            "QTableWidget {"
            "  background-color: #121822;"
            "  alternate-background-color: #161d29;"
            "  border: 1px solid #2e3848;"
            "  border-radius: 8px;"
            "  color: #e2e8f0;"
            "  font-size: 12px;"
            "}"
            "QTableWidget::item {"
            "  padding: 6px 10px;"
            "  border-bottom: 1px solid #1e2736;"
            "}"
            "QTableWidget::item:selected {"
            "  background-color: #1e3a5f;"
            "  color: #f8fafc;"
            "}"
            "QHeaderView::section {"
            "  background-color: #1a212e;"
            "  color: #cbd5e1;"
            "  font-size: 11px;"
            "  font-weight: 600;"
            "  padding: 8px 10px;"
            "  border: none;"
            "  border-bottom: 1px solid #2e3848;"
            "  border-right: 1px solid #252f3f;"
            "}"
        )
        hdr_view = self.results_table.horizontalHeader()
        hdr_view.setStretchLastSection(True)
        hdr_view.setSectionResizeMode(0, QHeaderView.ResizeMode.Interactive)
        hdr_view.setSectionResizeMode(1, QHeaderView.ResizeMode.Interactive)
        hdr_view.setSectionResizeMode(2, QHeaderView.ResizeMode.Stretch)
        self.results_table.setColumnWidth(0, 150)
        self.results_table.setColumnWidth(1, 220)
        self.results_table.itemSelectionChanged.connect(self._update_detail_box)
        layout.addWidget(self.results_table, 1)

        # 5. Selected PDF decision breakdown bar (styled after CollectTab HintBanner)
        detail_frame = QFrame()
        detail_frame.setObjectName("HintBanner")
        detail_frame.setStyleSheet(
            "QFrame#HintBanner {"
            "  background-color: #111927;"
            "  border: 1px solid #28354a;"
            "  border-radius: 6px;"
            "}"
        )
        dl = QHBoxLayout(detail_frame)
        dl.setContentsMargins(12, 8, 12, 8)
        dl.setSpacing(10)

        info_icon = QLabel("ⓘ")
        info_icon.setStyleSheet(
            "color: #93c5fd; font-size: 14px; background: transparent; border: none;"
        )
        info_icon.setAlignment(Qt.AlignmentFlag.AlignCenter)
        dl.addWidget(info_icon)

        self.detail_body = QLabel(
            "Click any row above to view its full BPM decision breakdown, renamed filename, and deleted pages"
        )
        self.detail_body.setWordWrap(True)
        self.detail_body.setStyleSheet(
            "color: #e2e8f0; font-size: 11px; background: transparent; border: none;"
        )
        dl.addWidget(self.detail_body, 1)
        layout.addWidget(detail_frame)

        return panel

    # --- Handlers -----------------------------------------------------------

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
        action = self.results_table.item(row, 0)
        fname = self.results_table.item(row, 1)
        reason = self.results_table.item(row, 2)
        parts = [
            p for p in (
                action.text() if action else "",
                fname.text() if fname else "",
                reason.text() if reason else "",
            )
            if p
        ]
        self.detail_body.setText(" — ".join(parts))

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