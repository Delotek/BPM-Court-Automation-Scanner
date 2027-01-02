from __future__ import annotations

import re
import time
from datetime import datetime
from pathlib import Path
from typing import Any

import openpyxl
from PySide6.QtCore import QSize, Qt, QTimer, QUrl
from PySide6.QtGui import QColor, QDesktopServices, QIcon, QPainter, QPen, QPixmap
from PySide6.QtWidgets import (
    QAbstractItemView,
    QApplication,
    QComboBox,
    QDialog,
    QFileDialog,
    QFrame,
    QGridLayout,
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

from bpm_court_autoscan import manual_collect_dir, ohio_dir
from bpm_court_autoscan.courts.Ohio.worker import Oh2ndWorker
from bpm_court_autoscan.gui.responsive import scale_px
from bpm_court_autoscan.gui.theme import mono_font

_OH2ND_STYLE = """
QWidget#Oh2ndPanel {
    background: transparent;
    color: #e2e8f0;
    font-family: "Segoe UI", "Inter", sans-serif;
    font-size: 12px;
}

QFrame#PanelFrame {
    background-color: #0f172a;
    border: 1px solid #1e293b;
    border-radius: 10px;
}

QLabel#StepGuidePill {
    background-color: rgba(16, 185, 129, 0.12);
    color: #34d399;
    border: 1px solid rgba(16, 185, 129, 0.35);
    border-radius: 6px;
    padding: 5px 10px;
    font-weight: 600;
    font-size: 12px;
}

QLabel#FilterLabel {
    color: #94a3b8;
    font-size: 11px;
    font-weight: 600;
    padding-left: 2px;
}

QComboBox, QLineEdit {
    background-color: #111827;
    color: #f1f5f9;
    border: 1px solid #334155;
    border-radius: 6px;
    padding: 4px 6px 4px 8px;
    min-height: 26px;
    selection-background-color: #059669;
}

QComboBox:hover, QLineEdit:hover {
    border-color: #475569;
}

QComboBox:focus, QLineEdit:focus {
    border-color: #10b981;
    background-color: #0b1220;
}

QComboBox::drop-down {
    border: none;
    width: 16px;
}

QComboBox QAbstractItemView {
    background-color: #0f172a;
    color: #f1f5f9;
    border: 1px solid #334155;
    selection-background-color: #065f46;
    selection-color: #ecfdf5;
    outline: 0;
}

QComboBox QAbstractItemView::item {
    min-height: 24px;
    padding: 2px 8px;
}

QPushButton {
    background-color: #1e293b;
    color: #e2e8f0;
    border: 1px solid #334155;
    border-radius: 6px;
    padding: 7px 14px;
    font-weight: 600;
    font-size: 12px;
}

QPushButton:hover:enabled {
    background-color: #273549;
    border-color: #475569;
}

QPushButton:pressed:enabled {
    background-color: #162032;
}

QPushButton:disabled {
    color: #64748b;
    background-color: #131c2e;
    border-color: #1e293b;
}

QPushButton#PrimaryButton {
    background-color: #10b981;
    color: #052e16;
    border: 1px solid #34d399;
}

QPushButton#PrimaryButton:hover:enabled {
    background-color: #34d399;
}

QPushButton#PrimaryButton:pressed:enabled {
    background-color: #059669;
    color: #ecfdf5;
}

QPushButton#PrimaryButton:disabled {
    background-color: #164e3d;
    color: #6ee7b7;
    border-color: #1f6b53;
}

QPushButton#DangerButton:hover:enabled {
    background-color: rgba(239, 68, 68, 0.16);
    border-color: rgba(239, 68, 68, 0.55);
    color: #fca5a5;
}

QFrame#LogCard {
    background-color: #0b1220;
    border: 1px solid #1e293b;
    border-radius: 8px;
}

QFrame#CurrentActivityCard {
    background-color: #141a23;
    border: 1px solid #263040;
    border-radius: 5px;
}

QLabel#ProgressMeta {
    color: #94a3b8;
    font-size: 11px;
    background: transparent;
}

QProgressBar {
    background-color: #1e293b;
    border: none;
    border-radius: 4px;
    text-align: center;
    color: #f8fafc;
    font-size: 9px;
    font-weight: 600;
}

QProgressBar::chunk {
    background-color: #10b981;
    border-radius: 4px;
}

QTableWidget {
    background-color: #0b1220;
    alternate-background-color: #0f172a;
    color: #e2e8f0;
    border: 1px solid #1e293b;
    border-radius: 8px;
    gridline-color: #1e293b;
    selection-background-color: rgba(16, 185, 129, 0.18);
    selection-color: #f8fafc;
    outline: 0;
}

QTableWidget::item {
    padding: 4px 8px;
    border: none;
}

QTableWidget::item:selected {
    background-color: rgba(16, 185, 129, 0.20);
    color: #ecfdf5;
}

QHeaderView::section {
    background-color: #172033;
    color: #cbd5e1;
    border: none;
    border-bottom: 1px solid #334155;
    border-right: 1px solid #1e293b;
    padding: 7px 8px;
    font-weight: 600;
    font-size: 11px;
}

QScrollBar:vertical, QScrollBar:horizontal {
    background: #0b1220;
    width: 6px;
    height: 6px;
    margin: 0;
}

QScrollBar::handle:vertical, QScrollBar::handle:horizontal {
    background: #334155;
    border-radius: 3px;
    min-height: 24px;
    min-width: 24px;
}

QScrollBar::handle:vertical:hover, QScrollBar::handle:horizontal:hover {
    background: #475569;
}

QScrollBar::add-line, QScrollBar::sub-line {
    width: 0;
    height: 0;
}

QLabel#HintBanner {
    background-color: #0b1220;
    color: #cbd5e1;
    border: 1px solid #1e293b;
    border-left: 3px solid #10b981;
    border-radius: 6px;
    padding: 8px 12px;
    font-size: 11px;
}

QSplitter::handle {
    background: transparent;
}
"""


def _expand_icon() -> QIcon:
    """Same diagonal expand arrow icon used by New York's CollectTab."""
    pixmap = QPixmap(24, 24)
    pixmap.fill(Qt.GlobalColor.transparent)

    painter = QPainter(pixmap)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing)
    pen = QPen(QColor("#cbd5e1"), 2.4)
    pen.setCapStyle(Qt.PenCapStyle.RoundCap)
    pen.setJoinStyle(Qt.PenJoinStyle.RoundJoin)
    painter.setPen(pen)
    painter.drawLine(7, 17, 17, 7)
    painter.drawLine(9, 7, 17, 7)
    painter.drawLine(17, 7, 17, 15)
    painter.end()
    return QIcon(pixmap)


class _ExpandedLogDialog(QDialog):
    """Modal dialog showing the full System log."""

    def __init__(self, text: str, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setWindowTitle("System Log")
        app = QApplication.instance()
        ui_scale = app.property("bpm_ui_scale") if app is not None else 1.0
        scale = float(ui_scale) if isinstance(ui_scale, (int, float)) else 1.0
        screen = self.screen() or QApplication.primaryScreen()
        avail = screen.availableGeometry() if screen is not None else None
        target_w, target_h = scale_px(820, scale), scale_px(520, scale)
        if avail is not None:
            target_w = min(target_w, int(avail.width() * 0.90))
            target_h = min(target_h, int(avail.height() * 0.90))
        self.resize(target_w, target_h)
        layout = QVBoxLayout(self)
        self.log_view = QPlainTextEdit()
        self.log_view.setObjectName("ScanLog")
        self.log_view.setReadOnly(True)
        self.log_view.setFont(mono_font(9))
        self.log_view.setPlainText(text)
        layout.addWidget(self.log_view)

        btn_row = QHBoxLayout()
        clear_btn = QPushButton("🗑  Clear Log")
        clear_btn.setSizePolicy(QSizePolicy.Policy.Preferred, QSizePolicy.Policy.Fixed)
        clear_btn.clicked.connect(self.log_view.clear)
        btn_row.addWidget(clear_btn)
        btn_row.addStretch()

        close_btn = QPushButton("Close")
        close_btn.setSizePolicy(QSizePolicy.Policy.Preferred, QSizePolicy.Policy.Fixed)
        close_btn.setMinimumWidth(close_btn.sizeHint().width())
        close_btn.clicked.connect(self.accept)
        btn_row.addWidget(close_btn)
        layout.addLayout(btn_row)

    def set_log_text(self, text: str) -> None:
        self.log_view.setPlainText(text)


def _format_duration(seconds: float) -> str:
    total = max(0, int(round(seconds)))
    mins, secs = divmod(total, 60)
    hours, mins = divmod(mins, 60)
    if hours > 0:
        return f"{hours}h {mins}m {secs}s"
    return f"{mins}m {secs}s"


def _normalize_options(raw_options: list[dict[str, Any]]) -> list[dict[str, str]]:
    """Expand any newline-concatenated option labels into clean single items."""
    cleaned: list[dict[str, str]] = []
    for opt in raw_options or []:
        raw_label = str(opt.get("label", ""))
        raw_value = str(opt.get("value", ""))
        lines = [line.strip() for line in raw_label.splitlines() if line.strip()]
        if len(lines) <= 1:
            if lines:
                cleaned.append({"label": lines[0], "value": raw_value or lines[0]})
        else:
            values = [v.strip() for v in raw_value.splitlines() if v.strip()]
            for idx, line in enumerate(lines):
                val = values[idx] if len(values) == len(lines) else line
                cleaned.append({"label": line, "value": val})
    return cleaned


def _format_case_number(raw_case_no: str, county: str) -> str:
    """Convert raw court case numbers into county-specific search formats."""
    raw = (raw_case_no or "").strip()
    if not raw:
        return ""

    first = re.split(r"[;&,]|\band\b", raw, flags=re.IGNORECASE)[0].strip()
    c = (county or "").strip().lower()

    if "montgomery" in c:
        if first.isdigit():
            return f"CA{int(first)}"
        return raw

    m = re.match(
        r"^(?:(\d{2,4})\s*[-\s]?)?(?:CA|C\.A\.)\s*[-\s]?(\d+)$",
        first,
        re.IGNORECASE,
    )
    if not m:
        return raw

    raw_year, raw_num = m.group(1), m.group(2)
    num_int = int(raw_num)

    yy = ""
    yyyy = ""
    if raw_year:
        if len(raw_year) == 2:
            yy = raw_year
            yyyy = f"20{raw_year}" if int(raw_year) < 50 else f"19{raw_year}"
        else:
            yyyy = raw_year
            yy = raw_year[-2:]

    if "champaign" in c and yyyy:
        return f"{yyyy} CA {num_int:05d}"
    if "clark" in c and yy:
        return f"{yy}CA{num_int:05d}"
    if "darke" in c and yy:
        return f"{yy}CA{num_int:05d}"
    if "greene" in c and yyyy:
        return f"{yyyy} CA {num_int:04d}"
    if "miami" in c and yyyy:
        return f"{yyyy} COURT OF APPEALS {num_int}"

    return raw


def _normalize_docket_key(raw_case_no: str) -> str:
    """Normalize a case number for identity comparisons (dedupe / row match).

    Strips separators and uppercases so ``2002 CA 123``, ``CA123``-style
    spellings of the same docket compare equal.
    """
    return re.sub(r"[^A-Za-z0-9]", "", str(raw_case_no or "")).upper()


class Oh2ndCollectPanel(QWidget):
    LOG_SEPARATOR = "--------------------------------------------------"

    def __init__(
        self,
        config: Any,
        on_status: Any = None,
        on_state_changed: Any = None,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self.setObjectName("Oh2ndPanel")
        self.setStyleSheet(_OH2ND_STYLE)

        self.config = config
        self.on_status = on_status
        self.on_state_changed = on_state_changed
        self._busy = False
        self._worker: Oh2ndWorker | None = None
        self._expanded_log_dialog: _ExpandedLogDialog | None = None
        self._selected_year: str = ""
        self._rows: list[dict[str, str]] = []
        self._filtered_rows: list[dict[str, str]] = []
        self._connect_state = "idle"  # idle | connecting | connected | failed

        # Progress dashboard tracking
        self._run_started_at: float | None = None
        self._last_elapsed_seconds: float = 0.0
        self._active_county_label: str = ""
        self._dl_total: int = 0
        # Live per-case counters for the Scan Progress card.
        self._downloaded_count: int = 0  # total BPM documents across cases
        self._no_match_count: int = 0    # cases with 0 docs and no error
        self._failed_count: int = 0      # cases that errored
        self._dl_processed: int = 0      # cases finished (all statuses)
        self._dl_active: bool = False
        # Live BPM breakdown by document type (hover tooltip on the BPM pill).
        self._dl_doc_types: dict[str, tuple[int, int, int]] = {}  # docket -> (briefs, pleadings, motions)
        self._dl_briefs: int = 0
        self._dl_pleadings: int = 0
        self._dl_motions: int = 0
        self._elapsed_timer = QTimer(self)
        self._elapsed_timer.setInterval(1000)
        self._elapsed_timer.timeout.connect(self._tick_elapsed)

        # Load button spinner & countdown state
        self._load_spinner_timer = QTimer()
        self._load_spinner_timer.timeout.connect(self._update_load_spinner)
        self._load_spinner_start_time = None
        self._load_spinner_chars = ["⠋", "⠙", "⠹", "⠸", "⠼", "⠴", "⠦", "⠧", "⠇", "⠏"]
        self._load_spinner_idx = 0
        self._load_remaining_rows: int | None = None
        self._load_retrieved_rows: int = 0
        self._load_total_rows: int | None = None

        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)

        self.splitter = QSplitter(Qt.Orientation.Horizontal)
        self.splitter.setHandleWidth(12)

        # ── LEFT PANEL: Search Filters & Opinions ──────────────────────
        left = QFrame()
        left.setObjectName("PanelFrame")
        left_layout = QVBoxLayout(left)
        left_layout.setContentsMargins(14, 14, 14, 14)
        left_layout.setSpacing(10)

        pill = QLabel("2. Search Filters & Opinions (Supreme Court of Ohio)")
        pill.setObjectName("StepGuidePill")
        left_layout.addWidget(pill)

        # Clean 3-column filter grid (Sources | Year | County)
        filter_grid = QGridLayout()
        filter_grid.setHorizontalSpacing(10)
        filter_grid.setVerticalSpacing(5)

        lbl_source = QLabel("Sources")
        lbl_year = QLabel("Year")
        lbl_county = QLabel("County")
        for lbl in (lbl_source, lbl_year, lbl_county):
            lbl.setObjectName("FilterLabel")

        self.source = QComboBox()
        self.source.setPlaceholderText("Select Source")
        self.source.setMaxVisibleItems(15)
        self.source.setMinimumHeight(34)
        self.source.setSizeAdjustPolicy(QComboBox.SizeAdjustPolicy.AdjustToContents)
        self.source.view().setMinimumWidth(250)

        self.year = QComboBox()
        self.year.setPlaceholderText("Year")
        self.year.setMaxVisibleItems(15)
        self.year.setMinimumHeight(34)
        self.year.setSizeAdjustPolicy(QComboBox.SizeAdjustPolicy.AdjustToContents)
        self.year.setMinimumWidth(62)
        self.year.setMaximumWidth(66)

        self.county = QComboBox()
        self.county.setPlaceholderText("County")
        self.county.setMaxVisibleItems(15)
        self.county.setMinimumHeight(34)
        self.county.setSizeAdjustPolicy(QComboBox.SizeAdjustPolicy.AdjustToContents)
        self.county.setMinimumWidth(98)
        self.county.setMaximumWidth(112)

        self.load_btn = QPushButton("Load")
        self.load_btn.setObjectName("PrimaryButton")
        self.load_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.load_btn.setFixedSize(56, 34)
        self.load_btn.setStyleSheet("padding: 0px;")
        self.load_btn.setToolTip("Load cases for selected Source, Year, and County")
        self.load_btn.clicked.connect(self._scan)

        filter_grid.addWidget(lbl_source, 0, 0)
        filter_grid.addWidget(lbl_year, 0, 1)
        filter_grid.addWidget(lbl_county, 0, 2)
        filter_grid.addWidget(QLabel(""), 0, 3)

        filter_grid.addWidget(self.source, 1, 0)
        filter_grid.addWidget(self.year, 1, 1)
        filter_grid.addWidget(self.county, 1, 2)
        filter_grid.addWidget(self.load_btn, 1, 3)

        filter_grid.setColumnStretch(0, 1)
        filter_grid.setColumnStretch(1, 0)
        filter_grid.setColumnStretch(2, 0)
        filter_grid.setColumnStretch(3, 0)
        left_layout.addLayout(filter_grid)

        btn_row = QHBoxLayout()
        btn_row.setSpacing(8)
        self.scan_btn = QPushButton("Scan && Download")
        self.scan_btn.setObjectName("PrimaryButton")
        self.scan_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.scan_btn.setToolTip(
            "Download BPM (Briefs, Pleadings, Motions) via Google Chrome "
            "(solve any CAPTCHA in the browser window)"
        )
        self.scan_btn.clicked.connect(self._scan_and_download)

        self.stop_btn = QPushButton("Stop")
        self.stop_btn.setObjectName("DangerButton")
        self.stop_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.stop_btn.setEnabled(False)
        self.stop_btn.clicked.connect(self._stop)

        for b in (self.scan_btn, self.stop_btn):
            btn_row.addWidget(b)
        left_layout.addLayout(btn_row)

        # ── Scan Progress Card (matches New York CollectTab) ───────────
        self.log_card = QFrame()
        self.log_card.setObjectName("LogCard")
        self.log_card.setSizePolicy(
            QSizePolicy.Policy.Preferred, QSizePolicy.Policy.Maximum
        )
        progress_layout = QVBoxLayout(self.log_card)
        progress_layout.setContentsMargins(12, 10, 12, 10)
        progress_layout.setSpacing(6)

        # 1. Header row: Title • Dot • Status  ---stretch---  0 of 0 cases done • 0%  [↗]
        hdr_row = QHBoxLayout()
        hdr_row.setContentsMargins(0, 0, 0, 0)
        hdr_row.setSpacing(6)

        self.scan_progress_title = QLabel("Scan Progress")
        self.scan_progress_title.setStyleSheet(
            "color: #f1f5f9; font-weight: 600; font-size: 12px; background: transparent;"
        )
        hdr_row.addWidget(self.scan_progress_title)

        self.scan_status_dot = QFrame()
        self.scan_status_dot.setFixedSize(8, 8)
        self.scan_status_dot.setStyleSheet(
            "background-color: #64748b; border-radius: 4px; border: none;"
        )
        hdr_row.addWidget(self.scan_status_dot, 0, Qt.AlignmentFlag.AlignVCenter)

        self.scan_status_label = QLabel("Idle")
        self.scan_status_label.setStyleSheet(
            "color: #94a3b8; font-weight: 600; font-size: 11px; background: transparent;"
        )
        hdr_row.addWidget(self.scan_status_label)

        hdr_row.addStretch(1)

        self.progress_meta_label = QLabel("0 of 0 cases done • 0%")
        self.progress_meta_label.setObjectName("ProgressMeta")
        hdr_row.addWidget(self.progress_meta_label, 0, Qt.AlignmentFlag.AlignVCenter)

        self.expand_log_btn = QPushButton("")
        self.expand_log_btn.setObjectName("ExpandLogButton")
        self.expand_log_btn.setIcon(_expand_icon())
        self.expand_log_btn.setIconSize(QSize(13, 13))
        self.expand_log_btn.setFixedSize(26, 24)
        self.expand_log_btn.setToolTip("Expand Scan Log")
        self.expand_log_btn.setAccessibleName("Expand Developer Log")
        self.expand_log_btn.setStyleSheet(
            "QPushButton#ExpandLogButton {"
            "  background-color: #212936;"
            "  border: 1px solid #2e3848;"
            "  border-radius: 4px;"
            "  padding: 0px;"
            "}"
            "QPushButton#ExpandLogButton:hover {"
            "  background-color: #283242;"
            "  border-color: #3d4b61;"
            "}"
        )
        self.expand_log_btn.clicked.connect(self._expand_log)
        hdr_row.addWidget(self.expand_log_btn, 0, Qt.AlignmentFlag.AlignVCenter)
        progress_layout.addLayout(hdr_row)

        # 2. Download progress bar (kept thin and clean)
        self.progress_bar = QProgressBar()
        self.progress_bar.setRange(0, 100)
        self.progress_bar.setValue(0)
        self.progress_bar.setTextVisible(True)
        self.progress_bar.setFixedHeight(10)
        progress_layout.addWidget(self.progress_bar)

        # 3. Compact single-line Current Activity box (matches NY)
        activity_card = QFrame()
        activity_card.setObjectName("CurrentActivityCard")
        activity_card.setFixedHeight(28)
        activity_card.setStyleSheet(
            "QFrame#CurrentActivityCard {"
            "  background-color: #141a23;"
            "  border: 1px solid #263040;"
            "  border-radius: 5px;"
            "}"
        )
        activity_layout = QHBoxLayout(activity_card)
        activity_layout.setContentsMargins(8, 0, 8, 0)
        activity_layout.setSpacing(0)

        self.progress_label = QLabel(
            "<span style='color:#e2e8f0; font-weight:600;'>Current Activity:</span> "
            "<span style='color:#94a3b8;'>Waiting to start...</span>"
        )
        self.progress_label.setTextFormat(Qt.TextFormat.RichText)
        self.progress_label.setWordWrap(False)
        self.progress_label.setFixedHeight(26)
        self.progress_label.setSizePolicy(
            QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Fixed
        )
        self.progress_label.setStyleSheet(
            "font-size: 11px; background: transparent; border: none;"
        )
        activity_layout.addWidget(self.progress_label, 1)
        progress_layout.addWidget(activity_card)

        # 4. Bottom 4 metric pills row (matches NY style)
        pills_row = QHBoxLayout()
        pills_row.setContentsMargins(0, 2, 0, 0)
        pills_row.setSpacing(6)

        pill_specs = (
            ("pill_downloaded", "0 BPM",
             "BPM documents (Briefs, Pleadings, Motions) downloaded",
             "#112b26", "#1d4d42", "#34d399", "600"),
            ("pill_no_match", "0 No Match",
             "No Records Found or No BPM Documents Found",
             "#1c2432", "#2b3648", "#cbd5e1", "500"),
            ("pill_failed", "0 Failed",
             "Cases that failed to download",
             "#2a1a1d", "#5c262d", "#fca5a5", "600"),
            ("pill_elapsed", "0m 0s",
             "Download elapsed time",
             "#1a212e", "#2a3444", "#94a3b8", "500"),
        )
        for attr, text, tip, bg, border, fg, weight in pill_specs:
            pill_lbl = QLabel(text)
            pill_lbl.setAlignment(Qt.AlignmentFlag.AlignCenter)
            pill_lbl.setFixedHeight(28)
            pill_lbl.setToolTip(tip)
            pill_lbl.setStyleSheet(
                f"background-color: {bg}; border: 1px solid {border}; "
                f"border-radius: 5px; color: {fg}; font-weight: {weight}; "
                "font-size: 11px; padding: 0px 8px;"
            )
            setattr(self, attr, pill_lbl)
            pills_row.addWidget(pill_lbl, 1)

        # Live BPM breakdown tooltip (replaces the static hint on the BPM pill).
        self._update_bpm_tooltip()

        progress_layout.addLayout(pills_row)

        # Hidden backing QPlainTextEdit keeps full developer log (matches NY)
        self.scan_log = QPlainTextEdit()
        self.scan_log.setObjectName("ScanLog")
        self.scan_log.setReadOnly(True)
        self.scan_log.setFont(mono_font(9))
        self.scan_log.setMaximumBlockCount(2000)
        self.scan_log.setVisible(False)
        progress_layout.addWidget(self.scan_log)

        left_layout.addWidget(self.log_card, 0)

        self.docket_table = self._build_table(
            ["#", "County", "Case No.", "Case Caption", "Posted"]
        )
        self.docket_table.setSelectionMode(
            QAbstractItemView.SelectionMode.MultiSelection
        )
        self.docket_table.setColumnWidth(0, 52)
        left_layout.addWidget(self.docket_table, 1)

        # ── RIGHT PANEL: Collected Court Records ───────────────────────
        right = QFrame()
        right.setObjectName("PanelFrame")
        right_layout = QVBoxLayout(right)
        right_layout.setContentsMargins(14, 14, 14, 14)
        right_layout.setSpacing(10)

        right_pill = QLabel("3. Collected Court Records & Opinions")
        right_pill.setObjectName("StepGuidePill")
        right_layout.addWidget(right_pill)

        toolbar = QHBoxLayout()
        toolbar.setSpacing(8)
        self.search_box = QLineEdit()
        self.search_box.setPlaceholderText("Search case #, caption, county, or filed date...")
        self.search_box.setClearButtonEnabled(True)
        self.search_box.textChanged.connect(self._apply_search)
        toolbar.addWidget(self.search_box, 1)

        self.open_folder_btn = QPushButton("Open Folder")
        self.open_folder_btn.setObjectName("PrimaryButton")
        self.open_folder_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.open_folder_btn.clicked.connect(self.open_output_folder)

        self.rescan_selected_btn = QPushButton("Re-scan Selected")
        self.rescan_selected_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.rescan_selected_btn.setEnabled(False)
        self.rescan_selected_btn.setToolTip(
            "Re-run BPM download for the selected row(s) in Collected Court Records"
        )
        self.rescan_selected_btn.clicked.connect(self._rescan_selected)

        self.export_excel_btn = QPushButton("Export to Excel")
        self.export_excel_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.export_excel_btn.clicked.connect(self._export_to_excel)

        self.copy_btn = QPushButton("Copy Case #")
        self.copy_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.copy_btn.clicked.connect(self._copy_case_no)

        for b in (
            self.open_folder_btn,
            self.rescan_selected_btn,
            self.export_excel_btn,
            self.copy_btn,
        ):
            toolbar.addWidget(b)
        right_layout.addLayout(toolbar)

        self.matched_table = self._build_table(
            ["#", "County", "Case No.", "Case Caption", "Filed Date", "Docs No."]
        )
        self.matched_table.setSelectionMode(
            QAbstractItemView.SelectionMode.MultiSelection
        )
        self.matched_table.setColumnWidth(0, 52)
        self.matched_table.itemSelectionChanged.connect(self._on_select)
        right_layout.addWidget(self.matched_table, 1)

        self.hint = QLabel("Select a case to view full caption and opinion PDF URL.")
        self.hint.setObjectName("HintBanner")
        self.hint.setWordWrap(True)
        self.hint.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        right_layout.addWidget(self.hint)

        self.splitter.addWidget(left)
        self.splitter.addWidget(right)
        self.splitter.setSizes([430, 670])
        root.addWidget(self.splitter)

    def _expand_log(self) -> None:
        if self._expanded_log_dialog is None:
            self._expanded_log_dialog = _ExpandedLogDialog(
                self.scan_log.toPlainText(), self
            )
        else:
            self._expanded_log_dialog.set_log_text(self.scan_log.toPlainText())
        self._expanded_log_dialog.open()

    def _set_activity_text(self, activity: str) -> None:
        # Collapse any newlines/extra whitespace so the label is always 1 line
        one_line = " ".join(str(activity or "").split())
        # Keep the full message available on hover
        self.progress_label.setToolTip(one_line)
        # Truncate cleanly so it fits inside the single-line bar
        display = one_line[:95] + "…" if len(one_line) > 98 else one_line
        self.progress_label.setText(
            "<span style='color:#e2e8f0; font-weight:600;'>Current Activity:</span> "
            f"<span style='color:#cbd5e1;'>{display}</span>"
        )

    def _set_progress_state(
        self,
        status: str,
        activity: str,
        *,
        dot_color: str = "#64748b",
        text_color: str = "#94a3b8",
        meta: str | None = None,
    ) -> None:
        self.scan_status_dot.setStyleSheet(
            f"background-color: {dot_color}; border-radius: 4px; border: none;"
        )
        self.scan_status_label.setText(status)
        self.scan_status_label.setStyleSheet(
            f"color: {text_color}; font-weight: 600; font-size: 11px; background: transparent;"
        )
        self._set_activity_text(activity)
        if meta is not None:
            self.progress_meta_label.setText(meta)

    def _start_elapsed(self) -> None:
        self._run_started_at = time.monotonic()
        self._last_elapsed_seconds = 0.0
        self.pill_elapsed.setText("0m 0s")
        if not self._elapsed_timer.isActive():
            self._elapsed_timer.start()

    def _stop_elapsed(self) -> None:
        if self._run_started_at is not None:
            self._last_elapsed_seconds = max(0.0, time.monotonic() - self._run_started_at)
            self._run_started_at = None
        if self._elapsed_timer.isActive():
            self._elapsed_timer.stop()
        self.pill_elapsed.setText(_format_duration(self._last_elapsed_seconds))

    def _tick_elapsed(self) -> None:
        if self._run_started_at is not None:
            self.pill_elapsed.setText(_format_duration(time.monotonic() - self._run_started_at))

    def _build_table(self, headers: list[str]) -> QTableWidget:
        table = QTableWidget(0, len(headers))
        table.setHorizontalHeaderLabels(headers)
        table.setSortingEnabled(False)
        table.setAlternatingRowColors(True)
        table.setShowGrid(False)
        table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        table.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        table.verticalHeader().setVisible(False)
        table.verticalHeader().setDefaultSectionSize(30)
        header = table.horizontalHeader()
        header.setSectionResizeMode(QHeaderView.ResizeMode.Interactive)
        header.setHighlightSections(False)
        header.setStretchLastSection(False)
        if "Case Caption" in headers:
            header.setSectionResizeMode(
                headers.index("Case Caption"), QHeaderView.ResizeMode.Stretch
            )
        elif len(headers) >= 2:
            header.setSectionResizeMode(1, QHeaderView.ResizeMode.Stretch)
        return table

    def on_connect(self) -> None:
        """Called when Connect button is clicked. Loads filter options."""
        if self._busy:
            return
        self._load_filters()

    def _load_filters(self) -> None:
        self._busy = True
        self._connect_state = "connecting"
        self._set_busy(True)
        self._start_elapsed()
        self.progress_bar.setRange(0, 100)
        self.progress_bar.setValue(0)
        self._set_progress_state(
            "Connecting…",
            "Loading Source, Year, and County filters from supremecourt.ohio.gov…",
            dot_color="#f59e0b",
            text_color="#fbbf24",
            meta="supremecourt.ohio.gov",
        )
        self._worker = Oh2ndWorker(mode="filters", headless=True)
        self._worker.finished_result.connect(self._on_filters)
        self._worker.failed.connect(self._on_failed)
        self._worker.start()

    def _on_filters(self, res: Any) -> None:
        self._busy = False
        self._set_busy(False)
        self._stop_elapsed()
        self.progress_bar.setRange(0, 100)
        self.progress_bar.setValue(0)

        self.source.blockSignals(True)
        self.year.blockSignals(True)
        self.county.blockSignals(True)

        self.source.clear()
        self.year.clear()
        self.county.clear()

        years = _normalize_options(res.get("year_from", []))
        counties = _normalize_options(res.get("county", []))

        for o in years:
            self.year.addItem(o["label"], o["value"])

        counties.sort(key=lambda o: o["label"].lower())
        for o in counties:
            self.county.addItem(o["label"], o["value"])

        source_options = res.get("source", [])
        for o in source_options:
            self.source.addItem(o["label"], o["value"])

        fm = self.source.fontMetrics()
        max_w = max(
            (fm.horizontalAdvance(self.source.itemText(i)) for i in range(self.source.count())),
            default=180,
        )
        self.source.view().setMinimumWidth(max_w + 48)

        cfm = self.county.fontMetrics()
        c_max_w = max(
            (cfm.horizontalAdvance(self.county.itemText(i)) for i in range(self.county.count())),
            default=120,
        )
        self.county.view().setMinimumWidth(c_max_w + 48)

        self._connect_state = "connected"

        self.source.setCurrentIndex(-1)
        self.year.setCurrentIndex(-1)
        self.county.setCurrentIndex(-1)

        self.source.blockSignals(False)
        self.year.blockSignals(False)
        self.county.blockSignals(False)

        if self.on_state_changed:
            self.on_state_changed()

        self._set_progress_state(
            "Ready",
            "Filters loaded — select Sources, Year, and County, then click Load.",
            dot_color="#10b981",
            text_color="#34d399",
            meta=f"{self.county.count()} counties • {self.year.count()} years",
        )

    def _scan(self) -> None:
        if self._busy:
            return
        if self._connect_state != "connected" or not self.year.count():
            return
        if self.source.currentIndex() < 0 or self.year.currentIndex() < 0 or self.county.currentIndex() < 0:
            self._set_progress_state(
                "Missing Filters",
                "Please select Source, Year, and County before clicking Load.",
                dot_color="#f59e0b",
                text_color="#fbbf24",
                meta="Filters incomplete",
            )
            return
        self._busy = True
        self._set_busy(True)
        self._start_elapsed()
        self._start_load_spinner()

        selected_year = self.year.currentData() or self.year.currentText()
        selected_county = self.county.currentText().strip()
        self._selected_year = str(selected_year or "").strip()
        cv = self.county.currentData()
        source = self.source.currentData() or "2"

        self._set_progress_state(
            "Loading Cases…",
            f"Querying Supreme Court of Ohio for {selected_county} ({self._selected_year})…",
            dot_color="#10b981",
            text_color="#34d399",
            meta=f"{selected_county} • {self._selected_year}",
        )

        self._worker = Oh2ndWorker(
            mode="cases",
            source=source,
            year_from=selected_year,
            year_to=selected_year,
            county_value=cv,
            decided_date=None,
            headless=True,
        )
        self._worker.progress.connect(self._on_load_progress)
        self._worker.finished_result.connect(self._on_cases)
        self._worker.failed.connect(self._on_failed)
        self._worker.case_result.connect(self._on_case_result_from_ohio)
        self._worker.start()

    def _start_download(
        self, cases: list[dict[str, str]], activity_label: str = "Scan & Download"
    ) -> None:
        """Start the Oh2ndWorker download run for the given list of cases.

        ``activity_label`` names the run in Current Activity / the log
        ("Scan & Download" for the full sweep, "Re-scan" for a subset).
        All progress counters reset here, so a re-scan strictly tracks the
        re-scanned subset.
        """
        self._busy = True
        self._set_busy(True)
        self._start_elapsed()

        counties = sorted({str(c.get("county") or "").strip() for c in cases if c.get("county")})
        if len(counties) == 1:
            self._active_county_label = counties[0]
        elif len(counties) > 1:
            self._active_county_label = f"{len(counties)} Counties"
        else:
            self._active_county_label = self.county.currentText().strip() or "Ohio"

        self._dl_total = len(cases)
        self._dl_active = True
        self.progress_bar.setRange(0, 100)
        self.progress_bar.setValue(0)
        self.pill_downloaded.setText("0 BPM")
        self.pill_no_match.setText("0 No Match")
        self.pill_failed.setText("0 Failed")

        # Initialize running per-case counts for live updates.
        self._downloaded_count = 0
        self._no_match_count = 0
        self._failed_count = 0
        self._dl_processed = 0
        self._dl_doc_types = {}
        self._dl_briefs = 0
        self._dl_pleadings = 0
        self._dl_motions = 0
        self._update_bpm_tooltip()

        county_name = str(cases[0].get("county") or self._active_county_label).strip()
        output_dir = str(ohio_dir())

        self.append_log(
            f"{activity_label} started for {len(cases)} {self._active_county_label} case(s).",
            "PROCESSING",
        )
        self._set_progress_state(
            f"{activity_label}…",
            f"Opening Google Chrome for {len(cases)} {self._active_county_label} case(s). Solve any CAPTCHA if prompted.",
            dot_color="#10b981",
            text_color="#34d399",
            meta=f"0 of {len(cases)} cases done • 0%",
        )

        self._worker = Oh2ndWorker(
            mode="download",
            cases=cases,
            output_dir=output_dir,
            county=county_name,
            year=self._selected_year,
            headless=False,
            on_case_result=lambda result: self._worker.case_result.emit(result),
        )
        self._worker.progress_updated.connect(self._on_download_progress)
        self._worker.case_result.connect(self._on_case_result_from_ohio)
        self._worker.finished_result.connect(self._on_download_done)
        self._worker.failed.connect(self._on_failed)
        self._worker.finished.connect(self._on_download_worker_exited)
        self._worker.log_message.connect(self._on_download_activity)
        self._worker.start()

    def _scan_and_download(self) -> None:
        """Download BPM (Briefs, Pleadings, Motions) for rows in the docket table."""
        if self._busy:
            return

        cases: list[dict[str, str]] = []
        for row in range(self.docket_table.rowCount()):
            def _cell(col: int) -> str:
                item = self.docket_table.item(row, col)
                return item.text().strip() if item is not None else ""

            county = _cell(1)
            county_lower = county.lower()
            # Only Montgomery and Darke counties have download support.
            if "montgomery" not in county_lower and "darke" not in county_lower:
                continue
            case_no = _cell(2)
            cases.append(
                {
                    "county": county,
                    "case_no": case_no,
                    "case_caption": _cell(3),
                    "case_format": _format_case_number(case_no, county),
                }
            )

        if not cases:
            self._set_progress_state(
                "No Cases Queued",
                "Load cases for your selected county first, then click Scan & Download.",
                dot_color="#f59e0b",
                text_color="#fbbf24",
                meta="0 of 0 cases done • 0%",
            )
            return

        self._start_download(cases)

    def _selected_row_dicts(self) -> list[dict[str, str]]:
        """Return the underlying row dict for each selected matched_table row.

        Prefers the row dict stored on the table item via UserRole (set by
        ``_populate``) so the mapping never drifts after sorting, filtering,
        or live inserts; falls back to ``self._filtered_rows[row]``.
        """
        sel_model = self.matched_table.selectionModel()
        if sel_model is None:
            return []
        selected_rows = sorted({idx.row() for idx in sel_model.selectedRows()})
        dicts: list[dict[str, str]] = []
        for row in selected_rows:
            item = self.matched_table.item(row, 2)
            stored = item.data(Qt.ItemDataRole.UserRole) if item is not None else None
            if isinstance(stored, dict):
                dicts.append(stored)
            elif 0 <= row < len(self._filtered_rows):
                dicts.append(self._filtered_rows[row])
        return dicts

    def _rescan_selected(self) -> None:
        """Re-download BPM for the row(s) currently selected in Collected Court Records."""
        if self._busy:
            return

        selected = self._selected_row_dicts()
        if not selected:
            self.hint.setText("Select one or more cases in the table to re-scan.")
            QMessageBox.information(
                self,
                "No Selection",
                "Select one or more rows in Collected Court Records first.",
            )
            return

        cases: list[dict[str, str]] = []
        seen_keys: set[str] = set()
        skipped: list[str] = []
        for r in selected:
            county = str(r.get("county", "")).strip()
            case_no = str(r.get("case_no", "")).strip()
            if not case_no:
                continue
            key = _normalize_docket_key(case_no)
            if key in seen_keys:
                continue  # duplicate selection of the same docket
            seen_keys.add(key)
            county_lower = county.lower()
            # Only Montgomery and Darke counties have download support.
            if "montgomery" not in county_lower and "darke" not in county_lower:
                skipped.append(f"{case_no} ({county or 'unknown county'})")
                continue
            cases.append(
                {
                    "county": county,
                    "case_no": case_no,
                    "case_caption": str(r.get("case_caption", "")).strip(),
                    "case_format": _format_case_number(case_no, county),
                }
            )

        if skipped:
            self.append_log(
                f"Re-scan skipped {len(skipped)} unsupported-county case(s): "
                + ", ".join(skipped),
                "WARNING",
            )

        if not cases:
            detail = (
                f"Skipped {len(skipped)} unsupported-county case(s) — nothing left to re-scan."
                if skipped
                else "Selected row(s) have no valid case number."
            )
            self.hint.setText(detail)
            self._set_progress_state(
                "No Downloadable Cases Selected",
                detail,
                dot_color="#f59e0b",
                text_color="#fbbf24",
            )
            self._update_rescan_selected_btn()
            return

        self.hint.setText(
            f"Re-scanning {len(cases)} selected case(s)..."
            + (f" Skipped {len(skipped)} unsupported-county case(s)." if skipped else "")
        )
        self._start_download(
            cases, activity_label=f"Re-scanning {len(cases)} selected case(s)"
        )

    def _on_download_activity(self, msg: str, status: str = "INFO") -> None:
        """Show the current case/action in Current Activity and mirror to Developer Scan Log."""
        if not self._dl_active:
            return
        text = str(msg or "").strip()
        if not text:
            return
        self.append_log(text, status)
        self._set_activity_text(text)

    def _on_download_worker_exited(self) -> None:
        """Finalize the progress card when the download worker thread exits."""
        if not self._dl_active:
            return
        self._dl_active = False
        self._busy = False
        self._set_busy(False)
        self._stop_elapsed()
        label = getattr(self, "_active_county_label", "") or self.county.currentText().strip() or "Ohio"
        total_cases = getattr(self, "_dl_total", 0)
        pct = int(round((self._dl_processed / total_cases) * 100)) if total_cases else 0
        self.append_log(
            f"Stopped {label} collection — {self._dl_processed}/{total_cases} cases processed.",
            "WARNING",
        )
        self._set_progress_state(
            f"Stopped ({pct}%)" if total_cases else "Stopped",
            f"Stopped {label} collection — partial results preserved.",
            dot_color="#f59e0b",
            text_color="#fbbf24",
            meta=(
                f"{self._dl_processed} of {total_cases} cases done • {pct}%"
                if total_cases
                else None
            ),
        )

    def _on_download_progress(self, value: int, total: int) -> None:
        if not self._dl_active:
            return
        pct = max(0, min(100, int(value)))
        self.progress_bar.setRange(0, 100)
        self.progress_bar.setValue(pct)

    def _on_download_done(self, res: Any) -> None:
        self._busy = False
        self._set_busy(False)
        self._stop_elapsed()
        res = res or {}
        n_dl = len(res.get("downloaded", []))
        n_nm = len(res.get("skipped", []))
        n_fail = len(res.get("failed", []))
        total = getattr(self, "_dl_total", n_dl + n_nm + n_fail)
        label = getattr(self, "_active_county_label", "") or self.county.currentText().strip() or "Ohio"
        self.progress_bar.setValue(100)
        self.pill_downloaded.setText(f"{n_dl} BPM")
        self.pill_no_match.setText(f"{n_nm} No Match")
        self.pill_failed.setText(f"{n_fail} Failed")
        self._dl_active = False
        self.append_log(
            f"Finished {label} BPM collection — {n_dl} BPM saved, {n_nm} no match, {n_fail} failed.",
            "SUCCESS",
        )
        self._set_progress_state(
            "Completed (100%)",
            f"Done. {total} case(s) checked — {n_dl} BPM saved, {n_nm} no match, {n_fail} failed.",
            dot_color="#10b981",
            text_color="#34d399",
            meta=f"{total} of {total} cases done • 100%",
        )
        self._update_bpm_tooltip()
        self._downloaded_count = 0
        self._no_match_count = 0
        self._failed_count = 0
        self._dl_processed = 0
        self._dl_doc_types = {}

    def _stop(self) -> None:
        if self._worker is not None and self._worker.isRunning():
            self._worker.requestInterruption()
            self._worker.request_stop()
            self.append_log("Stop requested — finishing current Ohio case…", "PROCESSING")
            self._set_progress_state(
                "Stopping…",
                "Stopping after the current Ohio case finishes…",
                dot_color="#f59e0b",
                text_color="#fbbf24",
            )

    def _on_cases(self, res: Any) -> None:
        self._busy = False
        self._set_busy(False)
        self._stop_elapsed()
        self._stop_load_spinner()

        loaded_rows = list(res or [])
        self._populate_docket_preview(loaded_rows)
        self.progress_bar.setValue(0)

        county = self.county.currentText().strip() or "Selected County"
        self._set_progress_state(
            "Idle",
            f"Loaded {len(loaded_rows)} case(s) for {county} ({self._selected_year}). Click Scan & Download to collect BPM.",
            dot_color="#10b981",
            text_color="#34d399",
            meta=f"0 of {len(loaded_rows)} cases done • 0%",
        )

    def _append_matched_row(self, row_dict: dict[str, str]) -> None:
        if "date_collected" not in row_dict:
            row_dict["date_collected"] = datetime.now().strftime("%Y-%m-%d")
        self._rows.append(row_dict)

    def _append_matched_rows(self, row_dicts: list[dict[str, str]]) -> None:
        for rd in row_dicts:
            self._append_matched_row(rd)

    def _apply_search(self, query: str) -> None:
        q = query.strip().lower()
        if not q:
            self._filtered_rows = list(self._rows)
        else:
            self._filtered_rows = [
                r
                for r in self._rows
                if q in r.get("case_no", "").lower()
                or q in r.get("case_caption", "").lower()
                or q in r.get("county", "").lower()
                or q in r.get("posted_date", "").lower()
            ]
        self._populate_matched_table()

    def _populate_matched_table(self) -> None:
        """Rebuild ``matched_table`` from ``_filtered_rows``, preserving the
        user's row selection (matched by normalized docket) across the rebuild.

        ``_populate`` clears the table (and its selection); re-applying the
        prior selection keeps Re-scan Selected targets and scrolling coherent
        when rows update in place during a run.
        """
        sel_model = self.matched_table.selectionModel()
        selected_dockets: set[str] = set()
        if sel_model is not None:
            for idx in sel_model.selectedRows():
                item = self.matched_table.item(idx.row(), 2)
                if item is None:
                    continue
                # Prefer the RAW case_no from the stored row dict: the cell
                # text is the county-formatted variant (e.g. "CA19264") and
                # would not compare equal to the raw docket in _rows.
                stored = item.data(Qt.ItemDataRole.UserRole)
                if isinstance(stored, dict) and str(stored.get("case_no", "")).strip():
                    selected_dockets.add(_normalize_docket_key(stored["case_no"]))
                else:
                    selected_dockets.add(_normalize_docket_key(item.text()))

        self._populate(self.matched_table, self._filtered_rows)

        if selected_dockets:
            for row, r in enumerate(self._filtered_rows):
                if _normalize_docket_key(r.get("case_no", "")) in selected_dockets:
                    self.matched_table.selectRow(row)

    def _populate_docket_preview(self, rows: list[dict[str, str]]) -> None:
        self.docket_table.setRowCount(0)
        for idx, r in enumerate(rows, start=1):
            row = self.docket_table.rowCount()
            self.docket_table.insertRow(row)

            num_item = QTableWidgetItem(str(idx))
            num_item.setTextAlignment(Qt.AlignmentFlag.AlignCenter)

            self.docket_table.setItem(row, 0, num_item)
            self.docket_table.setItem(row, 1, QTableWidgetItem(r.get("county", "")))
            self.docket_table.setItem(row, 2, QTableWidgetItem(r.get("case_no", "")))
            self.docket_table.setItem(row, 3, QTableWidgetItem(r.get("case_caption", "")))
            self.docket_table.setItem(row, 4, QTableWidgetItem(r.get("posted_date", "")))

    def _populate(self, table: QTableWidget, rows: list[dict[str, str]]) -> None:
        table.setRowCount(0)
        for idx, r in enumerate(rows, start=1):
            row = table.rowCount()
            table.insertRow(row)

            num_item = QTableWidgetItem(str(idx))
            num_item.setTextAlignment(Qt.AlignmentFlag.AlignCenter)

            county = r.get("county", "")
            raw_case_no = r.get("case_no", "")
            search_case_no = r.get("search_case_no", "") \
                or _format_case_number(raw_case_no, county)

            docs_count = str(len(r.get("downloaded_docs", []) or []))
            docs_item = QTableWidgetItem(docs_count)
            docs_item.setTextAlignment(Qt.AlignmentFlag.AlignCenter)

            case_item = QTableWidgetItem(search_case_no)
            # Store the underlying row dict so row->case mapping survives
            # sorting / filtering / live inserts (read back via UserRole).
            case_item.setData(Qt.ItemDataRole.UserRole, r)

            table.setItem(row, 0, num_item)
            table.setItem(row, 1, QTableWidgetItem(county))
            table.setItem(row, 2, case_item)
            table.setItem(row, 3, QTableWidgetItem(r.get("case_caption", "")))
            table.setItem(row, 4, QTableWidgetItem(r.get("posted_date", "")))
            table.setItem(row, 5, docs_item)

        if table is self.matched_table:
            self._update_rescan_selected_btn()

    def _on_select(self) -> None:
        self._update_rescan_selected_btn()
        selected_rows = sorted(
            {idx.row() for idx in self.matched_table.selectionModel().selectedRows()}
        )
        if not selected_rows:
            self.hint.setText("Select a case to view full caption and opinion PDF URL.")
            return
        row = selected_rows[-1]
        if row < 0 or row >= len(self._filtered_rows):
            return
        r = self._filtered_rows[row]
        docs = r.get("downloaded_docs") or []

        if docs:
            county = str(r.get("county", "") or "").strip()
            year = str(self._selected_year or "").strip()
            base_dir = ohio_dir() / f"{county} {year}".strip()

            links: list[str] = []
            for d in docs:
                p = Path(str(d))
                if not p.is_absolute():
                    p = base_dir / p

                name = p.stem
                parts = name.split("_", 2)
                doc_part = parts[2] if len(parts) >= 3 else name
                doc_title = re.sub(r"(?<=[a-z])(?=[A-Z])", " ", doc_part).strip() or name

                file_url = QUrl.fromLocalFile(str(p.resolve())).toString()
                links.append(
                    f'<a href="{file_url}" style="color: #34d399; text-decoration: none;">'
                    f'{doc_title}</a>'
                )
            docs_html = ", ".join(links)
        else:
            # No documents: show the case's actual outcome. A missing case
            # must read "No Records Found" — never "No BPM Documents Found".
            msg = str(r.get("message", "") or "").strip()
            if not msg and str(r.get("status", "") or "").strip() in (
                "no_match", "no_records",
            ):
                msg = "No Records Found"
            docs_html = msg or "No BPM Documents Found"

        self.hint.setText(
            f"{r.get('case_no', '')}  ·  {r.get('case_caption', '')}  "
            f"({r.get('county', '')})  —  {docs_html}"
        )

    def _copy_case_no(self) -> None:
        # Get all selected rows in table order (MultiSelection mode).
        selected = self.matched_table.selectionModel().selectedRows()
        if not selected:
            return
        # Map row indices to _filtered_rows, sorted by row index to preserve table order.
        rows = [self._filtered_rows[idx.row()] for idx in sorted(selected, key=lambda x: x.row())]
        # Use case_search (exact search format) when available, else search_case_no, else case_no.
        parts = []
        for r in rows:
            case_num = r.get("case_search") or r.get("search_case_no") or r.get("case_no", "")
            if case_num:
                parts.append(case_num)
        QApplication.clipboard().setText("\n".join(parts))

    def _open_selected_pdf(self) -> None:
        row = self.matched_table.currentRow()
        if row < 0 or row >= len(self._filtered_rows):
            return
        url = self._filtered_rows[row].get("opinion_url", "").strip()
        if url:
            QDesktopServices.openUrl(QUrl(url))

    def _on_load_progress(self, info: dict[str, Any]) -> None:
        retrieved = int(info.get("retrieved", 0) or 0)
        total = info.get("total")
        self._load_retrieved_rows = retrieved
        if total is not None and int(total) >= retrieved:
            self._load_total_rows = int(total)
            self._load_remaining_rows = int(total) - retrieved
            pct = int(round((retrieved / max(int(total), 1)) * 100))
            self.progress_bar.setRange(0, 100)
            self.progress_bar.setValue(pct)
            self.progress_meta_label.setText(f"{retrieved} of {total} cases • {pct}%")
        else:
            self._load_total_rows = None
            self._load_remaining_rows = None
            self.progress_meta_label.setText(f"{retrieved} cases loaded")

    def _start_load_spinner(self) -> None:
        if self._load_spinner_timer.isActive():
            return
        self._load_spinner_start_time = time.monotonic()
        self._load_spinner_idx = 0
        self._load_remaining_rows = None
        self._load_retrieved_rows = 0
        self._load_total_rows = None
        self.load_btn.setFixedSize(56, 34)
        self.load_btn.setEnabled(False)
        self._update_load_spinner()
        self._load_spinner_timer.start(100)

    def _stop_load_spinner(self) -> None:
        if self._load_spinner_timer.isActive():
            self._load_spinner_timer.stop()
        self._load_spinner_start_time = None
        self._load_remaining_rows = 0
        self.load_btn.setText("✓ Done")
        self.load_btn.setStyleSheet(
            "QPushButton { background-color: #10b981; color: #052e16; "
            "border: 1px solid #6ee7b7; border-radius: 6px; padding: 0px; "
            "font-weight: 700; font-size: 12px; }"
        )
        self.load_btn.setToolTip(f"Loaded {self._load_retrieved_rows} rows")
        QTimer.singleShot(700, self._reset_load_button)

    def _reset_load_button(self) -> None:
        self.load_btn.setEnabled(True)
        self.load_btn.setText("Load")
        self.load_btn.setStyleSheet("padding: 0px;")
        self.load_btn.setToolTip("Load cases for selected Source, Year, and County")

    def _update_load_spinner(self) -> None:
        if self._load_spinner_start_time is None:
            return
        elapsed = time.monotonic() - self._load_spinner_start_time
        char = self._load_spinner_chars[self._load_spinner_idx]
        self._load_spinner_idx = (self._load_spinner_idx + 1) % len(self._load_spinner_chars)

        self.load_btn.setText(char)
        self.load_btn.setToolTip(
            f"Fetching from supremecourt.ohio.gov... · {elapsed:.1f}s elapsed"
        )
        pulse_on = (self._load_spinner_idx // 5) % 2 == 0
        border = "#6ee7b7" if pulse_on else "#10b981"
        bg = "#065f46" if pulse_on else "#0f2e24"
        self.load_btn.setStyleSheet(
            f"QPushButton {{ background-color: {bg}; color: #d1fae5; "
            f"border: 1px solid {border}; border-radius: 6px; "
            f"padding: 0px; font-weight: 600; font-size: 13px; }}"
        )

    def _on_failed(self, msg: str) -> None:
        was_download = self._dl_active
        self._dl_active = False
        self._busy = False
        self._set_busy(False)
        self._stop_elapsed()
        if self._load_spinner_timer.isActive():
            self._load_spinner_timer.stop()
        self._load_spinner_start_time = None
        self.load_btn.setText("! Retry")
        self.load_btn.setStyleSheet(
            "QPushButton { background-color: rgba(239, 68, 68, 0.22); color: #fecaca; "
            "border: 1px solid rgba(239, 68, 68, 0.65); border-radius: 6px; "
            "padding: 0px; font-weight: 600; font-size: 11px; }"
        )
        self.load_btn.setToolTip(f"Load failed: {msg}")
        QTimer.singleShot(1200, self._reset_load_button)
        self.progress_bar.setRange(0, 100)
        if not was_download:
            self.progress_bar.setValue(0)
        total_cases = getattr(self, "_dl_total", 0)
        pct = int(round((self._dl_processed / total_cases) * 100)) if total_cases else 0
        self.append_log(f"ERROR: {msg}", "ERROR")
        self._set_progress_state(
            "Error",
            msg,
            dot_color="#ef4444",
            text_color="#f87171",
            meta=(
                f"{self._dl_processed} of {total_cases} cases done • {pct}%"
                if was_download and total_cases
                else "Action failed"
            ),
        )
        self._connect_state = "failed"
        if self.on_state_changed is not None:
            self.on_state_changed()

    def _has_rescan_selected_targets(self) -> bool:
        if self.matched_table.rowCount() <= 0 or not self._filtered_rows:
            return False
        sel_model = self.matched_table.selectionModel()
        if sel_model is None:
            return False
        return any(
            0 <= idx.row() < len(self._filtered_rows)
            for idx in sel_model.selectedRows()
        )

    def _update_rescan_selected_btn(self) -> None:
        if not hasattr(self, "rescan_selected_btn"):
            return
        self.rescan_selected_btn.setEnabled(
            not self._busy and self._has_rescan_selected_targets()
        )

    def _set_busy(self, busy: bool) -> None:
        self._busy = busy
        self.scan_btn.setEnabled(not busy)
        self.stop_btn.setEnabled(busy)
        self._update_rescan_selected_btn()

    def is_busy(self) -> bool:
        return self._busy

    def connection_state(self) -> str:
        return self._connect_state

    def is_active_panel(self) -> bool:
        return getattr(self, "_is_active", False)

    def set_active(self, active: bool) -> None:
        self._is_active = active

    def update_config(self, new_config: dict[str, Any]) -> None:
        self.config = new_config

    def _stop_worker_now(self) -> None:
        """Stop any running worker safely (interrupt + cooperative stop + wait)."""
        if self._worker is not None and self._worker.isRunning():
            self._worker.requestInterruption()
            self._worker.request_stop()
            self._worker.wait(3000)

    def clear_connection(self) -> None:
        """Full panel reset for "Clear & Reset All → Reset browser profile
        and connection".

        Stops any running worker, clears connection/filters/progress state,
        and returns the panel to a clean Idle ready for a fresh Connect.
        Collected table rows and downloaded files are NOT touched — those
        have their own checkboxes in the dialog.
        """
        # 1. Stop any running worker (filters, cases, or download run).
        self._stop_worker_now()

        # 2. Reset run / connection state.
        self._dl_active = False
        self._busy = False
        self._set_busy(False)
        self._stop_elapsed()
        self._connect_state = "idle"
        self._selected_year = ""

        # 3. Reset the Load button spinner.
        if self._load_spinner_timer.isActive():
            self._load_spinner_timer.stop()
        self._load_spinner_start_time = None
        self._reset_load_button()

        # 4. Clear filter combos (signals blocked so nothing re-triggers).
        for combo in (self.source, self.year, self.county):
            combo.blockSignals(True)
            combo.clear()
            combo.setCurrentIndex(-1)
            combo.blockSignals(False)

        # 5. Reset progress bar, pills, internal counters, BPM tooltip.
        self.progress_bar.setRange(0, 100)
        self.progress_bar.setValue(0)
        self.pill_downloaded.setText("0 BPM")
        self.pill_no_match.setText("0 No Match")
        self.pill_failed.setText("0 Failed")
        self.pill_elapsed.setText("0m 0s")
        self._downloaded_count = 0
        self._no_match_count = 0
        self._failed_count = 0
        self._dl_processed = 0
        self._dl_total = 0
        self._dl_doc_types = {}
        self._dl_briefs = 0
        self._dl_pleadings = 0
        self._dl_motions = 0
        self._update_bpm_tooltip()

        # 6. Idle status + developer log.
        self._set_progress_state(
            "Idle",
            "Connection and profile cleared. Click Connect to reload filters.",
            dot_color="#64748b",
            text_color="#94a3b8",
        )
        self.append_log(
            "Browser profile and connection cleared — panel reset to Idle.",
            "INFO",
        )

        if self.on_state_changed is not None:
            self.on_state_changed()

    def disconnect(self) -> None:
        """Lightweight detach (court switch, reset loop).

        Stops any running worker and guarantees ``_connect_state`` never
        stays stuck on "connected"/"connecting". Filters and collected rows
        are preserved — the full wipe lives in ``clear_connection()``, which
        "Clear & Reset All" calls right after this.
        """
        self._stop_worker_now()
        self._dl_active = False
        self._busy = False
        self._set_busy(False)
        self._stop_elapsed()
        if self._connect_state in ("connected", "connecting"):
            self._connect_state = "idle"
        if self.on_state_changed is not None:
            self.on_state_changed()

    def close_month_browser(self) -> bool:
        return True

    def open_output_folder(self) -> None:
        out_dir = manual_collect_dir()
        out_dir.mkdir(parents=True, exist_ok=True)
        QDesktopServices.openUrl(QUrl.fromLocalFile(str(out_dir)))

    def _export_to_excel(self) -> None:
        if not self._rows:
            self.hint.setText("No scanned cases to export.")
            QMessageBox.information(self, "No Cases", "There are no scanned cases to export yet.")
            return

        out_dir = manual_collect_dir()
        today_str = datetime.now().strftime("%m-%d-%Y")
        county = (self._rows[0].get("county") or "").strip()
        county = county.replace(" ", "_") if county else "Unknown"
        year = self._selected_year or "Unknown"
        default_name = f"OHCOA_{county}_{year}_{today_str}.xlsx"
        file_path, _ = QFileDialog.getSaveFileName(
            self,
            "Export to Excel",
            str(out_dir / default_name),
            "Excel Workbook (*.xlsx)",
        )
        if not file_path:
            return

        wb = openpyxl.Workbook()
        ws = wb.active
        ws.title = "Collected Cases"

        headers = ["County", "Docket", "Case Search", "Date Filed", "Case Name",
                   "No. of Docs Collected", "Date Collected"]
        header_fill = openpyxl.styles.PatternFill(start_color="1E293B", end_color="1E293B", fill_type="solid")
        header_font = openpyxl.styles.Font(color="FFFFFF", bold=True, name="Segoe UI")
        alt_fill = openpyxl.styles.PatternFill(start_color="F8FAFC", end_color="F8FAFC", fill_type="solid")
        border = openpyxl.styles.Border(
            left=openpyxl.styles.Side(style="thin", color="CBD5E1"),
            right=openpyxl.styles.Side(style="thin", color="CBD5E1"),
            top=openpyxl.styles.Side(style="thin", color="CBD5E1"),
            bottom=openpyxl.styles.Side(style="thin", color="CBD5E1"),
        )
        center_align = openpyxl.styles.Alignment(horizontal="center", vertical="center", wrap_text=False)
        left_align = openpyxl.styles.Alignment(horizontal="left", vertical="center", wrap_text=True)
        int_align = openpyxl.styles.Alignment(horizontal="center", vertical="center")
        date_align = openpyxl.styles.Alignment(horizontal="center", vertical="center")

        for col_idx, header in enumerate(headers, start=1):
            cell = ws.cell(row=1, column=col_idx, value=header)
            cell.fill = header_fill
            cell.font = header_font
            cell.alignment = center_align
            cell.border = border
        ws.freeze_panes = "A2"
        ws.auto_filter.ref = f"A1:{openpyxl.utils.get_column_letter(len(headers))}1"

        for row_idx, row_dict in enumerate(self._rows, start=2):
            county = row_dict.get("county", "")
            county_cell = ws.cell(row=row_idx, column=1, value=county)
            county_cell.alignment = left_align
            county_cell.border = border

            docket = row_dict.get("case_no", "")
            docket_cell = ws.cell(row=row_idx, column=2, value=docket)
            docket_cell.alignment = center_align
            docket_cell.border = border

            search_case_no = row_dict.get("search_case_no", "")
            search_cell = ws.cell(row=row_idx, column=3, value=search_case_no)
            search_cell.alignment = center_align
            search_cell.border = border

            date_filed = row_dict.get("posted_date", "")
            date_filed_cell = ws.cell(row=row_idx, column=4, value=date_filed)
            date_filed_cell.alignment = center_align
            date_filed_cell.border = border

            case_name = row_dict.get("case_caption", "")
            case_name_cell = ws.cell(row=row_idx, column=5, value=case_name)
            case_name_cell.font = openpyxl.styles.Font(name="Segoe UI")
            case_name_cell.alignment = openpyxl.styles.Alignment(
                horizontal="left", vertical="center", wrap_text=True
            )
            case_name_cell.border = border

            downloaded_docs = row_dict.get("downloaded_docs", [])
            no_docs = len(downloaded_docs) if downloaded_docs else 0
            no_docs_cell = ws.cell(row=row_idx, column=6, value=no_docs)
            no_docs_cell.alignment = int_align
            no_docs_cell.border = border

            date_collected = row_dict.get("date_collected", "")
            if date_collected:
                try:
                    parsed = datetime.strptime(str(date_collected), "%Y-%m-%d")
                    date_collected_str = parsed.strftime("%m/%d/%Y")
                except Exception:
                    date_collected_str = str(date_collected)
            else:
                date_collected_str = ""
            date_collected_cell = ws.cell(row=row_idx, column=7, value=date_collected_str)
            date_collected_cell.alignment = date_align
            date_collected_cell.number_format = "mm/dd/yyyy"
            date_collected_cell.border = border

        for row_idx in range(2, ws.max_row + 1):
            if row_idx % 2 == 0:
                for col in range(1, len(headers) + 1):
                    ws.cell(row=row_idx, column=col).fill = alt_fill

        ws.row_dimensions[1].height = 26
        col_widths = [16, 14, 14, 38, 38, 16, 16]
        for col_idx, width in enumerate(col_widths, start=1):
            ws.column_dimensions[openpyxl.utils.get_column_letter(col_idx)].width = width

        last_data_row = ws.max_row
        total_row = last_data_row + 1
        ws.cell(row=total_row, column=1, value="TOTAL")
        total_cell = ws.cell(row=total_row, column=6)
        total_cell.value = f"=SUM(F2:F{last_data_row})"
        total_cell.font = openpyxl.styles.Font(bold=True)
        total_cell.alignment = int_align

        ws.views.sheetView[0].showGridLines = False
        wb.save(file_path)
        self.hint.setText(f"Exported {ws.max_row - 1} cases to {Path(file_path).name}")

    def append_log(self, text: str, status: str = "INFO") -> None:
        """Append to the backing QPlainTextEdit and live modal dialog (matches NY)."""
        spacer = "" if self.scan_log.document().isEmpty() else "\n"
        self.scan_log.appendPlainText(
            f"{spacer}[{status.upper()}]\n{text}\n{self.LOG_SEPARATOR}"
        )
        sb = self.scan_log.verticalScrollBar()
        sb.setValue(sb.maximum())
        if self._expanded_log_dialog is not None and self._expanded_log_dialog.isVisible():
            self._expanded_log_dialog.set_log_text(self.scan_log.toPlainText())
        if self.on_status is not None:
            try:
                self.on_status(text)
            except Exception:
                pass

    def _mark_docket_row_done(self, docket: str, docs_count: int) -> None:
        if not docket:
            return
        docket_norm = docket.strip().upper()
        for r in range(self.docket_table.rowCount()):
            case_item = self.docket_table.item(r, 2)
            county_item = self.docket_table.item(r, 1)
            if not case_item:
                continue

            raw_case = case_item.text().strip()
            county = county_item.text().strip() if county_item else ""
            formatted_case = _format_case_number(raw_case, county)

            if docket_norm not in (raw_case.upper(), formatted_case.upper()):
                continue

            if docs_count > 0:
                bg = QColor(16, 185, 129, 38)
                fg = QColor("#6ee7b7")
            else:
                bg = QColor(51, 65, 85, 70)
                fg = QColor("#94a3b8")

            for c in range(self.docket_table.columnCount()):
                item = self.docket_table.item(r, c)
                if item:
                    item.setBackground(bg)
                    item.setForeground(fg)

            self.docket_table.scrollToItem(case_item)
            break

    @staticmethod
    def _classify_bpm_doc(filename: str) -> str:
        stem = str(filename or "").strip()
        name = stem.rsplit("/", 1)[-1].rsplit("\\", 1)[-1]
        if name.lower().endswith(".pdf"):
            name = name[:-4]
        parts = name.split("_", 2)
        label = parts[2] if len(parts) >= 3 else name
        low = label.lower()
        if "brief" in low:
            return "Briefs"
        if "petition" in low or "pleading" in low:
            return "Pleadings"
        if (
            "motion" in low
            or "application" in low
            or "memorandum" in low
            or low.startswith("response")
        ):
            return "Motions"
        return "Briefs"

    def _update_bpm_tooltip(self) -> None:
        self.pill_downloaded.setToolTip(
            f"{self._dl_briefs} Briefs   "
            f"{self._dl_pleadings} Pleadings   "
            f"{self._dl_motions} Motions"
        )

    def _recount_bpm_breakdown(self) -> None:
        self._dl_briefs = sum(b for b, _p, _m in self._dl_doc_types.values())
        self._dl_pleadings = sum(p for _b, p, _m in self._dl_doc_types.values())
        self._dl_motions = sum(m for _b, _p, m in self._dl_doc_types.values())
        self._update_bpm_tooltip()

    def _on_case_result_from_ohio(self, result: dict[str, Any]) -> None:
        docket = str(result.get("docket", "") or "").strip()
        county = str(result.get("county", "") or "").strip()
        case_name = str(result.get("case_name", "") or "").strip()
        file_date = str(result.get("file_date", "") or "").strip()
        downloaded_docs = list(result.get("downloaded_docs") or [])
        status = str(result.get("status", "") or "").strip()
        # Prefer the county downloader's formatted search number (e.g. Darke
        # CourtVIEW "02CA01578") when it emits one; otherwise format here.
        search_case_no = str(result.get("formatted_case_no", "") or "").strip() \
            or str(result.get("case_search", "") or "").strip() \
            or _format_case_number(docket, county)
        # Store the exact search-formatted case number for Copy Case #.
        case_search = str(result.get("case_search", "") or "").strip()

        if self._dl_active:
            docs_n = len(downloaded_docs)
            self._dl_processed += 1
            if status == "downloaded" and docs_n > 0:
                self._downloaded_count += docs_n
                breakdown = {"Briefs": 0, "Pleadings": 0, "Motions": 0}
                for doc_name in downloaded_docs:
                    category = self._classify_bpm_doc(str(doc_name))
                    breakdown[category] = breakdown.get(category, 0) + 1
                self._dl_doc_types[docket or f"__row{len(self._rows)}"] = (
                    breakdown["Briefs"],
                    breakdown["Pleadings"],
                    breakdown["Motions"],
                )
                self._recount_bpm_breakdown()
            elif status == "failed":
                self._failed_count += 1
            else:
                self._no_match_count += 1

            self.pill_downloaded.setText(f"{self._downloaded_count} BPM")
            self.pill_no_match.setText(f"{self._no_match_count} No Match")
            self.pill_failed.setText(f"{self._failed_count} Failed")

            total_cases = getattr(self, "_dl_total", 0)
            pct = int(round((self._dl_processed / total_cases) * 100)) if total_cases else 0
            self.progress_meta_label.setText(
                f"{self._dl_processed} of {total_cases} cases done • {pct}%"
                if total_cases
                else f"{self._dl_processed} cases done"
            )

        row_dict = {
            "county": county,
            "case_no": docket,
            "case_caption": case_name,
            "posted_date": file_date,
            "downloaded_docs": downloaded_docs,
            "date_collected": datetime.now().strftime("%Y-%m-%d"),
            "search_case_no": search_case_no,
            "case_search": case_search,
            # Per-case outcome from the downloader, so the hint banner can
            # show the right label ("No Records Found" vs "No BPM Documents
            # Found") instead of always saying the latter.
            "status": status,
            "message": str(result.get("message", "") or "").strip(),
        }
        # Update the collected-row for this docket in place (never append a
        # duplicate); docket identity is compared normalized so formatting
        # differences (e.g. "CA123" vs "2002 CA 123") still match.
        docket_key = _normalize_docket_key(docket)
        updated_existing = False
        if docket_key:
            for i, existing in enumerate(self._rows):
                if _normalize_docket_key(existing.get("case_no", "")) == docket_key:
                    self._rows[i] = row_dict
                    updated_existing = True
                    break
        if not updated_existing:
            self._rows.append(row_dict)

        self._mark_docket_row_done(docket, len(downloaded_docs))

        # Rebuild the table honoring the ACTIVE search filter (not
        # list(self._rows)), so an in-progress search is never wiped and the
        # row count always matches _filtered_rows; selection is preserved by
        # docket so Re-scan Selected targets stay coherent mid-run.
        self._apply_search(self.search_box.text())
        self.matched_table.viewport().update()
        self._update_rescan_selected_btn()