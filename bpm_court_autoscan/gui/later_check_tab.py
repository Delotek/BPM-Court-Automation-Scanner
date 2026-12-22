"""Later Check tab: read-only table of <log_dir>/later_check.csv."""

from __future__ import annotations

from typing import Any

from PySide6.QtCore import Qt, QUrl
from PySide6.QtGui import QColor, QDesktopServices
from PySide6.QtWidgets import (
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QPushButton,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from bpm_court_autoscan.gui.theme import mono_font, status_color
from bpm_court_autoscan.store import read_later_check, resolve_log_dir


class LaterCheckTab(QWidget):
    """Read-only view of cumulative later_check.csv entries."""

    def __init__(self, config: dict[str, Any], parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.config = config
        self._build_ui()
        self.reload()

    def _build_ui(self) -> None:
        layout = QVBoxLayout(self)
        layout.setContentsMargins(8, 8, 8, 8)
        layout.setSpacing(8)

        top = QHBoxLayout()
        self.count_label = QLabel("0 entries in later_check.csv")
        self.count_label.setObjectName("SecondaryLabel")
        top.addWidget(self.count_label)
        top.addStretch()

        open_btn = QPushButton("Open file")
        open_btn.clicked.connect(self._open_file)
        top.addWidget(open_btn)

        reload_btn = QPushButton("Reload")
        reload_btn.clicked.connect(self.reload)
        top.addWidget(reload_btn)
        layout.addLayout(top)

        self.table = QTableWidget(0, 6)
        self.table.setHorizontalHeaderLabels(
            ["Timestamp", "Run ID", "Docket", "Status", "Files", "Note"]
        )
        self.table.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        self.table.setSelectionBehavior(QTableWidget.SelectionBehavior.SelectRows)
        self.table.setAlternatingRowColors(True)
        self.table.setSortingEnabled(True)
        self.table.setWordWrap(False)
        self.table.setTextElideMode(Qt.TextElideMode.ElideMiddle)
        self.table.setHorizontalScrollMode(QTableWidget.ScrollMode.ScrollPerPixel)
        self.table.verticalHeader().setVisible(False)
        hdr = self.table.horizontalHeader()
        hdr.setMinimumSectionSize(32)
        hdr.setSectionResizeMode(0, QHeaderView.ResizeMode.ResizeToContents)
        hdr.setSectionResizeMode(1, QHeaderView.ResizeMode.ResizeToContents)
        hdr.setSectionResizeMode(2, QHeaderView.ResizeMode.ResizeToContents)
        hdr.setSectionResizeMode(3, QHeaderView.ResizeMode.ResizeToContents)
        hdr.setSectionResizeMode(4, QHeaderView.ResizeMode.ResizeToContents)
        hdr.setSectionResizeMode(5, QHeaderView.ResizeMode.Stretch)
        hdr.setStretchLastSection(True)
        layout.addWidget(self.table, 1)

    def update_config(self, config: dict[str, Any]) -> None:
        self.config = config
        self.reload()

    def _open_file(self) -> None:
        log_dir = resolve_log_dir(self.config)
        csv_path = log_dir / "later_check.csv"
        if csv_path.exists():
            QDesktopServices.openUrl(QUrl.fromLocalFile(str(csv_path)))
        else:
            log_dir.mkdir(parents=True, exist_ok=True)
            QDesktopServices.openUrl(QUrl.fromLocalFile(str(log_dir)))

    def reload(self) -> None:
        log_dir = resolve_log_dir(self.config)
        rows = read_later_check(log_dir)
        self.table.setSortingEnabled(False)
        self.table.setRowCount(0)

        for idx, row in enumerate(reversed(rows)):
            self.table.insertRow(idx)
            self.table.setItem(idx, 0, QTableWidgetItem(row.get("timestamp", "")))
            self.table.setItem(idx, 1, QTableWidgetItem(row.get("run_id", "")))

            docket_item = QTableWidgetItem(row.get("docket", ""))
            docket_item.setFont(mono_font(9))
            self.table.setItem(idx, 2, docket_item)

            st = row.get("status", "")
            st_item = QTableWidgetItem(st)
            st_item.setForeground(QColor(status_color(st)))
            self.table.setItem(idx, 3, st_item)

            files_item = QTableWidgetItem(row.get("files", ""))
            files_item.setFont(mono_font(9))
            self.table.setItem(idx, 4, files_item)
            self.table.setItem(idx, 5, QTableWidgetItem(row.get("note", "")))

        self.table.setSortingEnabled(True)
        self.count_label.setText(f"{len(rows)} entries in later_check.csv")
