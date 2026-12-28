from __future__ import annotations

from typing import Any

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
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

OH_DOCKET_URL = "https://www.seconddistrictcoa.org/about_the_second_district/weekly_dockets/index.php"
OH_OPINIONS_URL = "https://www.seconddistrictcoa.org/about_the_second_district/summaries_and_opinions/index.php"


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

        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        splitter = QSplitter(Qt.Orientation.Horizontal)
        splitter.setHandleWidth(12)

        # Left panel
        left = QFrame()
        left.setObjectName("PanelFrame")
        left_layout = QVBoxLayout(left)
        pill = QLabel("2. Select period")
        pill.setObjectName("StepGuidePill")
        left_layout.addWidget(pill)
        self.summary_strip = QLabel("No cases matched")
        self.summary_strip.setObjectName("SummaryStrip")
        left_layout.addWidget(self.summary_strip)
        self.docket_table = QTableWidget(0, 4)
        self.docket_table.setHorizontalHeaderLabels(["Date", "County", "Docket PDF", "Status"])
        left_layout.addWidget(self.docket_table, 1)
        step3 = QLabel("3. Download")
        step3.setObjectName("StepGuidePill")
        left_layout.addWidget(step3)
        btn_row = QHBoxLayout()
        self.scan_btn = QPushButton("Scan")
        self.scan_btn.setObjectName("PrimaryButton")
        self.stop_btn = QPushButton("Stop")
        self.rescan_btn = QPushButton("Re-scan")
        self.opinions_btn = QPushButton("Opinions")
        for b in (self.scan_btn, self.stop_btn, self.rescan_btn, self.opinions_btn):
            btn_row.addWidget(b)
        left_layout.addLayout(btn_row)
        progress_card = QFrame()
        progress_card.setObjectName("LogCard")
        progress_layout = QVBoxLayout(progress_card)
        progress_layout.addWidget(QLabel("Scan Progress"))
        left_layout.addWidget(progress_card)
        self.dockets_btn = QPushButton("Open Dockets Page")
        self.dockets_btn.clicked.connect(lambda: self._open_url(OH_DOCKET_URL))
        self.opinions_open_btn = QPushButton("Open Opinions Page")
        self.opinions_open_btn.clicked.connect(lambda: self._open_url(OH_OPINIONS_URL))
        left_layout.addWidget(self.dockets_btn)
        left_layout.addWidget(self.opinions_open_btn)

        # Right panel
        right = QFrame()
        right.setObjectName("PanelFrame")
        right_layout = QVBoxLayout(right)
        search = QLineEdit()
        search.setPlaceholderText("Search...")
        right_layout.addWidget(search)
        toolbar = QHBoxLayout()
        open_pdfs = QPushButton("Open PDFs")
        open_pdfs.setObjectName("PrimaryButton")
        mark_btn = QPushButton("Mark / Unmark")
        copy_btn = QPushButton("Copy Case #")
        for b in (open_pdfs, mark_btn, copy_btn):
            toolbar.addWidget(b)
        right_layout.addLayout(toolbar)
        self.matched_table = QTableWidget(0, 4)
        self.matched_table.setHorizontalHeaderLabels(["Date", "County", "Docket PDF", "Status"])
        right_layout.addWidget(self.matched_table, 1)
        hint = QLabel("Select a case to view details")
        hint.setObjectName("HintBanner")
        right_layout.addWidget(hint)

        splitter.addWidget(left)
        splitter.addWidget(right)
        splitter.setSizes([380, 620])
        root.addWidget(splitter)

    def _open_url(self, url: str) -> None:
        from PySide6.QtCore import QUrl
        from PySide6.QtGui import QDesktopServices

        QDesktopServices.openUrl(QUrl(url))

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