"""Collected Hub tab: shows downloaded brief files grouped by docket across months."""

from __future__ import annotations

from pathlib import Path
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
from bpm_court_autoscan.state import load_month_state
from bpm_court_autoscan.store import resolve_log_dir, resolve_output_dir


class HubTab(QWidget):
    """Displays downloaded files grouped by docket across all saved month states."""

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
        self.summary_label = QLabel("Downloaded brief collections by docket")
        self.summary_label.setObjectName("SecondaryLabel")
        top.addWidget(self.summary_label)
        top.addStretch()

        open_btn = QPushButton("Open PDFs Folder")
        open_btn.clicked.connect(self._open_pdfs_folder)
        top.addWidget(open_btn)

        reload_btn = QPushButton("Reload")
        reload_btn.clicked.connect(self.reload)
        top.addWidget(reload_btn)
        layout.addLayout(top)

        self.table = QTableWidget(0, 5)
        self.table.setHorizontalHeaderLabels(
            ["Docket", "Month", "File Count", "File Names", "Downloaded Time"]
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
        hdr.setSectionResizeMode(3, QHeaderView.ResizeMode.Stretch)
        hdr.setSectionResizeMode(4, QHeaderView.ResizeMode.ResizeToContents)
        hdr.setStretchLastSection(True)
        layout.addWidget(self.table, 1)

    def update_config(self, config: dict[str, Any]) -> None:
        self.config = config
        self.reload()

    def _open_pdfs_folder(self) -> None:
        out_dir = resolve_output_dir(self.config)
        if not out_dir.exists():
            # Never create an empty New York folder just to open it; show the
            # Manual Collect Download root instead.
            from bpm_court_autoscan import manual_collect_dir

            out_dir = manual_collect_dir()
            out_dir.mkdir(parents=True, exist_ok=True)
        QDesktopServices.openUrl(QUrl.fromLocalFile(str(out_dir)))

    def reload(self) -> None:
        state_dir = resolve_log_dir(self.config) / "state"
        rows: list[tuple[str, str, int, str, str]] = []
        try:
            dir_exists = state_dir.exists()
        except OSError:
            dir_exists = False
        if dir_exists:
            for path in sorted(state_dir.glob("NY_AD2_*.json"), reverse=True):
                if ".corrupt-" in path.name:
                    continue
                month_key = path.stem.replace("NY_AD2_", "")
                state, _ = load_month_state(state_dir, month_key)
                done_map = state.get("done", {})
                for docket, info in state.get("results", {}).items():
                    files = info.get("downloaded_files", [])
                    if done_map.get(docket) or files:
                        rows.append(
                            (
                                docket,
                                month_key,
                                len(files),
                                ", ".join(files) if files else "(Marked Done manually)",
                                str(info.get("downloaded_at", "")),
                            )
                        )

        self.table.setSortingEnabled(False)
        self.table.setRowCount(0)
        total_files = 0
        for idx, (docket, month_key, count, names, dl_time) in enumerate(rows):
            total_files += count
            self.table.insertRow(idx)

            docket_item = QTableWidgetItem(docket)
            docket_item.setFont(mono_font(9))
            docket_item.setForeground(QColor(status_color("DOWNLOADED")))
            self.table.setItem(idx, 0, docket_item)
            self.table.setItem(idx, 1, QTableWidgetItem(month_key))

            cnt_item = QTableWidgetItem(str(count))
            cnt_item.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
            self.table.setItem(idx, 2, cnt_item)

            names_item = QTableWidgetItem(names)
            names_item.setFont(mono_font(9))
            self.table.setItem(idx, 3, names_item)
            self.table.setItem(idx, 4, QTableWidgetItem(dl_time))

        self.table.setSortingEnabled(True)
        self.summary_label.setText(
            f"{len(rows)} downloaded docket(s) • {total_files} PDF file(s)"
        )
