"""In-app update dialog: release notes, streamed download, restart & apply."""

from __future__ import annotations

import sys
from typing import Any

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QDialog,
    QFrame,
    QHBoxLayout,
    QLabel,
    QProgressBar,
    QPushButton,
    QScrollArea,
    QVBoxLayout,
    QWidget,
)

from bpm_court_autoscan import APP_TITLE, __version__, app_dir
from bpm_court_autoscan.gui.settings_dialog import DIALOG_STYLE
from bpm_court_autoscan.gui.worker import UpdateDownloadWorker
from bpm_court_autoscan.updater import UpdateInfo

EXE_NAME = "BPMCourtAutoScan.exe"


def _format_bytes(n: int) -> str:
    value = float(n)
    for unit in ("B", "KB", "MB", "GB"):
        if value < 1024 or unit == "GB":
            if unit == "B":
                return f"{int(value)} {unit}"
            return f"{value:.1f} {unit}"
        value /= 1024
    return f"{value:.1f} GB"


class UpdateDialog(QDialog):
    """Shows the available update and performs the download in-app."""

    def __init__(
        self,
        info: UpdateInfo,
        current_version: str = "",
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self._info = info
        self._current_version = current_version or __version__
        self._worker: UpdateDownloadWorker | None = None
        self._downloaded_path: Any = None
        self._cancelled = False

        self.setWindowTitle("Software Update")
        self.setModal(False)
        self.setStyleSheet(DIALOG_STYLE)
        self.setMinimumWidth(520)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(20, 20, 20, 16)
        layout.setSpacing(12)

        title = QLabel("Software Update")
        title.setObjectName("DialogTitle")
        layout.addWidget(title)

        subtitle = QLabel(
            f"{APP_TITLE} {self._current_version} → {info.version}"
            + (f"  •  {info.build_date}" if info.build_date else "")
        )
        subtitle.setObjectName("DialogSubtitle")
        layout.addWidget(subtitle)

        layout.addWidget(_make_divider())

        layout.addWidget(
            _make_form_label(
                "What's New" if info.body else "Release notes are not available."
            )
        )
        layout.addWidget(self._make_notes_area(info.body))

        self.progress = QProgressBar()
        self.progress.setRange(0, 100)
        self.progress.setValue(0)
        self.progress.setTextVisible(True)
        self.progress.setFormat("%p%")
        self.progress.setVisible(False)
        layout.addWidget(self.progress)

        self.status_label = QLabel("")
        self.status_label.setObjectName("PathLabel")
        self.status_label.setWordWrap(True)
        layout.addWidget(self.status_label)

        layout.addWidget(_make_divider())

        buttons = QHBoxLayout()
        buttons.setSpacing(8)
        buttons.addStretch(1)

        self.cancel_btn = QPushButton("Cancel")
        self.cancel_btn.clicked.connect(self._on_cancel)
        buttons.addWidget(self.cancel_btn)

        self.remind_btn = QPushButton("Remind Later")
        self.remind_btn.clicked.connect(self.reject)
        buttons.addWidget(self.remind_btn)

        self.restart_btn = QPushButton("Restart & Apply")
        self.restart_btn.setObjectName("PrimaryButton")
        self.restart_btn.setVisible(False)
        self.restart_btn.clicked.connect(self._on_restart)
        buttons.addWidget(self.restart_btn)

        self.download_btn = QPushButton("Download & Update")
        self.download_btn.setObjectName("PrimaryButton")
        self.download_btn.clicked.connect(self._on_download)
        buttons.addWidget(self.download_btn)

        layout.addLayout(buttons)

        if not info.asset_url:
            self.download_btn.setEnabled(False)
            self.status_label.setText(
                "This release has no downloadable Windows build attached."
            )
        elif not getattr(sys, "frozen", False):
            self.status_label.setText(
                "Running from source — self-replace is disabled in dev mode. "
                "The download flow can still be tested."
            )

    def _make_notes_area(self, body: str) -> QWidget:
        area = QScrollArea()
        area.setWidgetResizable(True)
        area.setFrameShape(QFrame.NoFrame)
        area.setMinimumHeight(140)
        area.setMaximumHeight(260)
        inner = QLabel(body or "No release notes were provided for this version.")
        inner.setWordWrap(True)
        inner.setTextInteractionFlags(Qt.TextSelectableByMouse)
        inner.setAlignment(Qt.AlignTop | Qt.AlignLeft)
        area.setWidget(inner)
        return area

    # -- actions ---------------------------------------------------------

    def _on_download(self) -> None:
        if not self._info.asset_url:
            return
        self._cancelled = False
        self.download_btn.setEnabled(False)
        self.progress.setVisible(True)
        self.status_label.setText("Downloading update...")
        dest = app_dir() / (EXE_NAME + ".exe.new")
        self._worker = UpdateDownloadWorker(self._info, dest, parent=self)
        self._worker.progress.connect(self._on_progress)
        self._worker.status.connect(self._on_status)
        self._worker.download_finished.connect(self._on_finished)
        self._worker.failed.connect(self._on_failed)
        self._worker.start()

    def _on_progress(self, done: int, total: int) -> None:
        if total > 0:
            self.progress.setRange(0, 100)
            self.progress.setValue(min(100, int(done * 100 / total)))
            self.progress.setFormat(
                f"{_format_bytes(done)} / {_format_bytes(total)} (%p%)"
            )
        else:
            self.progress.setRange(0, 0)  # indeterminate

    def _on_status(self, text: str) -> None:
        self.status_label.setText(text)

    def _on_finished(self, path: Any) -> None:
        self._downloaded_path = path
        self.progress.setValue(100)
        if getattr(sys, "frozen", False):
            self.status_label.setText(
                "Update downloaded. Restart & Apply will install it and relaunch."
            )
            self.restart_btn.setVisible(True)
            self.cancel_btn.setVisible(False)
            self.download_btn.setVisible(False)
        else:
            self.status_label.setText(
                "Download complete (dev mode — self-replace is disabled)."
            )
            self.download_btn.setVisible(False)

    def _on_failed(self, message: str) -> None:
        self.progress.setVisible(False)
        self.progress.setRange(0, 100)
        self.progress.setValue(0)
        self.status_label.setText(f"Update failed: {message}")
        self.download_btn.setEnabled(True)
        self.download_btn.setText("Retry Download")

    def _on_cancel(self) -> None:
        self._cancelled = True
        if self._worker is not None and self._worker.isRunning():
            self._worker.request_stop()
        self.reject()

    def _on_restart(self) -> None:
        if not getattr(sys, "frozen", False):
            self.status_label.setText(
                "Running from source — self-replace is disabled in dev mode."
            )
            return
        from bpm_court_autoscan import updater

        try:
            updater.apply_update_and_restart(app_dir())
        except Exception as exc:
            self.status_label.setText(f"Could not start the update: {exc}")
            return
        self.accept()

    def closeEvent(self, event: Any) -> None:
        if self._worker is not None and self._worker.isRunning():
            self._worker.request_stop()
            self._worker.wait(3000)
        super().closeEvent(event)


def _make_divider() -> QFrame:
    frame = QFrame()
    frame.setObjectName("Divider")
    frame.setFrameShape(QFrame.NoFrame)
    frame.setFixedHeight(1)
    return frame


def _make_form_label(text: str) -> QLabel:
    label = QLabel(text)
    label.setObjectName("FormLabel")
    return label
