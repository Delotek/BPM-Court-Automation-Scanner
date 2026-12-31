from __future__ import annotations

import re
import time
from pathlib import Path
from typing import Any

from bpm_court_autoscan import manual_collect_dir, ohio_dir

from PySide6.QtCore import Qt, QUrl, QTimer
from PySide6.QtGui import QColor, QDesktopServices
from PySide6.QtWidgets import (
    QAbstractItemView,
    QApplication,
    QComboBox,
    QFileDialog,
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QLineEdit,
    QMessageBox,
    QProgressBar,
    QPushButton,
    QSplitter,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)
import openpyxl
from datetime import datetime

from bpm_court_autoscan.courts.Ohio.worker import Oh2ndWorker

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

QLabel#SummaryStrip {
    color: #cbd5e1;
    font-weight: 600;
    font-size: 12px;
}

QLabel#ProgressMeta {
    color: #94a3b8;
    font-size: 11px;
}

QProgressBar {
    background-color: #1e293b;
    border: none;
    border-radius: 6px;
    text-align: center;
    color: #f8fafc;
    font-size: 10px;
    font-weight: 600;
}

QProgressBar::chunk {
    background-color: #10b981;
    border-radius: 6px;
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

    # Take the first case number if multiple are listed (e.g., "01CA31; 01CA32" or "02CA6 & 02CA7")
    first = re.split(r"[;&,]", raw)[0].strip()
    c = (county or "").strip().lower()

    # Montgomery County: only prefix bare numbers (e.g., "30710" -> "CA30710").
    # Leave already-formatted values (e.g., "2002-CA-11", "2000-CV-1598") as-is.
    if "montgomery" in c:
        if first.isdigit():
            return f"CA{int(first)}"
        return raw

    # Match optional year (2 or 4 digits) + optional separator + CA + optional separator + number
    m = re.match(
        r"^(?:(\d{2,4})\s*[-\s]?)?(?:CA|C\.A\.)\s*[-\s]?(\d+)$",
        first,
        re.IGNORECASE,
    )
    if not m:
        return raw  # Leave untouched if it doesn't match a standard CA pattern

    raw_year, raw_num = m.group(1), m.group(2)
    num_int = int(raw_num)

    # Normalize year to 2-digit and 4-digit forms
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


class Oh2ndCollectPanel(QWidget):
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
        self._selected_year: str = ""
        self._rows: list[dict[str, str]] = []
        self._filtered_rows: list[dict[str, str]] = []
        # Connection state reported to the main window via on_state_changed().
        self._connect_state = "idle"  # idle | connecting | connected | failed
        # Load button spinner & exact remaining-rows countdown state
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

        pill = QLabel("1. Search Filters & Opinions (Supreme Court of Ohio)")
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

        # No currentIndexChanged connections for source/year/county — fetch only on Load button click.

        # Small Load button to the right of County: fetches cases for the
        # currently selected Sources/Year/County.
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

        filter_grid.setColumnStretch(0, 1)  # Sources
        filter_grid.setColumnStretch(1, 0)  # Year stays snug
        filter_grid.setColumnStretch(2, 0)  # County stays snug
        filter_grid.setColumnStretch(3, 0)  # Load button stays snug
        left_layout.addLayout(filter_grid)

        btn_row = QHBoxLayout()
        btn_row.setSpacing(8)
        self.scan_btn = QPushButton("Scan && Download")
        self.scan_btn.setObjectName("PrimaryButton")
        self.scan_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.scan_btn.setToolTip(
            "Download Montgomery County briefs via Google Chrome "
            "(solve any CAPTCHA in the browser window)"
        )
        self.scan_btn.clicked.connect(self._scan_and_download)

        self.stop_btn = QPushButton("Stop")
        self.stop_btn.setObjectName("DangerButton")
        self.stop_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.stop_btn.setEnabled(False)
        self.stop_btn.clicked.connect(self._stop)

        self.rescan_btn = QPushButton("Re-scan")
        self.rescan_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.rescan_btn.clicked.connect(self._scan)

        for b in (self.scan_btn, self.stop_btn, self.rescan_btn):
            btn_row.addWidget(b)
        left_layout.addLayout(btn_row)

        progress_card = QFrame()
        progress_card.setObjectName("LogCard")
        progress_layout = QVBoxLayout(progress_card)
        progress_layout.setContentsMargins(12, 10, 12, 10)
        progress_layout.setSpacing(6)

        self.summary_strip = QLabel("Connect to load filters")
        self.summary_strip.setObjectName("SummaryStrip")
        progress_layout.addWidget(self.summary_strip)

        self.progress_bar = QProgressBar()
        self.progress_bar.setRange(0, 100)
        self.progress_bar.setValue(0)
        self.progress_bar.setTextVisible(True)
        self.progress_bar.setFixedHeight(18)
        progress_layout.addWidget(self.progress_bar)

        self.progress_label = QLabel("Scan Progress: idle")
        self.progress_label.setObjectName("ProgressMeta")
        progress_layout.addWidget(self.progress_label)
        left_layout.addWidget(progress_card)

        self.docket_table = self._build_table(
            ["#", "County", "Case No.", "Case Caption", "Posted"]
        )
        self.docket_table.setColumnWidth(0, 52)
        left_layout.addWidget(self.docket_table, 1)

        # ── RIGHT PANEL: Collected Court Records ───────────────────────
        right = QFrame()
        right.setObjectName("PanelFrame")
        right_layout = QVBoxLayout(right)
        right_layout.setContentsMargins(14, 14, 14, 14)
        right_layout.setSpacing(10)

        right_pill = QLabel("2. Collected Court Records & Opinions")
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

        self.export_excel_btn = QPushButton("Export to Excel")
        self.export_excel_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.export_excel_btn.clicked.connect(self._export_to_excel)

        self.copy_btn = QPushButton("Copy Case #")
        self.copy_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.copy_btn.clicked.connect(self._copy_case_no)

        for b in (self.open_folder_btn, self.export_excel_btn, self.copy_btn):
            toolbar.addWidget(b)
        right_layout.addLayout(toolbar)

        self.matched_table = self._build_table(
            ["#", "County", "Case No.", "Case Caption", "Filed Date", "Docs No."]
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

    def _build_table(self, headers: list[str]) -> QTableWidget:
        table = QTableWidget(0, len(headers))
        table.setHorizontalHeaderLabels(headers)
        table.setSortingEnabled(False)  # Keep exact source order from supremecourt.ohio.gov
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
        self.summary_strip.setText("Loading filters from supremecourt.ohio.gov...")
        self.progress_label.setText("Scan Progress: connecting (headless Chrome)...")
        self.progress_bar.setRange(0, 100)
        self.progress_bar.setValue(0)
        self._worker = Oh2ndWorker(mode="filters", headless=True)
        self._worker.finished_result.connect(self._on_filters)
        self._worker.failed.connect(self._on_failed)
        self._worker.start()

    def _on_filters(self, res: Any) -> None:
        self._busy = False
        self._set_busy(False)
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

        # Populate source combo
        source_options = res.get("source", [])
        for o in source_options:
            self.source.addItem(o["label"], o["value"])

        # Ensure popup list never clips long court names like "Eleventh District Court of Appeals"
        fm = self.source.fontMetrics()
        max_w = max(
            (fm.horizontalAdvance(self.source.itemText(i)) for i in range(self.source.count())),
            default=180,
        )
        self.source.view().setMinimumWidth(max_w + 48)

        # Ensure popup list never clips long county names like "Montgomery"
        cfm = self.county.fontMetrics()
        c_max_w = max(
            (cfm.horizontalAdvance(self.county.itemText(i)) for i in range(self.county.count())),
            default=120,
        )
        self.county.view().setMinimumWidth(c_max_w + 48)

        # Keep connection state updated so top button flips from "Connecting..." to "Connected"
        self._connect_state = "connected"

        # Reset dropdown indices to placeholders after filters load
        self.source.setCurrentIndex(-1)
        self.year.setCurrentIndex(-1)
        self.county.setCurrentIndex(-1)

        self.source.blockSignals(False)
        self.year.blockSignals(False)
        self.county.blockSignals(False)

        # Notify main window to update connect button state
        if self.on_state_changed:
            self.on_state_changed()

        # Connect only loads the dropdowns — rows load when the user clicks Load.
        self.summary_strip.setText(
            "Connected — select Sources, Year, and County, then click Load"
        )
        self.progress_label.setText("Scan Progress: ready")

    def _scan(self) -> None:
        if self._busy:
            return
        # Nothing to fetch until filters are loaded.
        if self._connect_state != "connected" or not self.year.count():
            return
        if self.source.currentIndex() < 0 or self.year.currentIndex() < 0 or self.county.currentIndex() < 0:
            self.progress_label.setText("Scan Progress: select Source, Year, and County, then click Load")
            return
        self._busy = True
        self._set_busy(True)
        self._start_load_spinner()
        self.summary_strip.setText("Scanning opinions...")
        self.progress_label.setText("Scan Progress: fetching cases...")

        selected_year = self.year.currentData() or self.year.currentText()
        self._selected_year = str(selected_year or "").strip()
        cv = self.county.currentData()
        source = self.source.currentData() or "2"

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

    def _scan_and_download(self) -> None:
        """Download Montgomery County briefs for rows in the docket table."""
        if self._busy:
            return

        # Read rows directly from the docket table:
        # #=col 0, County=col 1, Case No.=col 2, Case Caption=col 3, Posted=col 4.
        cases: list[dict[str, str]] = []
        for row in range(self.docket_table.rowCount()):
            def _cell(col: int) -> str:
                item = self.docket_table.item(row, col)
                return item.text().strip() if item is not None else ""

            county = _cell(1)
            if "montgomery" not in county.lower():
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
            self.progress_label.setText(
                "Scan Progress: no Montgomery County rows in the table — Load cases first"
            )
            return

        self._busy = True
        self._set_busy(True)
        self.progress_bar.setRange(0, 100)
        self.progress_bar.setValue(0)
        self.summary_strip.setText(f"Downloading {len(cases)} Montgomery brief(s)...")
        self.progress_label.setText("Scan Progress: downloading (Google Chrome)...")

        # Downloads land in Manual Collect Download/Ohio/{County} {Year}/ —
        # the folder is created lazily by the download worker, not here.
        county_name = str(cases[0].get("county") or "Montgomery").strip()
        output_dir = str(ohio_dir())

        self._worker = Oh2ndWorker(
            mode="download",
            cases=cases,
            output_dir=output_dir,
            county=county_name,
            year=self._selected_year,
            headless=False,
            # Wire on_case_result through the worker so download_montgomery_briefs
            # emits via the worker's case_result signal, which is connected to
            # _on_case_result_from_ohio in the GUI thread.
            on_case_result=lambda result: self._worker.case_result.emit(result),
        )
        self._worker.progress_updated.connect(self._on_download_progress)
        self._worker.case_result.connect(self._on_case_result_from_ohio)
        self._worker.finished_result.connect(self._on_download_done)
        self._worker.failed.connect(self._on_failed)
        if self.on_status is not None:
            # Surface CAPTCHA prompts and per-case download logs to the user.
            self._worker.log_message.connect(
                lambda msg, _status="INFO": self.on_status(msg)
            )
        self._worker.start()

    def _on_download_progress(self, value: int, total: int) -> None:
        self.progress_bar.setRange(0, 100)
        self.progress_bar.setValue(max(0, min(100, int(value))))

    def _on_download_done(self, res: Any) -> None:
        self._busy = False
        self._set_busy(False)
        res = res or {}
        n_dl = len(res.get("downloaded", []))
        n_sk = len(res.get("skipped", []))
        n_fail = len(res.get("failed", []))
        self.progress_bar.setValue(100)
        self.summary_strip.setText(
            f"Montgomery download complete — {n_dl} downloaded, "
            f"{n_sk} skipped, {n_fail} failed"
        )
        self.progress_label.setText(
            f"Scan Progress: complete ({n_dl} briefs downloaded)"
        )

    def _stop(self) -> None:
        if self._worker is not None and self._worker.isRunning():
            self._worker.requestInterruption()
            self.progress_label.setText("Scan Progress: stopping...")

    def _on_cases(self, res: Any) -> None:
        self._busy = False
        self._set_busy(False)
        self._stop_load_spinner()

        # Load populates ONLY the left table (docket_table).
        # The right table (matched_table) is populated only after scanning/downloading.
        loaded_rows = list(res or [])
        self._populate_docket_preview(loaded_rows)

        self.summary_strip.setText(f"Loaded {len(loaded_rows)} cases")
        self.progress_label.setText(f"Scan Progress: ready ({len(loaded_rows)} rows)")

    def _append_matched_row(self, row_dict: dict[str, str]) -> None:
        """Append a row dict, stamping date_collected if not already present."""
        if "date_collected" not in row_dict:
            row_dict["date_collected"] = datetime.now().strftime("%Y-%m-%d")
        self._rows.append(row_dict)

    def _append_matched_rows(self, row_dicts: list[dict[str, str]]) -> None:
        """Append multiple row dicts, stamping date_collected for each."""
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
        self._populate(self.matched_table, self._filtered_rows)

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
            search_case_no = _format_case_number(raw_case_no, county)

            docs_count = str(len(r.get("downloaded_docs", []) or []))
            docs_item = QTableWidgetItem(docs_count)
            docs_item.setTextAlignment(Qt.AlignmentFlag.AlignCenter)

            table.setItem(row, 0, num_item)
            table.setItem(row, 1, QTableWidgetItem(county))
            table.setItem(row, 2, QTableWidgetItem(search_case_no))
            table.setItem(row, 3, QTableWidgetItem(r.get("case_caption", "")))
            table.setItem(row, 4, QTableWidgetItem(r.get("posted_date", "")))
            table.setItem(row, 5, docs_item)

    def _on_select(self) -> None:
        row = self.matched_table.currentRow()
        if row < 0 or row >= len(self._filtered_rows):
            return
        r = self._filtered_rows[row]
        docs = r.get("downloaded_docs") or []

        if docs:
            # Resolve relative filenames against Ohio/{County} {Year}/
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
            docs_html = "No documents downloaded"

        self.hint.setText(
            f"{r.get('case_no', '')}  ·  {r.get('case_caption', '')}  "
            f"({r.get('county', '')})  —  {docs_html}"
        )

    def _copy_case_no(self) -> None:
        row = self.matched_table.currentRow()
        if row < 0 or row >= len(self._filtered_rows):
            return
        r = self._filtered_rows[row]
        formatted = _format_case_number(r.get("case_no", ""), r.get("county", ""))
        QApplication.clipboard().setText(formatted)

    def _open_selected_pdf(self) -> None:
        row = self.matched_table.currentRow()
        if row < 0 or row >= len(self._filtered_rows):
            return
        url = self._filtered_rows[row].get("opinion_url", "").strip()
        if url:
            QDesktopServices.openUrl(QUrl(url))

    def _on_load_progress(self, info: dict[str, Any]) -> None:
        """Receive live progress updates from Oh2ndWorker."""
        retrieved = int(info.get("retrieved", 0) or 0)
        total = info.get("total")
        self._load_retrieved_rows = retrieved
        if total is not None and int(total) >= retrieved:
            self._load_total_rows = int(total)
            self._load_remaining_rows = int(total) - retrieved
        else:
            self._load_total_rows = None
            self._load_remaining_rows = None

    def _start_load_spinner(self) -> None:
        """Start a fixed-size animated spinner + in-button progress fill."""
        if self._load_spinner_timer.isActive():
            return
        self._load_spinner_start_time = time.monotonic()
        self._load_spinner_idx = 0
        self._load_remaining_rows = None
        self._load_retrieved_rows = 0
        self._load_total_rows = None
        self.load_btn.setFixedSize(56, 34)
        self.load_btn.setEnabled(False)  # Prevent double-clicks while fetching
        self._update_load_spinner()
        self._load_spinner_timer.start(100)

    def _stop_load_spinner(self) -> None:
        """Flash a clean completion state inside the button, then restore 'Load'."""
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
        """Animate spinner and pulsing glow inside the fixed 72x34 Load button."""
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
        self._busy = False
        self._set_busy(False)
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
        self.progress_bar.setValue(0)
        self.progress_label.setText(f"Scan Progress: error — {msg}")
        if self.on_status is not None:
            self.on_status(msg)
        self._connect_state = "failed"
        if self.on_state_changed is not None:
            self.on_state_changed()

    def _set_busy(self, busy: bool) -> None:
        self.scan_btn.setEnabled(not busy)
        self.rescan_btn.setEnabled(not busy)
        self.stop_btn.setEnabled(busy)

    def is_busy(self) -> bool:
        return self._busy

    def connection_state(self) -> str:
        """Current connection state: idle | connecting | connected | failed."""
        return self._connect_state

    def is_active_panel(self) -> bool:
        """Return True if this panel is currently active in the main window."""
        # This will be set by the main window when switching panels
        return getattr(self, "_is_active", False)

    def set_active(self, active: bool) -> None:
        """Set whether this panel is currently active."""
        self._is_active = active

    def update_config(self, new_config: dict[str, Any]) -> None:
        self.config = new_config

    def clear_connection(self) -> None:
        pass

    def disconnect(self) -> None:
        """Stop any running worker, close browser, reset state, preserve table data."""
        # Stop any running worker
        if self._worker is not None and self._worker.isRunning():
            self._worker.requestInterruption()
            self._worker.wait(2000)  # Brief wait for graceful shutdown

        # Reset connection state to idle
        self._connect_state = "idle"

        # Emit state change so main window can update Connect button (only if active)
        if self.is_active_panel() and self.on_state_changed is not None:
            self.on_state_changed()

    def close_month_browser(self) -> bool:
        return True

    def open_output_folder(self) -> None:
        # Open Manual Collect Download; never pre-create Ohio/<County> <Year>
        # folders — those are created lazily on Scan & Download.
        out_dir = manual_collect_dir()
        out_dir.mkdir(parents=True, exist_ok=True)
        QDesktopServices.openUrl(QUrl.fromLocalFile(str(out_dir)))

    def _export_to_excel(self) -> None:
        """Export collected cases to a styled .xlsx workbook using openpyxl."""
        if not self._rows:
            self.hint.setText("No scanned cases to export.")
            QMessageBox.information(self, "No Cases", "There are no scanned cases to export yet.")
            return

        # Default save path: OHCOA_{COUNTY}_{YEAR}_{DATE_CREATED}.xlsx in Manual Collect Download
        out_dir = manual_collect_dir()
        today_str = datetime.now().strftime("%m-%d-%Y")
        # Use the first row's county, cleaned up (spaces → underscores, trimmed)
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

        # Columns in exact order: County, Docket, Case Search, Date Filed, Case Name,
        # No. of Docs Collected, Date Collected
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

        # Write header row (row 1) with frozen pane starting at row 2
        for col_idx, header in enumerate(headers, start=1):
            cell = ws.cell(row=1, column=col_idx, value=header)
            cell.fill = header_fill
            cell.font = header_font
            cell.alignment = center_align
            cell.border = border
        ws.freeze_panes = "A2"

        # Auto-filter across all columns
        ws.auto_filter.ref = f"A1:{openpyxl.utils.get_column_letter(len(headers))}1"

        # Data rows with zebra striping
        for row_idx, row_dict in enumerate(self._rows, start=2):
            # County (from row_dict["county"])
            county = row_dict.get("county", "")
            county_cell = ws.cell(row=row_idx, column=1, value=county)
            county_cell.alignment = left_align
            county_cell.border = border

            # Docket (from row_dict["case_no"]) — original case number
            docket = row_dict.get("case_no", "")
            docket_cell = ws.cell(row=row_idx, column=2, value=docket)
            docket_cell.alignment = center_align
            docket_cell.border = border

            # Case Search (formatted county portal search number, e.g. CA19251)
            search_case_no = row_dict.get("search_case_no", "")
            search_cell = ws.cell(row=row_idx, column=3, value=search_case_no)
            search_cell.alignment = center_align
            search_cell.border = border

            # Date Filed (from row_dict["posted_date"])
            date_filed = row_dict.get("posted_date", "")
            date_filed_cell = ws.cell(row=row_idx, column=4, value=date_filed)
            date_filed_cell.alignment = center_align
            date_filed_cell.border = border

            # Case Name (from row_dict["case_caption"])
            case_name = row_dict.get("case_caption", "")
            case_name_cell = ws.cell(row=row_idx, column=5, value=case_name)
            case_name_cell.alignment = left_align
            case_name_cell.border = border
            case_name_cell.fill = openpyxl.styles.PatternFill(
                start_color="FFFFFF", end_color="FFFFFF", fill_type="none"
            )  # ensure no fill override
            # Apply wrap_text
            case_name_cell.font = openpyxl.styles.Font(name="Segoe UI")
            case_name_cell.alignment = openpyxl.styles.Alignment(
                horizontal="left", vertical="center", wrap_text=True
            )

            # No. of Docs Collected (len of downloaded_docs)
            downloaded_docs = row_dict.get("downloaded_docs", [])
            no_docs = len(downloaded_docs) if downloaded_docs else 0
            no_docs_cell = ws.cell(row=row_idx, column=6, value=no_docs)
            no_docs_cell.alignment = int_align
            no_docs_cell.border = border

            # Date Collected (from row_dict["date_collected"]) — format MM/DD/YYYY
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

        # Zebra striping: apply alternating fills to data rows
        for row_idx in range(2, ws.max_row + 1):
            if row_idx % 2 == 0:
                for col in range(1, len(headers) + 1):
                    ws.cell(row=row_idx, column=col).fill = alt_fill

        # Set header row height to ~26pt (required for tall header)
        ws.row_dimensions[1].height = 26

        # Set column widths with sensible padding and max caps
        # County, Docket, Case Search, Date Filed, Case Name, No. of Docs Collected, Date Collected
        col_widths = [16, 14, 14, 38, 38, 16, 16]
        for col_idx, width in enumerate(col_widths, start=1):
            ws.column_dimensions[openpyxl.utils.get_column_letter(col_idx)].width = width

        # Add a bold Total summary row at the bottom using SUM formula
        last_data_row = ws.max_row
        total_row = last_data_row + 1
        ws.cell(row=total_row, column=1, value="TOTAL")
        total_cell = ws.cell(row=total_row, column=6)
        total_cell.value = f"=SUM(F2:F{last_data_row})"
        total_cell.font = openpyxl.styles.Font(bold=True)
        total_cell.alignment = int_align

        # Turn off gridlines for clean executive look
        ws.views.sheetView[0].showGridLines = False

        wb.save(file_path)
        self.hint.setText(f"Exported {ws.max_row - 1} cases to {Path(file_path).name}")

    def append_log(self, text: str, status: str = "INFO") -> None:
        if self.on_status is not None:
            try:
                self.on_status(text)
            except Exception:
                pass

    def _mark_docket_row_done(self, docket: str, docs_count: int) -> None:
        """Visually mark a row in the left docket table once it finishes searching."""
        if not docket:
            return
        docket_norm = docket.strip().upper()
        for r in range(self.docket_table.rowCount()):
            case_item = self.docket_table.item(r, 2)  # Col 2 = Case No.
            county_item = self.docket_table.item(r, 1)  # Col 1 = County
            if not case_item:
                continue

            raw_case = case_item.text().strip()
            county = county_item.text().strip() if county_item else ""
            formatted_case = _format_case_number(raw_case, county)

            # Match either the raw ROD case number (19251) or formatted (CA19251)
            if docket_norm not in (raw_case.upper(), formatted_case.upper()):
                continue

            if docs_count > 0:
                bg = QColor(16, 185, 129, 38)   # soft emerald highlight
                fg = QColor("#6ee7b7")          # light emerald text
            else:
                bg = QColor(51, 65, 85, 70)     # muted slate highlight (searched, 0 docs)
                fg = QColor("#94a3b8")          # dimmed text

            for c in range(self.docket_table.columnCount()):
                item = self.docket_table.item(r, c)
                if item:
                    item.setBackground(bg)
                    item.setForeground(fg)

            # Keep the latest processed row visible
            self.docket_table.scrollToItem(case_item)
            break

    def _on_case_result_from_ohio(self, result: dict[str, Any]) -> None:
        """Slot connected to Oh2ndWorker.case_result.

        Appends/updates a row in self.matched_table immediately using the exact
        6-column mapping:
          Col 0: #            -> 1-based row number
          Col 1: County       -> result.get("county", "")
          Col 2: Case No.     -> result.get("docket", "")
          Col 3: Case Caption -> result.get("case_name", "")
          Col 4: Filed Date   -> result.get("file_date", "")
          Col 5: Docs No.     -> str(len(result.get("downloaded_docs") or []))
        """
        docket = str(result.get("docket", "") or "").strip()
        county = str(result.get("county", "") or "").strip()
        case_name = str(result.get("case_name", "") or "").strip()
        file_date = str(result.get("file_date", "") or "").strip()
        downloaded_docs = list(result.get("downloaded_docs") or [])
        docs_count = str(len(downloaded_docs))

        # Keep self._rows and self._filtered_rows in sync for Search,
        # Export to Excel, Copy Case #, and bottom selection hint.
        # Search case number — use the docket value directly (already in format
        # such as CA30766 for Montgomery County).
        search_case_no = docket

        row_dict = {
            "county": county,
            "case_no": docket,
            "case_caption": case_name,
            "posted_date": file_date,
            "downloaded_docs": downloaded_docs,
            "date_collected": datetime.now().strftime("%Y-%m-%d"),
            "search_case_no": search_case_no,
        }
        updated_existing = False
        for i, existing in enumerate(self._rows):
            if existing.get("case_no") == docket and docket:
                self._rows[i] = row_dict
                updated_existing = True
                break
        if not updated_existing:
            self._rows.append(row_dict)

        # Update or append row directly in self.matched_table
        existing_row = None
        for r in range(self.matched_table.rowCount()):
            item = self.matched_table.item(r, 2)  # Col 2 = Case No.
            if item and item.text() == docket and docket:
                existing_row = r
                break

        if existing_row is not None:
            row = existing_row
        else:
            row = self.matched_table.rowCount()
            self.matched_table.insertRow(row)

        num_item = QTableWidgetItem(str(row + 1))
        num_item.setTextAlignment(Qt.AlignmentFlag.AlignCenter)

        docs_item = QTableWidgetItem(docs_count)
        docs_item.setTextAlignment(Qt.AlignmentFlag.AlignCenter)

        self.matched_table.setItem(row, 0, num_item)
        self.matched_table.setItem(row, 1, QTableWidgetItem(county))
        self.matched_table.setItem(row, 2, QTableWidgetItem(docket))
        self.matched_table.setItem(row, 3, QTableWidgetItem(case_name))
        self.matched_table.setItem(row, 4, QTableWidgetItem(file_date))
        self.matched_table.setItem(row, 5, docs_item)

        # Mark the matching row as completed in the left table
        self._mark_docket_row_done(docket, len(downloaded_docs))

        self._filtered_rows = list(self._rows)
        self.matched_table.viewport().update()