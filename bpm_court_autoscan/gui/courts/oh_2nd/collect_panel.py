from __future__ import annotations

from typing import Any

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QComboBox,
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPushButton,
    QSplitter,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from bpm_court_autoscan.courts.oh_2nd.worker import Oh2ndWorker


class Oh2ndCollectPanel(QWidget):
    def __init__(
        self,
        config: Any,
        on_status: Any = None,
        on_state_changed: Any = None,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self.config = config
        self.on_status = on_status
        self.on_state_changed = on_state_changed
        self._busy = False
        self._worker = None
        self._rows: list[dict[str, str]] = []

        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        splitter = QSplitter(Qt.Orientation.Horizontal)
        splitter.setHandleWidth(12)

        left = QFrame()
        left.setObjectName("PanelFrame")
        left_layout = QVBoxLayout(left)
        pill = QLabel("2. Filters")
        pill.setObjectName("StepGuidePill")
        left_layout.addWidget(pill)

        self.summary_strip = QLabel("No cases loaded")
        self.summary_strip.setObjectName("SummaryStrip")
        left_layout.addWidget(self.summary_strip)

        form = QHBoxLayout()
        self.year_from = QComboBox()
        self.year_to = QComboBox()
        self.county = QComboBox()
        self.decided = QLineEdit()
        self.decided.setPlaceholderText("Decided date MM/DD/YYYY")
        for w in (self.year_from, self.year_to, self.county):
            form.addWidget(w)
        form.addWidget(self.decided)
        left_layout.addLayout(form)

        self.load_filters_btn = QPushButton("Load Filters")
        self.load_filters_btn.setObjectName("PrimaryButton")
        self.load_filters_btn.clicked.connect(self._load_filters)
        left_layout.addWidget(self.load_filters_btn)

        self.docket_table = QTableWidget(0, 6)
        self.docket_table.setHorizontalHeaderLabels(
            ["Case No.", "Case Caption", "County", "Decided", "Posted", "WebCite"]
        )
        left_layout.addWidget(self.docket_table, 1)

        btn_row = QHBoxLayout()
        self.scan_btn = QPushButton("Scan")
        self.scan_btn.setObjectName("PrimaryButton")
        self.scan_btn.clicked.connect(self._scan)
        self.stop_btn = QPushButton("Stop")
        self.rescan_btn = QPushButton("Re-scan")
        for b in (self.scan_btn, self.stop_btn, self.rescan_btn):
            btn_row.addWidget(b)
        left_layout.addLayout(btn_row)

        progress_card = QFrame()
        progress_card.setObjectName("LogCard")
        progress_layout = QVBoxLayout(progress_card)
        self.progress_label = QLabel("Scan Progress: idle")
        progress_layout.addWidget(self.progress_label)
        left_layout.addWidget(progress_card)

        right = QFrame()
        right.setObjectName("PanelFrame")
        right_layout = QVBoxLayout(right)
        self.search_box = QLineEdit()
        self.search_box.setPlaceholderText("Search...")
        right_layout.addWidget(self.search_box)
        toolbar = QHBoxLayout()
        open_pdfs = QPushButton("Open PDFs")
        open_pdfs.setObjectName("PrimaryButton")
        mark_btn = QPushButton("Mark / Unmark")
        copy_btn = QPushButton("Copy Case #")
        copy_btn.clicked.connect(self._copy_case_no)
        for b in (open_pdfs, mark_btn, copy_btn):
            toolbar.addWidget(b)
        right_layout.addLayout(toolbar)

        self.matched_table = QTableWidget(0, 6)
        self.matched_table.setHorizontalHeaderLabels(
            ["Case No.", "Case Caption", "County", "Decided", "Posted", "WebCite"]
        )
        self.matched_table.itemSelectionChanged.connect(self._on_select)
        right_layout.addWidget(self.matched_table, 1)

        self.hint = QLabel("Select a case to view details")
        self.hint.setObjectName("HintBanner")
        right_layout.addWidget(self.hint)

        splitter.addWidget(left)
        splitter.addWidget(right)
        splitter.setSizes([380, 620])
        root.addWidget(splitter)

    def _load_filters(self) -> None:
        self._busy = True
        self._set_busy(True)
        self._worker = Oh2ndWorker(mode="filters")
        self._worker.finished_result.connect(self._on_filters)
        self._worker.failed.connect(self._on_failed)
        self._worker.start()

    def _on_filters(self, res: Any) -> None:
        self._busy = False
        self._set_busy(False)
        self.year_from.clear()
        self.year_to.clear()
        self.county.clear()
        for o in res.get("year_from", []):
            self.year_from.addItem(o["label"], o["value"])
        for o in res.get("year_to", []):
            self.year_to.addItem(o["label"], o["value"])
        for o in res.get("county", []):
            self.county.addItem(o["label"], o["value"])
        self.summary_strip.setText(f"Filters loaded: {len(res.get('county', []))} counties")

    def _scan(self) -> None:
        self._busy = True
        self._set_busy(True)
        yf = self.year_from.currentData() or ""
        yt = self.year_to.currentData() or ""
        cv = self.county.currentData()
        dd = self.decided.text().strip() or None
        self._worker = Oh2ndWorker(
            mode="cases",
            year_from=yf,
            year_to=yt,
            county_value=cv,
            decided_date=dd,
            headless=True,
        )
        self._worker.finished_result.connect(self._on_cases)
        self._worker.failed.connect(self._on_failed)
        self._worker.start()

    def _on_cases(self, res: Any) -> None:
        self._busy = False
        self._set_busy(False)
        self._rows = res or []
        self._populate(self.matched_table, self._rows)
        self.summary_strip.setText(f"Retrieved {len(self._rows)} cases")

    def _populate(self, table: QTableWidget, rows: list[dict[str, str]]) -> None:
        table.setRowCount(0)
        for r in rows:
            row = table.rowCount()
            table.insertRow(row)
            table.setItem(row, 0, QTableWidgetItem(r.get("case_no", "")))
            table.setItem(row, 1, QTableWidgetItem(r.get("case_caption", "")))
            table.setItem(row, 2, QTableWidgetItem(r.get("county", "")))
            table.setItem(row, 3, QTableWidgetItem(r.get("decided", "")))
            table.setItem(row, 4, QTableWidgetItem(r.get("posted", "")))
            table.setItem(row, 5, QTableWidgetItem(r.get("webcite", "")))

    def _on_select(self) -> None:
        items = self.matched_table.selectedItems()
        if not items:
            return
        row = self.matched_table.currentRow()
        if row < 0 or row >= len(self._rows):
            return
        r = self._rows[row]
        self.hint.setText(f"{r.get('case_caption','')} — {r.get('opinion_url','')}")

    def _copy_case_no(self) -> None:
        row = self.matched_table.currentRow()
        if row < 0 or row >= len(self._rows):
            return
        from PySide6.QtWidgets import QApplication

        QApplication.clipboard().setText(self._rows[row].get("case_no", ""))

    def _on_failed(self, msg: str) -> None:
        self._busy = False
        self._set_busy(False)
        if self.on_status is not None:
            self.on_status(msg)

    def _set_busy(self, busy: bool) -> None:
        self.load_filters_btn.setEnabled(not busy)
        self.scan_btn.setEnabled(not busy)

    def is_busy(self) -> bool:
        return self._busy

    def update_config(self, new_config: dict[str, Any]) -> None:
        self.config = new_config

    def clear_connection(self) -> None:
        pass

    def close_month_browser(self) -> bool:
        return True

    def open_output_folder(self) -> None:
        pass

    def append_log(self, text: str, status: str = "INFO") -> None:
        if self.on_status is not None:
            try:
                self.on_status(text)
            except Exception:
                pass