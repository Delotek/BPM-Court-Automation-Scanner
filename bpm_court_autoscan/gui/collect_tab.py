"""Collect Briefs (NY) tab: left documents/scan panel, right Matched Cases, bottom actions."""

from __future__ import annotations

import tempfile
import time
from datetime import datetime
from pathlib import Path
from typing import Any, Callable

from PySide6 import QtGui
from PySide6.QtCore import QPoint, QSize, Qt, QTimer, QUrl, Signal, QItemSelectionModel
from PySide6.QtGui import (
    QColor,
    QDesktopServices,
    QIcon,
    QPainter,
    QPaintEvent,
    QPen,
    QPixmap,
)
from PySide6.QtSvg import QSvgRenderer
from PySide6.QtWidgets import (
    QApplication,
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

from bpm_court_autoscan.docket_list import load_docket_list
from bpm_court_autoscan.gui.responsive import scale_px
from bpm_court_autoscan.gui.theme import (
    TAG_DECISION_BG,
    TAG_DECISION_FG,
    TAG_MOTION_LIST_BG,
    TAG_MOTION_LIST_FG,
    TEXT_PRIMARY,
    TEXT_SECONDARY,
    mono_font,
    status_color,
)
from bpm_court_autoscan.gui.worker import (
    CollectorWorker,
    MonthBrowserWorker,
    make_fetch_months_worker,
    make_load_documents_worker,
    make_month_browser_worker,
    make_scan_worker,
)
from bpm_court_autoscan.store import setup_file_logging, get_file_logger
from bpm_court_autoscan.human_verification import MANUAL_VERIFICATION_REQUIRED_MESSAGE
from bpm_court_autoscan.motion_list import KIND_DECISION, KIND_MOTION_LIST, HandDown, MonthOption
from bpm_court_autoscan.reset import factory_reset
from bpm_court_autoscan.settings import default_settings_path
from bpm_court_autoscan.state import (
    get_retrieval,
    list_cached_month_keys,
    load_month_state,
    new_month_state,
    save_month_state,
    set_docket_done,
    state_file_path,
)
from bpm_court_autoscan.store import (
    HIT,
    ensure_dirs,
    resolve_log_dir,
    resolve_output_dir,
    sanitize_filename as store_sanitize_filename,
)

# --- Restyling constants for _ResetOptionsDialog ---
DIALOG_BG = "#141A23"
DIALOG_HEADER = "#1B232E"
DIALOG_CARD = "#161D27"
BORDER_SHADOW = "#2a3444"
EMERALD = "#10b981"
HOVER_EMERALD = "#34d399"
ICON_COLOR = "#93c5fd"
MUTED_TEXT = "#64748b"
BG_DISABLED = "#1d2530"
ACCENT_GREEN_TEXT = "#06281e"


def _make_scan_download_icon(enabled_color: str, disabled_color: str) -> QIcon:
    """16x16 download-arrow-into-tray SVG icon for the Scan & Download button."""

    def _svg(stroke: str) -> str:
        return (
            f'<svg xmlns="http://www.w3.org/2000/svg" width="16" height="16" '
            f'viewBox="0 0 16 16" fill="none">'
            f'<path d="M8 2.5v6.5m0 0L4.8 5.8M8 9l3.2-3.2" stroke="{stroke}" '
            f'stroke-width="1.6" stroke-linecap="round" stroke-linejoin="round"/>'
            f'<path d="M2.5 11v1.5A1.5 1.5 0 0 0 4 14h8a1.5 1.5 0 0 0 1.5-1.5V11" '
            f'stroke="{stroke}" stroke-width="1.6" stroke-linecap="round"/>'
            f"</svg>"
        )

    icon = QIcon()
    for mode, color in (
        (QIcon.Mode.Normal, enabled_color),
        (QIcon.Mode.Disabled, disabled_color),
    ):
        renderer = QSvgRenderer(_svg(color).encode())
        pixmap = QPixmap(16, 16)
        pixmap.fill(Qt.GlobalColor.transparent)
        painter = QPainter(pixmap)
        renderer.render(painter)
        painter.end()
        icon.addPixmap(pixmap, mode)
    return icon


def _format_month_key_for_display(month_key: str) -> str:
    return datetime.strptime(month_key, "%Y-%m").strftime("%B %Y")


def _format_duration(seconds: float) -> str:
    total = max(0, int(round(seconds)))
    mins, secs = divmod(total, 60)
    hours, mins = divmod(mins, 60)
    if hours > 0:
        return f"{hours}h {mins}m {secs}s"
    return f"{mins}m {secs}s"


class _NumericItem(QTableWidgetItem):
    """QTableWidgetItem that sorts numerically."""

    def __init__(self, value: int) -> None:
        super().__init__(str(value))
        self._value = value

    def __lt__(self, other: QTableWidgetItem) -> bool:
        if isinstance(other, _NumericItem):
            return self._value < other._value
        return super().__lt__(other)


def _expand_icon() -> QIcon:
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


class _EmptyStateTable(QTableWidget):
    """Table that draws a centered empty-state hint when it has no rows."""

    EMPTY_TEXT = "No documents"

    def paintEvent(self, event: QPaintEvent) -> None:
        super().paintEvent(event)
        if self.rowCount() > 0:
            return
        painter = QPainter(self.viewport())
        painter.setPen(QColor(TEXT_SECONDARY))
        top = self.horizontalHeader().height()
        area = self.viewport().rect().adjusted(0, top, 0, 0)
        painter.setFont(self.font())
        painter.drawText(
            area,
            Qt.AlignmentFlag.AlignCenter,
            self.EMPTY_TEXT,
        )
        painter.end()


class _ExpandedLogDialog(QDialog):
    """Modal dialog showing the full developer scan log in a larger view."""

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


class _ResetOptionsDialog(QDialog):
    """Modal dialog letting the user pick which data to clear or delete."""

    def __init__(
        self,
        month_key: str,
        cached_months: list[str],
        log_dir: Path,
        output_dir: Path,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self.setWindowTitle("Clear / Reset Options")
        self.setWindowFlags(
            self.windowFlags()
            | Qt.WindowType.FramelessWindowHint
            | Qt.WindowType.WindowStaysOnTopHint
        )
        self.setAttribute(Qt.WA_TranslucentBackground)
        self.setMinimumWidth(scale_px(520))

        self._drag_offset = QPoint()
        self._is_dragging = False
        self._header_height = scale_px(40)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)

        card = QFrame()
        card.setObjectName("DialogRootCard")
        card.setStyleSheet(
            f"""
            QFrame#DialogRootCard {{
                background-color: {DIALOG_BG};
                border: 1px solid {BORDER_SHADOW};
                border-radius: {scale_px(10)};
            }}
        """
        )
        root = QVBoxLayout(card)
        root.setContentsMargins(scale_px(20), scale_px(16), scale_px(20), scale_px(16))
        root.setSpacing(scale_px(10))

        title = QLabel("Choose what to clear or delete")
        title.setObjectName("DialogTitle")
        title.setWordWrap(True)
        root.addWidget(title)

        subtitle = QLabel(
            "Select the items you want to clear now. Downloaded brief PDFs and "
            "copied source PDFs in your output folder are never deleted."
        )
        subtitle.setObjectName("DialogSubtitle")
        subtitle.setWordWrap(True)
        root.addWidget(subtitle)

        checks = QVBoxLayout()
        checks.setSpacing(scale_px(10))

        self.chk_screen = QCheckBox("Clear screen (document list, Matched Cases, Scan Log)")
        self.chk_screen.setChecked(True)
        self._apply_custom_checkbox_style(self.chk_screen)
        checks.addWidget(self.chk_screen)

        self.chk_current_state = QCheckBox(
            f"Delete saved scan state for {month_key or 'the selected month'}"
            if month_key
            else "Delete saved scan state for the selected month"
        )
        self.chk_current_state.setEnabled(bool(month_key))
        self._apply_custom_checkbox_style(self.chk_current_state)
        checks.addWidget(self.chk_current_state)

        self.chk_all_state = QCheckBox(
            f"Delete ALL saved scan state ({len(cached_months)} month"
            f"{'s' if len(cached_months) != 1 else ''} cached)"
        )
        self.chk_all_state.setEnabled(bool(cached_months))
        self._apply_custom_checkbox_style(self.chk_all_state)
        checks.addWidget(self.chk_all_state)

        self.chk_logs = QCheckBox("Delete log files (later_check.csv, download logs)")
        self._apply_custom_checkbox_style(self.chk_logs)
        checks.addWidget(self.chk_logs)

        self.chk_screenshots = QCheckBox("Delete scan screenshots folder")
        self._apply_custom_checkbox_style(self.chk_screenshots)
        checks.addWidget(self.chk_screenshots)
        root.addLayout(checks)

        divider = QFrame()
        divider.setObjectName("Divider")
        divider.setFrameShape(QFrame.Shape.HLine)
        root.addWidget(divider)

        info_card = QFrame()
        info_card.setObjectName("InfoCard")
        info_layout = QHBoxLayout(info_card)
        info_layout.setContentsMargins(scale_px(12), scale_px(10), scale_px(12), scale_px(10))
        info_layout.setSpacing(scale_px(8))

        info_bullet = QLabel("ⓘ")
        info_bullet.setStyleSheet(
            f"color: {ICON_COLOR}; font-size: {scale_px(13)}px; background-color: transparent;"
        )
        info_bullet.setFixedSize(scale_px(16), scale_px(16))
        info_bullet.setAlignment(Qt.AlignmentFlag.AlignCenter)
        info_layout.addWidget(info_bullet)

        info_text = QLabel(
            "Downloaded brief PDFs and copied source PDFs are never deleted."
        )
        info_text.setWordWrap(True)
        info_text.setStyleSheet(
            f"color: {TEXT_SECONDARY}; font-size: {scale_px(11)}px; background-color: transparent;"
        )
        info_layout.addWidget(info_text, 1)
        root.addWidget(info_card)

        # --- Factory Reset danger section ---
        self.chk_factory_reset = QCheckBox("Factory Reset — restore app to fresh first-launch state")
        self._apply_custom_checkbox_style(self.chk_factory_reset)
        self.chk_factory_reset.toggled.connect(self._on_factory_reset_toggled)
        root.addWidget(self.chk_factory_reset)

        factory_sub = QLabel(
            "Clears all settings, court selection, saved scan state, logs, Later "
            "Check, Accuracy history, and saved browser profile."
        )
        factory_sub.setObjectName("DialogSubLabel")
        factory_sub.setWordWrap(True)
        factory_sub.setContentsMargins(scale_px(26), 0, 0, 0)
        root.addWidget(factory_sub)

        danger_card = QFrame()
        danger_card.setObjectName("DangerCard")
        danger_layout = QVBoxLayout(danger_card)
        danger_layout.setContentsMargins(scale_px(12), scale_px(10), scale_px(12), scale_px(10))
        danger_layout.setSpacing(scale_px(4))

        self.chk_factory_pdfs = QCheckBox(f"Also delete downloaded PDFs in {output_dir}")
        self.chk_factory_pdfs.setEnabled(False)
        self.chk_factory_pdfs.setChecked(False)
        self._apply_custom_checkbox_style(self.chk_factory_pdfs)
        danger_layout.addWidget(self.chk_factory_pdfs)

        danger_note = QLabel(
            "Use only if you want a completely clean slate. This cannot be undone."
        )
        danger_note.setObjectName("DialogSubLabel")
        danger_note.setWordWrap(True)
        danger_layout.addWidget(danger_note)
        root.addWidget(danger_card)

        root.addStretch(1)

        path_label = QLabel(f"Log folder: {log_dir}")
        path_label.setObjectName("PathLabel")
        path_label.setWordWrap(True)
        path_label.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        root.addWidget(path_label)

        buttons = QHBoxLayout()
        buttons.setSpacing(scale_px(10))
        buttons.addStretch(1)

        cancel_btn = QPushButton("Cancel")
        cancel_btn.setMinimumWidth(scale_px(90))
        cancel_btn.setFixedHeight(scale_px(34))
        cancel_btn.clicked.connect(self.reject)
        buttons.addWidget(cancel_btn)

        self.ok_btn = QPushButton("Apply")
        self.ok_btn.setObjectName("PrimaryButton")
        self.ok_btn.setMinimumWidth(scale_px(96))
        self.ok_btn.setFixedHeight(scale_px(34))
        self.ok_btn.setDefault(True)
        self.ok_btn.clicked.connect(self.accept)
        buttons.addWidget(self.ok_btn)
        root.addLayout(buttons)

        layout.addWidget(card)

        self._log_dir = log_dir
        self._output_dir = output_dir

    def log_dir_path(self) -> Path:
        return self._log_dir

    def output_dir_path(self) -> Path:
        return self._output_dir

    def _on_factory_reset_toggled(self, checked: bool) -> None:
        self.chk_factory_pdfs.setEnabled(checked)
        if not checked:
            self.chk_factory_pdfs.setChecked(False)
        self.ok_btn.setText("Reset Everything" if checked else "Apply")
        self.ok_btn.setObjectName("DangerButton" if checked else "PrimaryButton")
        style = self.ok_btn.style()
        style.unpolish(self.ok_btn)
        style.polish(self.ok_btn)

    def _apply_custom_checkbox_style(self, checkbox: QCheckBox) -> None:
        checkbox_size = scale_px(18)
        checkbox.setStyleSheet(
            f"""
            QCheckBox {{
                font-size: {scale_px(12)}px;
                color: {TEXT_PRIMARY};
                margin: {scale_px(2)}px 0;
                spacing: {scale_px(8)}px;
            }}
            QCheckBox::indicator {{
                width: {checkbox_size}px;
                height: {checkbox_size}px;
                border: 2px solid {BORDER_SHADOW};
                border-radius: {scale_px(4)}px;
                background-color: {DIALOG_CARD};
            }}
            QCheckBox::indicator:checked {{
                background-color: {EMERALD};
                border-color: {EMERALD};
                image: url({self._check_icon_path().replace("\\", "/")});
            }}
            QCheckBox::indicator:unchecked {{
                background-color: {DIALOG_CARD};
                border-color: {BORDER_SHADOW};
            }}
            QCheckBox::indicator:disabled {{
                background-color: {BG_DISABLED};
                border-color: {BORDER_SHADOW};
            }}
        """
        )

    def _check_icon_path(self) -> str:
        if getattr(self, "_check_icon_file", None) is not None:
            return str(self._check_icon_file)
        svg = (
            '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24">'
            '<path fill="none" stroke="#ffffff" stroke-width="3" '
            'stroke-linecap="round" stroke-linejoin="round" '
            'd="M5 12.5l4.5 4.5L19 7.5"/></svg>'
        )
        renderer = QSvgRenderer(svg.encode())
        pixmap = QPixmap(scale_px(14), scale_px(14))
        pixmap.fill(Qt.GlobalColor.transparent)
        painter = QPainter(pixmap)
        renderer.render(painter)
        painter.end()
        icon_dir = Path(tempfile.gettempdir()) / "bpm_court_autoscan_icons"
        icon_dir.mkdir(exist_ok=True)
        self._check_icon_file = icon_dir / "checkmark.png"
        pixmap.save(str(self._check_icon_file), "PNG")
        return str(self._check_icon_file)

    def mousePressEvent(self, event: QtGui.QMouseEvent) -> None:
        if event.button() == Qt.MouseButton.LeftButton and not self._is_dragging:
            if event.position().y() <= self._header_height:
                self._drag_offset = (
                    event.globalPosition().toPoint() - self.frameGeometry().topLeft()
                )
                self._is_dragging = True
        super().mousePressEvent(event)

    def mouseMoveEvent(self, event: QtGui.QMouseEvent) -> None:
        if event.buttons() & Qt.MouseButton.LeftButton and self._is_dragging:
            self.move(event.globalPosition().toPoint() - self._drag_offset)
        super().mouseMoveEvent(event)

    def mouseReleaseEvent(self, event: QtGui.QMouseEvent) -> None:
        self._is_dragging = False
        super().mouseReleaseEvent(event)

    def selected_options(self) -> dict[str, bool]:
        return {
            "screen": self.chk_screen.isChecked(),
            "current_state": self.chk_current_state.isChecked(),
            "all_state": self.chk_all_state.isChecked(),
            "logs": self.chk_logs.isChecked(),
            "screenshots": self.chk_screenshots.isChecked(),
            "factory_reset": self.chk_factory_reset.isChecked(),
            "factory_delete_pdfs": self.chk_factory_pdfs.isChecked(),
        }


class CollectTab(QWidget):
    """Main collection tab combining the handdown document list, scan progress, and Matched Cases."""

    months_fetched = Signal(int)
    LOG_SEPARATOR = "--------------------------------------------------"

    def __init__(
        self,
        config: dict[str, Any],
        on_status: Callable[[str], None],
        on_state_changed: Callable[[], None] | None = None,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self.config = config
        self._on_status = self._capture_status(on_status)
        self._on_state_changed = on_state_changed

        self._months: list[MonthOption] = []
        self._documents: list[HandDown] = []
        self._current_month_key: str = ""
        self._state: dict[str, Any] = new_month_state("")
        self._manual_dockets: list[str] | None = None
        self._worker: CollectorWorker | None = None
        self._month_browser_worker: MonthBrowserWorker | None = None
        self._expanded_log_dialog: _ExpandedLogDialog | None = None

        self._connect_state: str = "idle"  # idle | connecting | connected | failed
        self._active_mode: str = "idle"
        self._retrieval_running: bool = False
        self._run_started_at: float | None = None
        self._last_elapsed_seconds: float = 0.0
        self._cases_done: int = 0
        self._cases_total: int = 0
        self._current_docket_text: str = ""
        self._last_stop_reason: str = ""
        self._last_verification_stop_detail: str = ""
        self._last_status_message: str = ""
        self._verification_label: str = "Waiting for verification"
        self._active_scan_docs: set[str] = set()
        self._last_scan_docs: set[str] = set()

        self._elapsed_timer = QTimer(self)
        self._elapsed_timer.setInterval(1000)
        self._elapsed_timer.timeout.connect(self._tick_elapsed_time)

        self._spinner_frames = ("⠋", "⠙", "⠹", "⠸", "⠼", "⠴", "⠦", "⠧", "⠇", "⠏")
        self._spinner_index = 0
        self._spinner_timer = QTimer(self)
        self._spinner_timer.setInterval(120)
        self._spinner_timer.timeout.connect(self._tick_spinner)

        self._build_ui()
        self._load_cached_months_from_local_storage()
        self._refresh_scan_progress_panel()

    def _capture_status(self, on_status: Callable[[str], None]) -> Callable[[str], None]:
        def wrapper(message: str) -> None:
            self._last_status_message = message
            on_status(message)

        return wrapper

    def set_retrieval_phase(self, running: bool) -> None:
        """Set the retrieval phase flag from the Connect worker signal.

        The GUI distinguishes "retrieval running" from "idle connected"
        so it can control on-demand month fetching and status display.
        """
        self._retrieval_running = running

    def _load_cached_months_from_local_storage(self) -> None:
        """Populate the month dropdown from cached state files at startup."""
        paths = ensure_dirs(self.config)
        month_keys = list_cached_month_keys(paths["state_dir"])
        if not month_keys:
            return
        self._months = [
            MonthOption(
                label=_format_month_key_for_display(key),
                year=int(key[:4]),
                month=int(key[5:7]),
            )
            for key in month_keys
        ]
        self.month_combo.blockSignals(True)
        for month in self._months:
            self.month_combo.addItem(month.label.title())
        self.month_combo.setCurrentIndex(-1)
        self.month_combo.blockSignals(False)
        self.open_month_btn.setEnabled(bool(self._months))
        self._reset_month_selection()
        self.append_log(
            f"Loaded {len(self._months)} cached month(s) from local storage.",
            "INFO",
        )

    def _build_ui(self) -> None:
        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(10)

        self.splitter = QSplitter(Qt.Orientation.Horizontal)
        self.splitter.setHandleWidth(12)
        self.splitter.addWidget(self._build_left_column())
        self.splitter.addWidget(self._build_right_panel())
        self.splitter.setStretchFactor(0, 38)
        self.splitter.setStretchFactor(1, 62)
        self.splitter.setCollapsible(0, True)
        self.splitter.setCollapsible(1, False)
        self.splitter.setChildrenCollapsible(False)
        root.addWidget(self.splitter, 1)

    def _build_left_column(self) -> QWidget:
        container = QWidget()
        col_layout = QVBoxLayout(container)
        col_layout.setContentsMargins(0, 0, 0, 0)
        col_layout.setSpacing(10)

        # Top card: Step 2, Month row, Summary strip, Document table, Step 3, Scan controls
        panel = QFrame()
        panel.setObjectName("PanelFrame")
        layout = QVBoxLayout(panel)
        layout.setContentsMargins(14, 12, 14, 12)
        layout.setSpacing(8)

        # Step 2 guide pill
        step2_row = QHBoxLayout()
        step2_row.setContentsMargins(0, 0, 0, 0)
        self.step2_pill = QLabel("2. Select the month and year assigned to you")
        self.step2_pill.setObjectName("StepGuidePill")
        self.step2_pill.setTextInteractionFlags(Qt.TextInteractionFlag.NoTextInteraction)
        self.step2_pill.setWordWrap(True)
        self.step2_pill.setSizePolicy(QSizePolicy.Policy.Preferred, QSizePolicy.Policy.Fixed)
        step2_row.addWidget(self.step2_pill, 1)
        layout.addLayout(step2_row)

        # Month row
        month_row = QHBoxLayout()
        month_row.setSpacing(8)
        month_lbl = QLabel("Month:")
        month_lbl.setObjectName("SecondaryLabel")
        month_row.addWidget(month_lbl)

        self.month_combo = QComboBox()
        self.month_combo.setSizeAdjustPolicy(
            QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon
        )
        self.month_combo.setMinimumContentsLength(12)
        self.month_combo.setMinimumWidth(140)
        self.month_combo.setMaxVisibleItems(10)
        self.month_combo.setStyleSheet("QComboBox { combobox-popup: 0; }")
        self.month_combo.setPlaceholderText("Select Month & Year...")
        self.month_combo.currentIndexChanged.connect(self._on_month_changed)
        month_row.addWidget(self.month_combo, 1)

        self.open_month_btn = QPushButton("Open Site")
        self.open_month_btn.setSizePolicy(QSizePolicy.Policy.Minimum, QSizePolicy.Policy.Fixed)
        self.open_month_btn.setEnabled(False)
        self.open_month_btn.setToolTip("Open the selected month in the open Google Chrome window.")
        self.open_month_btn.clicked.connect(self.open_selected_month_online)
        month_row.addWidget(self.open_month_btn)
        layout.addLayout(month_row)

        # Summary strip banner
        summary_strip = QFrame()
        summary_strip.setObjectName("SummaryStrip")
        summary_strip.setSizePolicy(QSizePolicy.Policy.Preferred, QSizePolicy.Policy.Fixed)
        summary_layout = QHBoxLayout(summary_strip)
        summary_layout.setContentsMargins(10, 6, 10, 6)
        self.doc_summary_label = QLabel(
            "📄  0 documents • 0 motion lists • 0 decision lists • 0 dockets to check"
        )
        self.doc_summary_label.setObjectName("SecondaryLabel")
        self.doc_summary_label.setWordWrap(True)
        summary_layout.addWidget(self.doc_summary_label)
        layout.addWidget(summary_strip)

        # Documents table (flexibly fills remaining height inside panel without overlapping footer)
        self.doc_table = _EmptyStateTable(0, 4)
        self.doc_table.setHorizontalHeaderLabels(["Date", "Type", "Document", "Status"])
        self.doc_table.setSizePolicy(
            QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding
        )
        self.doc_table.setSelectionBehavior(QTableWidget.SelectionBehavior.SelectRows)
        self.doc_table.setSelectionMode(QTableWidget.SelectionMode.MultiSelection)
        self.doc_table.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        self.doc_table.setAlternatingRowColors(True)
        self.doc_table.setWordWrap(False)
        self.doc_table.setTextElideMode(Qt.TextElideMode.ElideMiddle)
        self.doc_table.setHorizontalScrollMode(QTableWidget.ScrollMode.ScrollPerPixel)
        self.doc_table.verticalHeader().setVisible(False)
        doc_header = self.doc_table.horizontalHeader()
        doc_header.setMinimumSectionSize(32)
        doc_header.setSectionResizeMode(0, QHeaderView.ResizeMode.ResizeToContents)
        doc_header.setSectionResizeMode(1, QHeaderView.ResizeMode.Fixed)
        self.doc_table.setColumnWidth(1, scale_px(100))
        doc_header.setSectionResizeMode(2, QHeaderView.ResizeMode.Stretch)
        doc_header.setSectionResizeMode(3, QHeaderView.ResizeMode.ResizeToContents)
        doc_header.setStretchLastSection(True)
        layout.addWidget(self.doc_table, 1)
        self.doc_table.itemSelectionChanged.connect(self._on_selection_changed)
        self.doc_table.cellDoubleClicked.connect(self._on_doc_double_clicked)

        # Step 3 guide pill
        step3_row = QHBoxLayout()
        step3_row.setContentsMargins(0, 2, 0, 0)
        self.step3_pill = QLabel(
            "3. Select the day and type to collect from the table, then start the scan"
        )
        self.step3_pill.setObjectName("StepGuidePill")
        self.step3_pill.setTextInteractionFlags(Qt.TextInteractionFlag.NoTextInteraction)
        self.step3_pill.setWordWrap(True)
        self.step3_pill.setSizePolicy(QSizePolicy.Policy.Preferred, QSizePolicy.Policy.Fixed)
        step3_row.addWidget(self.step3_pill, 1)
        layout.addLayout(step3_row)

        # Scan buttons row
        btn_row = QHBoxLayout()
        btn_row.setSpacing(8)
        self.start_scan_btn = QPushButton("Scan && Download")
        self.start_scan_btn.setObjectName("PrimaryButton")
        self.start_scan_btn.setIcon(
            _make_scan_download_icon(ACCENT_GREEN_TEXT, MUTED_TEXT)
        )
        self.start_scan_btn.setIconSize(QSize(16, 16))
        self.start_scan_btn.setSizePolicy(QSizePolicy.Policy.Minimum, QSizePolicy.Policy.Fixed)
        self.start_scan_btn.setEnabled(False)
        self.start_scan_btn.clicked.connect(self.start_scan)
        btn_row.addWidget(self.start_scan_btn)

        self.stop_btn = QPushButton("☐  Stop")
        self.stop_btn.setSizePolicy(QSizePolicy.Policy.Minimum, QSizePolicy.Policy.Fixed)
        self.stop_btn.setEnabled(False)
        self.stop_btn.clicked.connect(self.stop_active_worker)
        btn_row.addWidget(self.stop_btn)

        self.rescan_check = QCheckBox("Re-scan (verify)")
        btn_row.addWidget(self.rescan_check)

        btn_row.addStretch()
        self.load_docket_list_btn = QPushButton("Load docket list")
        self.load_docket_list_btn.setSizePolicy(QSizePolicy.Policy.Minimum, QSizePolicy.Policy.Fixed)
        self.load_docket_list_btn.clicked.connect(self.on_load_manual_dockets)
        btn_row.addWidget(self.load_docket_list_btn)
        layout.addLayout(btn_row)

        # Internal state-tracking widgets kept unparented so the old bottom progress strip is removed
        self.progress_count_label = QLabel("0 of 1")
        self.progress_bar = QProgressBar()
        self.progress_bar.setRange(0, 1)
        self.progress_bar.setValue(0)
        self.detail_progress_bar = QProgressBar()
        self.detail_progress_bar.setRange(0, 1)
        self.detail_progress_bar.setValue(0)
        self.progress_docket_label = QLabel("Idle")

        col_layout.addWidget(panel, 1)

        # Bottom card: Scan Progress dashboard (compact, fixed-height)
        self.log_card = QFrame()
        self.log_card.setObjectName("LogCard")
        self.log_card.setSizePolicy(
            QSizePolicy.Policy.Preferred, QSizePolicy.Policy.Maximum
        )
        card_layout = QVBoxLayout(self.log_card)
        card_layout.setContentsMargins(12, 10, 12, 10)
        card_layout.setSpacing(6)

        # 1. Header row: Title • Dot • Status  ---stretch---  0 of 0 cases done • 0%  [↗]
        log_hdr = QHBoxLayout()
        log_hdr.setContentsMargins(0, 0, 0, 0)
        log_hdr.setSpacing(6)

        self.scan_progress_title = QLabel("Scan Progress")
        self.scan_progress_title.setStyleSheet(
            f"color: {TEXT_PRIMARY}; font-weight: 600; font-size: 12px; background: transparent;"
        )
        log_hdr.addWidget(self.scan_progress_title)

        self.scan_status_dot = QFrame()
        self.scan_status_dot.setFixedSize(8, 8)
        self.scan_status_dot.setStyleSheet(
            "background-color: #64748b; border-radius: 4px; border: none;"
        )
        log_hdr.addWidget(self.scan_status_dot, 0, Qt.AlignmentFlag.AlignVCenter)

        self.scan_status_label = QLabel("Idle")
        self.scan_status_label.setStyleSheet(
            "color: #94a3b8; font-weight: 600; font-size: 11px; background: transparent;"
        )
        log_hdr.addWidget(self.scan_status_label)

        log_hdr.addStretch(1)

        # Inline progress text on the right side of the header
        self.detail_progress_caption = QLabel("0 of 0 cases done • 0%")
        self.detail_progress_caption.setStyleSheet(
            "color: #94a3b8; font-size: 11px; background: transparent;"
        )
        log_hdr.addWidget(self.detail_progress_caption, 0, Qt.AlignmentFlag.AlignVCenter)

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
        log_hdr.addWidget(self.expand_log_btn, 0, Qt.AlignmentFlag.AlignVCenter)
        card_layout.addLayout(log_hdr)

        # 2. Compact single-line Current Activity box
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

        self.current_activity_label = QLabel(
            "<span style='color:#e2e8f0; font-weight:600;'>Current Activity:</span> "
            "<span style='color:#94a3b8;'>Waiting to start...</span>"
        )
        self.current_activity_label.setTextFormat(Qt.TextFormat.RichText)
        self.current_activity_label.setWordWrap(False)
        self.current_activity_label.setStyleSheet(
            "font-size: 11px; background: transparent; border: none;"
        )
        activity_layout.addWidget(self.current_activity_label)
        card_layout.addWidget(activity_card)

        # 3. 2x2 pipeline checklist (clean, even spacing)
        steps_container = QGridLayout()
        steps_container.setContentsMargins(2, 2, 2, 2)
        steps_container.setHorizontalSpacing(14)
        steps_container.setVerticalSpacing(3)
        self._step_labels: list[QLabel] = []
        default_steps = (
            "Docket list loaded (0 cases)",
            "Checking cases (0/0)",
            "Finding target PDFs",
            "Downloading PDFs (0 saved)",
        )
        for i, text in enumerate(default_steps):
            lbl = QLabel(text)
            lbl.setWordWrap(True)
            lbl.setStyleSheet(
                "color: #64748b; font-size: 11px; background: transparent;"
            )
            steps_container.addWidget(lbl, i // 2, i % 2)
            self._step_labels.append(lbl)
        card_layout.addLayout(steps_container)

        # 4. Bottom 4 metric pills row (compact single-line height)
        pills_row = QHBoxLayout()
        pills_row.setContentsMargins(0, 2, 0, 0)
        pills_row.setSpacing(6)

        pill_specs = (
            ("pill_briefs", "0 BPM",
             "0 Briefs   0 Pleadings   0 Motions",
             "#112b26", "#1d4d42", "#34d399", "600"),
            ("pill_scanned", "0 No Match",
             "Cases without a match: No BPM Documents Found, No Records Found, or Error",
             "#1c2432", "#2b3648", "#cbd5e1", "500"),
            ("pill_remaining", "0 Left",
             "Cases remaining to process",
             "#292218", "#4a3b22", "#fbbf24", "600"),
            ("pill_elapsed", "0m 0s",
             "Elapsed processing time",
             "#1a212e", "#2a3444", "#94a3b8", "500"),
        )
        for attr, text, tip, bg, border, fg, weight in pill_specs:
            pill = QLabel(text)
            pill.setAlignment(Qt.AlignmentFlag.AlignCenter)
            pill.setFixedHeight(28)
            pill.setToolTip(tip)
            pill.setStyleSheet(
                f"background-color: {bg}; border: 1px solid {border}; "
                f"border-radius: 5px; color: {fg}; font-weight: {weight}; "
                "font-size: 11px; padding: 0px 8px;"
            )
            setattr(self, attr, pill)
            pills_row.addWidget(pill, 1)

        card_layout.addLayout(pills_row)

        # Hidden backing QPlainTextEdit keeps full developer log + Ctrl+L shortcut intact
        self.scan_log = QPlainTextEdit()
        self.scan_log.setObjectName("ScanLog")
        self.scan_log.setReadOnly(True)
        self.scan_log.setFont(mono_font(9))
        self.scan_log.setMaximumBlockCount(2000)
        self.scan_log.setVisible(False)
        card_layout.addWidget(self.scan_log)

        # Wire up persistent rotating file logging (H2)
        setup_file_logging(self.config)
        self._file_logger = get_file_logger()

        col_layout.addWidget(self.log_card, 0)
        return container

    def _build_right_panel(self) -> QFrame:
        panel = QFrame()
        panel.setObjectName("PanelFrame")
        layout = QVBoxLayout(panel)
        layout.setContentsMargins(14, 12, 14, 12)
        layout.setSpacing(10)

        # 1. Search bar row
        top_row = QHBoxLayout()
        top_row.setSpacing(8)

        self.search_edit = QLineEdit()
        self.search_edit.setMinimumWidth(110)
        self.search_edit.setPlaceholderText("🔍  Search Case #, caption, or document title...")
        self.search_edit.textChanged.connect(self._refresh_hit_table)
        top_row.addWidget(self.search_edit, 1)

        layout.addLayout(top_row)
        self.top_row = top_row

        # 2. Action toolbar row (placed ABOVE the Matched Cases table)
        action_row = QHBoxLayout()
        action_row.setSpacing(4)

        self.open_pdfs_btn = QPushButton("Open Folder")
        self.open_pdfs_btn.setToolTip("Open output folder")
        self.open_pdfs_btn.setSizePolicy(
            QSizePolicy.Policy.Preferred, QSizePolicy.Policy.Fixed
        )
        self.open_pdfs_btn.clicked.connect(self.open_output_folder)
        action_row.addWidget(self.open_pdfs_btn)

        self.scan_selected_btn = QPushButton("Re-scan Selected")
        self.scan_selected_btn.setToolTip(
            "Re-scan and download the checked or selected case(s)"
        )
        self.scan_selected_btn.setSizePolicy(
            QSizePolicy.Policy.Preferred, QSizePolicy.Policy.Fixed
        )
        self.scan_selected_btn.setEnabled(False)
        self.scan_selected_btn.clicked.connect(self.scan_selected_cases)
        action_row.addWidget(self.scan_selected_btn)

        self.copy_case_btn = QPushButton("Copy Case #")
        self.copy_case_btn.setToolTip("Copy Case # of selected rows")
        self.copy_case_btn.setSizePolicy(
            QSizePolicy.Policy.Preferred, QSizePolicy.Policy.Fixed
        )
        self.copy_case_btn.clicked.connect(self.copy_selected_case)
        action_row.addWidget(self.copy_case_btn)

        for button in (
            self.open_pdfs_btn,
            self.scan_selected_btn,
            self.copy_case_btn,
        ):
            button.setProperty("compactToolbar", True)

        layout.addLayout(action_row)
        self.action_row = action_row

        # 3. Matched Cases table
        self.hit_table = QTableWidget(0, 7)
        self.hit_table.setHorizontalHeaderLabels(
            ["⇅", "#", "Done", "Date", "Case #", "Target PDFs", "Target Documents"]
        )
        self.hit_table.setSelectionBehavior(QTableWidget.SelectionBehavior.SelectRows)
        self.hit_table.setSelectionMode(QTableWidget.SelectionMode.ExtendedSelection)
        self.hit_table.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        self.hit_table.setAlternatingRowColors(True)
        self.hit_table.setSortingEnabled(False)
        self.hit_table.setWordWrap(False)
        self.hit_table.setTextElideMode(Qt.TextElideMode.ElideMiddle)
        self.hit_table.setHorizontalScrollMode(QTableWidget.ScrollMode.ScrollPerPixel)
        self.hit_table.verticalHeader().setVisible(False)
        hit_hdr = self.hit_table.horizontalHeader()
        hit_hdr.setMinimumSectionSize(32)
        hit_hdr.setSectionResizeMode(0, QHeaderView.ResizeMode.ResizeToContents)
        hit_hdr.setSectionResizeMode(1, QHeaderView.ResizeMode.ResizeToContents)
        hit_hdr.setSectionResizeMode(2, QHeaderView.ResizeMode.ResizeToContents)
        hit_hdr.setSectionResizeMode(3, QHeaderView.ResizeMode.ResizeToContents)
        hit_hdr.setSectionResizeMode(4, QHeaderView.ResizeMode.ResizeToContents)
        hit_hdr.setSectionResizeMode(5, QHeaderView.ResizeMode.ResizeToContents)
        hit_hdr.setStretchLastSection(True)
        hit_hdr.setSectionResizeMode(6, QHeaderView.ResizeMode.Stretch)
        self.hit_table.itemSelectionChanged.connect(self._update_detail_strip)
        self.hit_table.itemChanged.connect(self._on_hit_item_changed)
        self.hit_table.cellDoubleClicked.connect(self._on_hit_double_clicked)
        layout.addWidget(self.hit_table, 1)

        # 4. Preview hint banner (anchored at the bottom of the right panel)
        detail_frame = QFrame()
        detail_frame.setObjectName("HintBanner")
        detail_layout = QVBoxLayout(detail_frame)
        detail_layout.setContentsMargins(12, 8, 12, 8)
        self.detail_label = QLabel(
            "ⓘ  Click a row above to view full Case Caption & Target Document titles"
        )
        self.detail_label.setObjectName("InfoBanner")
        self.detail_label.setWordWrap(True)
        self.detail_label.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        detail_layout.addWidget(self.detail_label)
        layout.addWidget(detail_frame)

        return panel

    # --- Helpers & logging ---

    def _current_elapsed_seconds(self) -> float:
        if self._run_started_at is not None:
            return max(0.0, time.monotonic() - self._run_started_at)
        return self._last_elapsed_seconds

    def _tick_elapsed_time(self) -> None:
        self._refresh_scan_progress_panel()

    def _tick_spinner(self) -> None:
        self._spinner_index = (self._spinner_index + 1) % len(self._spinner_frames)
        self._update_active_doc_status_cells()
        self._refresh_scan_progress_panel()

    def _start_run_tracking(self, mode: str) -> None:
        self._active_mode = mode
        self._run_started_at = time.monotonic()
        self._last_elapsed_seconds = 0.0
        self._cases_done = 0
        self._cases_total = 0
        self._current_docket_text = ""
        self._last_stop_reason = ""
        self._last_verification_stop_detail = ""
        if not self._elapsed_timer.isActive():
            self._elapsed_timer.start()
        if not self._spinner_timer.isActive():
            self._spinner_timer.start()
        self._refresh_scan_progress_panel()

    def _final_mode_for_summary(self, summary: Any) -> str:
        if not getattr(summary, "stopped", False):
            return "done"
        stop_reason = getattr(summary, "stop_reason", "") or ""
        if stop_reason == "verification":
            self._last_stop_reason = "verification"
            self._last_verification_stop_detail = (
                getattr(summary, "status", "") or self._last_status_message or ""
            )
            return "error"
        self._last_stop_reason = "user"
        self._last_verification_stop_detail = ""
        return "stopped"

    def _finish_run_tracking(self, final_mode: str) -> None:
        if self._run_started_at is not None:
            self._last_elapsed_seconds = max(0.0, time.monotonic() - self._run_started_at)
            self._run_started_at = None
        if self._elapsed_timer.isActive():
            self._elapsed_timer.stop()
        if self._spinner_timer.isActive():
            self._spinner_timer.stop()
        self._spinner_index = 0
        self._active_mode = final_mode
        self._active_scan_docs.clear()
        self._refresh_scan_progress_panel()

    def _extracted_docket_count(self) -> int:
        if self._manual_dockets is not None:
            return len(self._manual_dockets)
        seen: set[str] = set()
        for doc_info in self._state.get("documents", {}).values():
            for docket in doc_info.get("dockets", []) or []:
                d = str(docket).strip()
                if d:
                    seen.add(d)
        results = self._state.get("results", {})
        if seen:
            return max(len(seen), len(results))
        return len(results)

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

    def _selected_doc_filenames(self) -> list[str]:
        selected_rows = sorted(
            {idx.row() for idx in self.doc_table.selectionModel().selectedRows()}
        )
        filenames: list[str] = []
        for row in selected_rows:
            item = self.doc_table.item(row, 2)
            if item:
                name = item.text().strip()
                if name:
                    filenames.append(name)
        return filenames

    def _selected_doc_dockets(self) -> list[str] | None:
        """Return dockets in exact document order for the selected document(s).

        Returns None when no document row is selected and no manual list is loaded.
        """
        selected_docs = self._selected_doc_filenames()
        if not selected_docs:
            return list(self._manual_dockets) if self._manual_dockets else None
        docs_map = self._state.get("documents", {})
        ordered_dockets: list[str] = []
        seen: set[str] = set()
        for fname in selected_docs:
            doc_info = docs_map.get(fname, {})
            for d in doc_info.get("dockets", []) or []:
                ds = str(d).strip()
                if ds and ds not in seen:
                    seen.add(ds)
                    ordered_dockets.append(ds)
        return ordered_dockets

    def _refresh_scan_progress_panel(self) -> None:
        selected_docs = self._selected_doc_filenames()
        docs_map = self._state.get("documents", {})
        results = self._state.get("results", {})
        is_running = self._active_mode in {"scanning", "downloading", "verification"}

        # Use the active scan's documents while running so clicking another row
        # mid-scan does not mix live counts with a different document.
        scope_docs = (
            sorted(self._active_scan_docs)
            if is_running and self._active_scan_docs
            else selected_docs
        )

        # Collect dockets belonging to the scoped document(s)
        doc_dockets: set[str] = set()
        for fname in scope_docs:
            doc_info = docs_map.get(fname, {})
            for d in doc_info.get("dockets", []) or []:
                ds = str(d).strip()
                if ds:
                    doc_dockets.add(ds)

        # Always keep the header title compact so it never pushes the status row
        self.scan_progress_title.setText("Scan Progress")

        if len(scope_docs) == 1:
            fname = scope_docs[0]
            info = docs_map.get(fname, {})
            date_str = str(info.get("date", "") or "").strip().title()
            kind_label = (
                "Decision list"
                if info.get("kind") == KIND_DECISION
                else "Motion list"
            )
            doc_label = f"{date_str} {kind_label}" if date_str else f"{kind_label} loaded"
        elif len(scope_docs) > 1:
            kinds = {docs_map.get(fname, {}).get("kind") for fname in scope_docs}
            if kinds == {KIND_DECISION}:
                doc_label = "Decision list loaded"
            elif kinds == {KIND_MOTION_LIST}:
                doc_label = "Motion list loaded"
            else:
                doc_label = f"{len(scope_docs)} documents loaded"
        elif self._manual_dockets:
            doc_label = "Manual list loaded"
        else:
            doc_label = "Docket list loaded"

        viewing_historical_partial = False

        if is_running and self._cases_total > 0:
            # Active scan/download in progress
            extracted_total = (
                len(doc_dockets)
                if doc_dockets
                else (len(self._manual_dockets) if self._manual_dockets else self._cases_total)
            )
            selected_results = (
                {d: r for d, r in results.items() if d in doc_dockets}
                if doc_dockets
                else dict(results)
            )
            total_cases = self._cases_total
            checked_cases = self._cases_done
            remaining_cases = max(0, total_cases - checked_cases)
            briefs_found = sum(
                1 for info in selected_results.values() if info.get("status") == HIT
            )
            unmatched_count = sum(
                1
                for info in selected_results.values()
                if info.get("status") in {"NO_BRIEF", "NOT_FOUND", "ERROR"}
            )
            mode = self._active_mode
        elif not selected_docs:
            # Nothing selected and idle: keep the real overall status badge
            # accurate (e.g., Completed / Stopped / Error / Idle) without
            # displaying a specific document's counts unless a manual list is loaded.
            if self._manual_dockets:
                extracted_total = len(self._manual_dockets)
                selected_results = {
                    d: r for d, r in results.items() if d in set(self._manual_dockets)
                }
                total_cases = extracted_total
                checked_cases = len(selected_results)
                remaining_cases = max(0, total_cases - checked_cases)
                briefs_found = sum(
                    1 for info in selected_results.values() if info.get("status") == HIT
                )
                unmatched_count = sum(
                    1
                    for info in selected_results.values()
                    if info.get("status") in {"NO_BRIEF", "NOT_FOUND", "ERROR"}
                )
            else:
                extracted_total = 0
                selected_results = {}
                total_cases = 0
                checked_cases = 0
                remaining_cases = 0
                briefs_found = 0
                unmatched_count = 0
            mode = self._active_mode
        elif selected_docs and not doc_dockets:
            # Selected document has not been scanned yet -> Idle
            extracted_total = 0
            selected_results = {}
            total_cases = 0
            checked_cases = 0
            remaining_cases = 0
            briefs_found = 0
            unmatched_count = 0
            mode = "idle"
        else:
            # Selected document has saved results
            extracted_total = len(doc_dockets)
            selected_results = {d: r for d, r in results.items() if d in doc_dockets}
            total_cases = max(len(doc_dockets), len(selected_results))
            checked_cases = len(selected_results)
            remaining_cases = max(0, total_cases - checked_cases)
            briefs_found = sum(
                1 for info in selected_results.values() if info.get("status") == HIT
            )
            unmatched_count = sum(
                1
                for info in selected_results.values()
                if info.get("status") in {"NO_BRIEF", "NOT_FOUND", "ERROR"}
            )
            if total_cases > 0 and remaining_cases == 0:
                mode = "done"
            elif checked_cases > 0:
                mode = "stopped"
                viewing_historical_partial = (
                    set(selected_docs) != self._last_scan_docs
                    or self._active_mode != "stopped"
                )
            else:
                mode = "idle"

        pct = int(round((checked_cases / total_cases) * 100)) if total_cases > 0 else 0
        elapsed_sec = self._current_elapsed_seconds() if mode != "idle" else 0.0
        frame = self._spinner_frames[self._spinner_index]

        # Header status badge
        if mode == "scanning":
            dot_color = "#10b981"
            status_color_hex = "#34d399"
            status_text = f"{frame} Scanning ({pct}%)"
        elif mode == "downloading":
            dot_color = "#10b981"
            status_color_hex = "#34d399"
            status_text = f"{frame} Downloading ({pct}%)"
        elif mode == "done":
            dot_color = "#10b981"
            status_color_hex = "#34d399"
            status_text = "Completed (100%)" if total_cases > 0 else "Completed"
        elif mode == "verification":
            dot_color = "#f59e0b"
            status_color_hex = "#fbbf24"
            status_text = f"{frame} {self._verification_label} ({pct}%)"
        elif mode == "stopped":
            dot_color = "#f59e0b"
            status_color_hex = "#fbbf24"
            status_text = f"Stopped ({pct}%)" if total_cases > 0 else "Stopped"
        elif mode == "error":
            dot_color = "#ef4444"
            status_color_hex = "#f87171"
            status_text = "Error"
        else:
            dot_color = "#64748b"
            status_color_hex = "#94a3b8"
            status_text = "Idle"

        self.scan_status_dot.setStyleSheet(
            f"background-color: {dot_color}; border-radius: 4px; border: none;"
        )
        self.scan_status_label.setText(status_text)
        self.scan_status_label.setStyleSheet(
            f"color: {status_color_hex}; font-weight: 600; font-size: 11px; background: transparent;"
        )

        # Progress bar + caption
        self.detail_progress_bar.setMaximum(max(total_cases, 1))
        self.detail_progress_bar.setValue(checked_cases if total_cases > 0 else 0)

        eta_suffix = ""
        if mode in {"scanning", "downloading"} and checked_cases > 0 and remaining_cases > 0 and elapsed_sec > 0:
            avg_per_case = elapsed_sec / checked_cases
            eta_suffix = f" (Est. {_format_duration(avg_per_case * remaining_cases)} remaining)"
        self.detail_progress_caption.setText(
            f"{checked_cases} of {total_cases} cases done • {pct}%{eta_suffix}"
        )

        # Current Activity box (one short plain-language line)
        docket = self._current_docket_text.strip()
        if mode == "scanning":
            if docket:
                activity_body = f"Checking {docket} — finding target PDFs..."
            else:
                activity_body = "Connecting to NYSCEF case search..."
        elif mode == "downloading":
            saved_now = sum(
                len(info.get("downloaded_files") or [])
                for info in selected_results.values()
            )
            if docket:
                activity_body = f"Checking {docket} — downloading PDFs ({saved_now} saved)..."
            else:
                activity_body = f"Downloading PDFs ({saved_now} saved)..."
        elif mode == "done":
            if total_cases > 0:
                activity_body = (
                    f"Done. {checked_cases} case(s) checked, {briefs_found} matched."
                )
            else:
                activity_body = "Last scan completed. Select a document to view its details."
        elif mode == "verification":
            activity_body = (
                f"{self._verification_label} — complete it in the open Google Chrome window."
            )
        elif mode == "stopped":
            if viewing_historical_partial:
                activity_body = f"Stopped at {checked_cases}/{total_cases} — {remaining_cases} case(s) left."
            elif self._last_stop_reason == "verification":
                activity_body = self._last_verification_stop_detail or (
                    f"Stopped while {self._verification_label.lower()}. Progress saved."
                )
            else:
                activity_body = "Paused by user. Progress saved."
        elif mode == "error":
            if self._last_stop_reason == "verification":
                activity_body = self._last_verification_stop_detail or (
                    f"Stopped while {self._verification_label.lower()}. Progress saved."
                )
            else:
                activity_body = "Error — see Developer Log for details."
        else:
            if extracted_total > 0:
                activity_body = (
                    f"Ready with {extracted_total} case(s). Click Scan & Download."
                )
            else:
                activity_body = "Waiting to start..."

        self.current_activity_label.setText(
            "<span style='color:#e2e8f0; font-weight:600;'>Current Activity:</span> "
            f"<span style='color:#cbd5e1;'>{activity_body}</span>"
        )

        # 4-step pipeline checklist
        has_lists = extracted_total > 0
        step1_state = "done" if has_lists else "pending"
        step1_text = f"{doc_label} ({extracted_total} cases)"

        if mode == "scanning":
            step2_state = "active"
        elif checked_cases > 0 or mode in {"downloading", "done"}:
            step2_state = "done"
        else:
            step2_state = "pending"
        step2_text = f"Checking cases ({checked_cases}/{total_cases})"

        if mode == "scanning" and checked_cases > 0:
            step3_state = "active"
        elif mode in {"downloading", "done"} and briefs_found > 0:
            step3_state = "done"
        else:
            step3_state = "pending"
        docket_text = self._current_docket_text.strip()
        step3_text = (
            f"Finding target PDFs ({docket_text})" if docket_text else "Finding target PDFs"
        )

        if mode == "downloading":
            step4_state = "active"
        elif mode == "done" and any(
            info.get("downloaded_files") for info in selected_results.values()
        ):
            step4_state = "done"
        else:
            step4_state = "pending"
        downloaded_count = sum(
            len(info.get("downloaded_files") or [])
            for info in selected_results.values()
        )
        step4_text = f"Downloading PDFs ({downloaded_count} saved)"

        step_specs = (
            (step1_state, step1_text),
            (step2_state, step2_text),
            (step3_state, step3_text),
            (step4_state, step4_text),
        )
        for lbl, (state, text) in zip(self._step_labels, step_specs):
            if state == "done":
                lbl.setText(f"✓  {text}")
                lbl.setStyleSheet(
                    "color: #34d399; font-size: 11px; background: transparent;"
                )
            elif state == "active":
                lbl.setText(f"{frame}  {text}")
                lbl.setStyleSheet(
                    "color: #e2e8f0; font-weight: 600; font-size: 11px; background: transparent;"
                )
            else:
                lbl.setText(f"○  {text}")
                lbl.setStyleSheet(
                    "color: #64748b; font-size: 11px; background: transparent;"
                )

        # Compute live BPM breakdown by document type for the Saved pill tooltip
        briefs_cnt = 0
        pleadings_cnt = 0
        motions_cnt = 0
        for info in selected_results.values():
            doc_names = list(info.get("downloaded_files") or info.get("titles") or [])
            if info.get("status") != HIT and not doc_names:
                continue
            for doc_name in doc_names:
                category = self._classify_bpm_doc(str(doc_name))
                if category == "Pleadings":
                    pleadings_cnt += 1
                elif category == "Motions":
                    motions_cnt += 1
                else:
                    briefs_cnt += 1

        # Bottom summary pills
        self.pill_briefs.setText(f"{briefs_found} BPM")
        self.pill_briefs.setToolTip(
            f"{briefs_cnt} Briefs   {pleadings_cnt} Pleadings   {motions_cnt} Motions"
        )
        self.pill_scanned.setText(f"{unmatched_count} No Match")
        self.pill_remaining.setText(f"{remaining_cases} Left")
        self.pill_elapsed.setText(_format_duration(elapsed_sec))

    def append_log(self, text: str, status: str = "INFO") -> None:
        spacer = "" if self.scan_log.document().isEmpty() else "\n"
        self.scan_log.appendPlainText(
            f"{spacer}[{status.upper()}]\n{text}\n{self.LOG_SEPARATOR}"
        )
        # Mirror to persistent file log (H2)
        try:
            self._file_logger.info("%s: %s", status.upper(), text)
        except Exception:
            pass
        sb = self.scan_log.verticalScrollBar()
        sb.setValue(sb.maximum())
        if self._expanded_log_dialog is not None and self._expanded_log_dialog.isVisible():
            self._expanded_log_dialog.set_log_text(self.scan_log.toPlainText())

    def _append_worker_log(self, text: str) -> None:
        message = text.casefold()
        if any(
            marker in message
            for marker in (
                "error",
                "failed",
                "could not",
            )
        ):
            status = "ERROR"
        elif any(
            marker in message
            for marker in (
                "not found",
                "no records found",
                "no bpm documents found",
                "no brief found",
                "already exists",
                "stopped",
            )
        ):
            status = "WARNING"
        elif (
            message.startswith(
                (
                    "scan finished.",
                    "download finished.",
                    "loaded ",
                    "saved ",
                    "found ",
                    "auto-recon: captured ",
                )
            )
            or " found " in message
            or " dockets read from " in message
            or " saved " in message
        ):
            status = "SUCCESS"
        elif message.startswith(
            (
                "loading ",
                "reading ",
                "scanning ",
                "downloading ",
                "stop requested",
                "selectors unverified",
            )
        ):
            status = "PROCESSING"
        else:
            status = "INFO"
        self.append_log(text, status)

    def _expand_log(self) -> None:
        if self._expanded_log_dialog is None:
            self._expanded_log_dialog = _ExpandedLogDialog(
                self.scan_log.toPlainText(), self
            )
        else:
            self._expanded_log_dialog.set_log_text(self.scan_log.toPlainText())
        self._expanded_log_dialog.open()

    def is_busy(self) -> bool:
        return self._worker is not None and self._worker.isRunning()

    def connection_state(self) -> str:
        """Current connection state: idle | connecting | connected | failed."""
        return self._connect_state

    def set_connection_state(self, state: str) -> None:
        """Update the connection state and emit state change if it changed."""
        if state != self._connect_state:
            self._connect_state = state
            # Only emit state change if this panel is currently active
            if self.is_active_panel() and self._on_state_changed:
                self._on_state_changed()

    def is_active_panel(self) -> bool:
        """Return True if this panel is currently active in the main window."""
        # This will be set by the main window when switching panels
        return getattr(self, "_is_active", False)

    def set_active(self, active: bool) -> None:
        """Set whether this panel is currently active."""
        self._is_active = active

    def on_connect(self) -> None:
        """Placeholder for interface consistency. NY uses main window's ConnectBrowserWorker."""
        pass

    def disconnect(self) -> None:
        """Stop any running worker, close browser, reset state, preserve table data."""
        # Stop any running scan worker
        if self._worker is not None and self._worker.isRunning():
            self._worker.request_stop()
            self._worker.wait(2000)  # Brief wait for graceful shutdown

        # Reset connection state to idle
        self._connect_state = "idle"

        # Emit state change so main window can update Connect button
        if self._on_state_changed:
            self._on_state_changed()

    def _set_busy_ui(self, busy: bool) -> None:
        self.month_combo.setEnabled(not busy)
        self.open_month_btn.setEnabled(bool(self._months) and not busy)
        self.start_scan_btn.setEnabled(not busy and self._can_start_scan())
        self.load_docket_list_btn.setEnabled(not busy)
        self.stop_btn.setEnabled(busy)
        if hasattr(self, "scan_selected_btn"):
            self.scan_selected_btn.setEnabled(
                not busy
                and bool(self.current_month_key())
                and bool(self._selected_hit_dockets(include_checked=True))
            )

    def update_config(self, new_config: dict[str, Any]) -> None:
        self.config = new_config
        if self._current_month_key:
            self._load_state_for_month(self._current_month_key)

    def current_month_key(self) -> str:
        return self._current_month_key

    def _load_state_for_month(self, month_key: str) -> None:
        paths = ensure_dirs(self.config)
        state, notice = load_month_state(paths["state_dir"], month_key)
        self._state = state
        # Clear transient document cache — it belongs to the previously
        # loaded month (or on-demand fetch). The new month's documents
        # are in state["documents"].
        self._documents = []
        self._manual_dockets = None
        if notice:
            self.append_log(notice)
            self._on_status(notice)
        self._refresh_all_views()

    def _refresh_all_views(self) -> None:
        self._refresh_doc_table()
        self._refresh_hit_table()
        self._refresh_summaries()
        self._refresh_scan_progress_panel()
        if not self.is_busy():
            self.start_scan_btn.setEnabled(self._can_start_scan())

    def _compute_doc_status(self, item: dict[str, Any]) -> str:
        """Compute an accurate, concise progress status string for a document row."""
        fname = str(item.get("filename", "")).strip()
        raw_status = str(item.get("status", "Not scanned") or "Not scanned")
        dockets = [str(d).strip() for d in (item.get("dockets") or []) if str(d).strip()]
        results = self._state.get("results", {})

        is_running = self._active_mode in {"scanning", "downloading", "verification"}
        if is_running and fname and fname in self._active_scan_docs:
            frame = self._spinner_frames[self._spinner_index]
            if self._cases_total > 0:
                pct = int(round((self._cases_done / self._cases_total) * 100))
                if self._active_mode == "downloading":
                    return f"{frame} Downloading {self._cases_done}/{self._cases_total} ({pct}%)"
                if self._active_mode == "verification":
                    return f"{frame} Waiting {self._cases_done}/{self._cases_total} ({pct}%)"
                return f"{frame} Scanning {self._cases_done}/{self._cases_total} ({pct}%)"
            return f"{frame} Scanning…"

        if raw_status == "Error":
            return "Error"

        if not dockets:
            return raw_status

        total = len(dockets)
        checked = sum(1 for d in dockets if d in results)
        hits = sum(1 for d in dockets if results.get(d, {}).get("status") == HIT)

        if checked == 0:
            return raw_status
        if checked < total:
            pct = int(round((checked / total) * 100))
            return f"Stopped {checked}/{total} ({pct}%)"
        return f"Done {checked}/{total} • {hits} match{'es' if hits != 1 else ''}"

    def _update_active_doc_status_cells(self) -> None:
        if not self._active_scan_docs:
            return
        docs_map = self._state.get("documents", {})
        for row in range(self.doc_table.rowCount()):
            fname_item = self.doc_table.item(row, 2)
            if not fname_item:
                continue
            fname = fname_item.text().strip()
            if fname not in self._active_scan_docs:
                continue
            item = dict(docs_map.get(fname, {}))
            item.setdefault("filename", fname)
            status_str = self._compute_doc_status(item)
            st_item = self.doc_table.item(row, 3)
            if st_item is None:
                st_item = QTableWidgetItem(status_str)
                self.doc_table.setItem(row, 3, st_item)
            else:
                st_item.setText(status_str)
            if "Waiting" in status_str:
                st_item.setForeground(QColor(status_color("NO_BRIEF")))
            elif any(status_str.startswith(f"{f} ") for f in self._spinner_frames):
                st_item.setForeground(QColor("#34d399"))

    def _refresh_doc_table(self) -> None:
        # Preserve selected filenames before rebuilding the table
        selected_filenames = set(self._selected_doc_filenames())

        docs_map = self._state.get("documents", {})
        items: list[dict[str, Any]] = []
        if self._documents:
            for doc in self._documents:
                st = docs_map.get(doc.filename, {})
                items.append(
                    {
                        "date": doc.date,
                        "date_iso": doc.date_iso,
                        "kind": doc.kind,
                        "filename": doc.filename,
                        "status": st.get("status", doc.status),
                        "dockets": st.get("dockets", doc.dockets),
                    }
                )
        else:
            items = list(docs_map.values())
            items.sort(key=lambda d: (d.get("date_iso", ""), d.get("filename", "")), reverse=True)

        self.doc_table.blockSignals(True)
        self.doc_table.setRowCount(0)
        rows_to_reselect: list[int] = []

        for row_idx, item in enumerate(items):
            self.doc_table.insertRow(row_idx)
            self.doc_table.setItem(row_idx, 0, QTableWidgetItem(str(item.get("date", ""))))

            kind = str(item.get("kind", ""))
            tag_text = "Decision" if kind == KIND_DECISION else "Motion List"
            tag = QLabel(tag_text)
            tag.setAlignment(Qt.AlignmentFlag.AlignCenter)
            if kind == KIND_DECISION:
                tag.setStyleSheet(
                    f"background-color: {TAG_DECISION_BG}; color: {TAG_DECISION_FG}; "
                    "border-radius: 3px; padding: 2px 6px; font-weight: 600;"
                )
            else:
                tag.setStyleSheet(
                    f"background-color: {TAG_MOTION_LIST_BG}; color: {TAG_MOTION_LIST_FG}; "
                    "border-radius: 3px; padding: 2px 6px; font-weight: 600;"
                )
            self.doc_table.setCellWidget(row_idx, 1, tag)

            fname = str(item.get("filename", ""))
            fname_item = QTableWidgetItem(fname)
            fname_item.setFont(mono_font(9))
            fname_item.setToolTip(f"Double-click to open {fname}")
            self.doc_table.setItem(row_idx, 2, fname_item)

            if fname in selected_filenames:
                rows_to_reselect.append(row_idx)

            status_str = self._compute_doc_status(item)
            st_item = QTableWidgetItem(status_str)
            if status_str == "Error":
                st_item.setForeground(QColor(status_color("ERROR")))
            elif any(status_str.startswith(f"{f} ") for f in self._spinner_frames):
                st_item.setForeground(QColor("#34d399"))
            elif status_str.startswith("Done"):
                st_item.setForeground(QColor(status_color("HIT")))
            elif status_str.startswith("Stopped"):
                st_item.setForeground(QColor(status_color("NO_BRIEF")))
            self.doc_table.setItem(row_idx, 3, st_item)

        # Restore selection by filename so it never unselects on refresh
        if rows_to_reselect:
            sel_model = self.doc_table.selectionModel()
            for r in rows_to_reselect:
                sel_model.select(
                    self.doc_table.model().index(r, 0),
                    QItemSelectionModel.SelectionFlag.Select
                    | QItemSelectionModel.SelectionFlag.Rows,
                )

        self.doc_table.blockSignals(False)

    def _refresh_hit_table(self) -> None:
        results = self._state.get("results", {})
        done_map = self._state.get("done", {})

        search_q = self.search_edit.text().strip().lower()

        # Scope Matched Cases to the selected document(s) in their exact original order (no sorting)
        selected_dockets = self._selected_doc_dockets()
        display_statuses = {"HIT", "NO_BRIEF", "NOT_FOUND", "ERROR"}
        if selected_dockets is None:
            display_items: list[tuple[str, dict[str, Any]]] = []
        else:
            display_items = [
                (docket, results[docket])
                for docket in selected_dockets
                if docket in results and results[docket].get("status") in display_statuses
            ]

        filtered: list[tuple[str, dict[str, Any]]] = []
        for docket, info in display_items:
            if search_q:
                haystack = " ".join(
                    [
                        docket,
                        str(info.get("caption", "")),
                        " ".join(info.get("titles", [])),
                    ]
                ).lower()
                if search_q not in haystack:
                    continue
            filtered.append((docket, info))

        self.hit_table.setSortingEnabled(False)
        self.hit_table.setRowCount(0)

        for idx, (docket, info) in enumerate(filtered, start=1):
            row = idx - 1
            self.hit_table.insertRow(row)

            chk_item = QTableWidgetItem()
            chk_item.setFlags(
                Qt.ItemFlag.ItemIsEnabled
                | Qt.ItemFlag.ItemIsSelectable
                | Qt.ItemFlag.ItemIsUserCheckable
            )
            chk_item.setCheckState(Qt.CheckState.Unchecked)
            self.hit_table.setItem(row, 0, chk_item)

            num_item = _NumericItem(idx)
            num_item.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
            self.hit_table.setItem(row, 1, num_item)

            is_done = bool(done_map.get(docket, False))
            done_item = QTableWidgetItem("✓" if is_done else "")
            done_item.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
            if is_done:
                done_item.setForeground(QColor(status_color("DOWNLOADED")))
            self.hit_table.setItem(row, 2, done_item)

            self.hit_table.setItem(row, 3, QTableWidgetItem(str(info.get("source_date", ""))))

            case_item = QTableWidgetItem(docket)
            case_item.setFont(mono_font(9))
            case_item.setForeground(QColor(status_color(info.get("status", "HIT"))))
            self.hit_table.setItem(row, 4, case_item)

            brief_count = int(info.get("brief_count", len(info.get("titles", []))))
            count_item = _NumericItem(brief_count)
            count_item.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
            self.hit_table.setItem(row, 5, count_item)

            titles_joined = " | ".join(info.get("titles", []))
            self.hit_table.setItem(row, 6, QTableWidgetItem(titles_joined))

        self._update_scan_selected_btn()

    def _refresh_summaries(self) -> None:
        docs_map = self._state.get("documents", {})
        total_docs = len(docs_map) if docs_map else len(self._documents)
        ml_count = sum(
            1 for d in (docs_map.values() if docs_map else self._documents)
            if (d.get("kind") if isinstance(d, dict) else d.kind) == KIND_MOTION_LIST
        )
        dec_count = sum(
            1 for d in (docs_map.values() if docs_map else self._documents)
            if (d.get("kind") if isinstance(d, dict) else d.kind) == KIND_DECISION
        )
        results = self._state.get("results", {})
        check_count = sum(
            1 for r in results.values() if r.get("status") in {"NO_BRIEF", "NOT_FOUND", "ERROR"}
        )
        self.doc_summary_label.setText(
            f"📄  {total_docs} documents • {ml_count} motion lists • "
            f"{dec_count} decision • {check_count} dockets to check"
        )

    def _selected_hit_dockets(self, include_checked: bool = True) -> list[str]:
        dockets: list[str] = []
        seen: set[str] = set()
        if include_checked:
            for row in range(self.hit_table.rowCount()):
                chk = self.hit_table.item(row, 0)
                case_item = self.hit_table.item(row, 4)
                if chk and case_item and chk.checkState() == Qt.CheckState.Checked:
                    d = case_item.text().strip()
                    if d not in seen:
                        seen.add(d)
                        dockets.append(d)
        for idx in self.hit_table.selectionModel().selectedRows():
            case_item = self.hit_table.item(idx.row(), 4)
            if case_item:
                d = case_item.text().strip()
                if d not in seen:
                    seen.add(d)
                    dockets.append(d)
        return dockets

    def _on_hit_item_changed(self, item: QTableWidgetItem) -> None:
        if item.column() == 0:
            self._update_scan_selected_btn()

    def _update_scan_selected_btn(self) -> None:
        if not hasattr(self, "scan_selected_btn"):
            return
        has_selection = bool(self._selected_hit_dockets(include_checked=True))
        self.scan_selected_btn.setEnabled(
            not self.is_busy() and bool(self.current_month_key()) and has_selection
        )

    def _update_detail_strip(self) -> None:
        self._update_scan_selected_btn()
        selected = self.hit_table.selectionModel().selectedRows()
        if not selected:
            self.detail_label.setText(
                "ⓘ  Click a row above to view full Case Caption & Target Document titles"
            )
            return
        row = selected[0].row()
        case_item = self.hit_table.item(row, 4)
        if not case_item:
            return
        docket = case_item.text().strip()
        info = self._state.get("results", {}).get(docket, {})
        caption = info.get("caption") or "(No caption recorded)"
        titles = info.get("titles", [])
        titles_lines = "\n".join(f"  • {t}" for t in titles) if titles else "  (None)"
        self.detail_label.setText(f"Case {docket} — {caption}\nTarget Documents:\n{titles_lines}")

    def _on_hit_double_clicked(self, row: int, _col: int) -> None:
        case_item = self.hit_table.item(row, 4)
        if not case_item:
            return
        docket = case_item.text().strip()
        info = self._state.get("results", {}).get(docket, {})
        if info.get("downloaded_files") or self._state.get("done", {}).get(docket):
            self.open_output_folder()

    def _on_doc_double_clicked(self, row: int, _col: int) -> None:
        fname_item = self.doc_table.item(row, 2)
        if not fname_item:
            return
        filename = fname_item.text().strip()
        if not filename:
            return
        info = self._state.get("documents", {}).get(filename, {})
        url = info.get("url") or ""
        local_path = (
            resolve_output_dir(self.config)
            / Path(filename).stem
            / store_sanitize_filename(filename)
        )
        if local_path.exists():
            local_path_str = str(local_path)
            QDesktopServices.openUrl(QUrl.fromLocalFile(local_path_str))
            self.append_log(f"Opened source PDF (local copy): {local_path_str}")
            return
        if url:
            QDesktopServices.openUrl(QUrl(url))
            self.append_log(f"Opened source PDF (online): {url}")
            return
        message = f"No source PDF recorded for {filename}"
        self.append_log(message)
        self._on_status(message)

    # --- Actions ---

    def _on_month_changed(self, idx: int) -> None:
        if not 0 <= idx < len(self._months):
            self._reset_month_selection()
            return
        target_month_key = self._months[idx].month_key
        # Track the selected month immediately — the user has chosen this month.
        self._current_month_key = target_month_key
        # If background retrieval is currently running, report it is still in
        # progress and do not open a second tab or collide with the active worker.
        if self._retrieval_running:
            self._state = new_month_state(target_month_key)
            self._documents = []
            self._manual_dockets = None
            self._cases_done = 0
            self._cases_total = 0
            self._current_docket_text = ""
            self._active_mode = "idle"
            self._last_elapsed_seconds = 0.0
            self._refresh_all_views()
            self.doc_table.clearSelection()
            self.start_scan_btn.setEnabled(False)
            self._on_status(
                "Background retrieval is still in progress — wait for it to finish, "
                "then this month's documents will be available."
            )
            self.append_log(
                f"Month selection {target_month_key}: retrieval in progress; "
                "wait for completion before loading.",
                "WARNING",
            )
            return
        # Check if the target month has cached documents by loading its state.
        # We must load the target month's state to see if it has documents,
        # not rely on self._state (which belongs to the previously selected month).
        paths = ensure_dirs(self.config)
        target_state, _ = load_month_state(paths["state_dir"], target_month_key)
        if not target_state.get("documents"):
            # No locally cached documents for this month — show message (old behavior).
            display_month = _format_month_key_for_display(target_month_key)
            self._on_status(
                "No locally cached documents are available for this month. "
                "Connect to the court website and complete background retrieval first."
            )
            self.append_log(
                f"No locally cached documents for {display_month}; nothing was "
                "retrieved from the court site.",
                "WARNING",
            )
            # Still load the empty state for this month to clear the previous month's docs.
            self._load_state_for_month(target_month_key)
            return
        # Month is cached — load its state and refresh the UI.
        self._load_state_for_month(target_month_key)
        display_month = _format_month_key_for_display(target_month_key)
        retrieval = get_retrieval(self._state)
        if retrieval.get("status") == "incomplete":
            self._on_status(
                f"{display_month} loaded from local storage — background "
                "retrieval for this month is incomplete."
            )
            self.append_log(
                f"Background retrieval for {display_month} is incomplete; "
                "showing locally cached documents only.",
                "WARNING",
            )
        else:
            self._on_status(
                f"{display_month} loaded from local storage."
            )

    def _reset_month_selection(self) -> None:
        self._current_month_key = ""
        self._state = new_month_state("")
        self._documents = []
        self._manual_dockets = None
        self._cases_done = 0
        self._cases_total = 0
        self._current_docket_text = ""
        self._active_mode = "idle"
        self._last_elapsed_seconds = 0.0
        self._refresh_all_views()
        self.doc_table.clearSelection()
        self.start_scan_btn.setEnabled(False)

    def _load_documents_for_month(self, month_opt: MonthOption) -> None:
        if self.is_busy():
            return
        target_key = month_opt.month_key
        self._on_status(f"Loading documents for {month_opt.label}…")
        self.append_log(
            f"Loading motion and decision lists for {month_opt.label}…", "PROCESSING"
        )
        # Capture the target month key at fetch start to avoid wrong-month write
        # when a month switch occurs mid-fetch (race condition fix).
        self._pending_load_month_key = target_key
        worker = make_load_documents_worker(self.config, month_opt, parent=self)
        self._start_worker(worker, self._on_documents_loaded, mode="scanning")

    def _load_documents_for_month_on_demand(self, month_key: str) -> None:
        """Fetch a month's documents on demand via make_load_documents_worker.

        Captures the target month key at fetch start so that _on_documents_loaded
        writes to the correct month and does not race with a month switch.
        After a successful on-demand fetch, mark the month complete via
        set_retrieval when the listing succeeded without error (no >0 motions AND
        >0 decisions requirement; no error for 0 docs).
        """
        if self.is_busy():
            self._on_status("Another browser action is currently running.")
            return
        # Find the month option for this key
        month_opt = None
        for m in self._months:
            if m.month_key == month_key:
                month_opt = m
                break
        if month_opt is None:
            self._on_status(f"Month {month_key} not in available months.")
            return
        self._on_status(
            f"Fetching documents for {month_opt.label} on demand…"
        )
        self.append_log(
            f"On-demand fetch for {month_opt.label} — "
            "reusing the same persistent Chrome tab.", "PROCESSING"
        )
        # Capture the target month key at fetch start to avoid wrong-month write
        # when a month switch occurs mid-fetch.
        self._pending_load_month_key = month_key
        worker = make_load_documents_worker(self.config, month_opt, parent=self)
        self._start_worker(worker, self._on_documents_loaded, mode="scanning")

    def fetch_available_months(self) -> None:
        if self.is_busy():
            self._on_status("Another browser action is currently running.")
            return
        self._on_status("Loading available motion and decision months/years from Handdowns…")
        self.append_log(
            "Loading available motion and decision months/years from Handdowns…",
            "PROCESSING",
        )
        worker = make_fetch_months_worker(self.config, parent=self)
        worker.failed.connect(lambda _msg: self.months_fetched.emit(0))
        self._start_worker(worker, self._on_months_loaded, mode="scanning")

    def on_load_clicked(self) -> None:
        if self.is_busy():
            self._on_status("Another browser action is currently running.")
            return

        if not self._months:
            self.fetch_available_months()
            return

        idx = self.month_combo.currentIndex()
        if 0 <= idx < len(self._months):
            self._load_documents_for_month(self._months[idx])

    def open_selected_month_online(self) -> None:
        if not self._months:
            self._on_status("Load the available months first.")
            return
        if self.is_busy():
            self._on_status("Another browser action is currently running.")
            return

        if not self.close_month_browser():
            self._on_status("Could not close the previous handdowns browser.")
            return

        idx = self.month_combo.currentIndex()
        if idx < 0 or idx >= len(self._months):
            self._on_status("Select a month first.")
            return
        month = self._months[idx]
        worker = make_month_browser_worker(self.config, month, parent=self)
        self._month_browser_worker = worker
        worker.log_message.connect(self._append_worker_log)
        worker.opened.connect(self._on_month_browser_opened)
        worker.failed.connect(self._on_month_browser_failed)
        worker.verification_required.connect(self._on_verification_required)
        worker.verification_cleared.connect(self._on_verification_cleared)
        worker.finished.connect(self._on_month_browser_finished)
        worker.start()

    def close_month_browser(self) -> bool:
        worker = self._month_browser_worker
        if worker is None:
            return True
        if worker.isRunning():
            worker.request_stop()
            if not worker.wait(10000):
                return False
        self._month_browser_worker = None
        return True

    def _on_month_browser_opened(self, label: str) -> None:
        message = f"Opened live handdowns calendar to {label.title()}."
        self.append_log(message, "SUCCESS")
        self._on_status(message)

    def _on_month_browser_failed(self, error: str) -> None:
        message = f"Could not open handdowns calendar: {error}"
        self.append_log(f"ERROR: {message}", "ERROR")
        self._on_status(message)

    def _on_month_browser_finished(self) -> None:
        worker = self._month_browser_worker
        if worker is not None and not worker.isRunning():
            self._month_browser_worker = None

    def _on_months_loaded(self, months: list[MonthOption]) -> None:
        self._months = months
        self.month_combo.blockSignals(True)
        self.month_combo.clear()
        for m in months:
            self.month_combo.addItem(m.label.title())
        self.month_combo.setCurrentIndex(-1)
        self.month_combo.blockSignals(False)
        self.open_month_btn.setEnabled(bool(months))
        self.months_fetched.emit(len(months))

        self._current_month_key = ""
        self._state = new_month_state("")
        self._documents = []
        self._manual_dockets = None
        self._refresh_all_views()
        self.doc_table.clearSelection()
        self.start_scan_btn.setEnabled(False)

        if not months:
            msg = "No months with motion or decision lists were found on the handdowns page."
            self.append_log(msg, "WARNING")
            self._on_status(msg)
            return

        self.append_log(
            f"Loaded {len(months)} available month(s). Select a month to load the documents or available motions or decisions.",
            "SUCCESS",
        )
        self._on_status(
            f"Loaded {len(months)} month(s) — select a month to load documents or available motions or decisions"
        )

    def _on_state_updated(self, state: dict[str, Any]) -> None:
        """A background month retrieval finished writing a state file."""
        month_key = str(state.get("month", ""))
        if not month_key:
            return
        if month_key == self._current_month_key:
            self._state = state
            self._refresh_all_views()

    def clear_connection(self) -> None:
        # Never leave the panel reporting "connected"/"connecting" after a
        # disconnect or Clear & Reset — the header sync reads this state.
        self.set_connection_state("idle")
        self._months = []
        self.month_combo.blockSignals(True)
        self.month_combo.clear()
        self.month_combo.blockSignals(False)
        self.open_month_btn.setEnabled(False)
        self._reset_month_selection()
        self.hit_table.setRowCount(0)
        self.detail_label.setText(
            "ⓘ  Click a row above to view full Case Caption & Target Document titles"
        )
        self.progress_bar.setValue(0)
        self.progress_count_label.setText("0 of 1")
        self.progress_docket_label.setText("Idle")

    def _on_documents_loaded(self, docs: list[HandDown]) -> None:
        month_key = self._pending_load_month_key or self.current_month_key()
        self._pending_load_month_key = ""
        if not month_key:
            self.append_log("Ignored document load because no month is selected.", "WARNING")
            return
        paths = ensure_dirs(self.config)
        state, notice = load_month_state(paths["state_dir"], month_key)
        if notice:
            self.append_log(notice)
        for doc in docs:
            existing = state["documents"].get(doc.filename, {})
            state["documents"][doc.filename] = {
                "kind": doc.kind,
                "date": doc.date,
                "date_iso": doc.date_iso,
                "filename": doc.filename,
                "url": doc.url,
                "status": existing.get("status", doc.status),
                "dockets": existing.get("dockets", []),
            }
        save_month_state(paths["state_dir"], month_key, state)
        display_month = _format_month_key_for_display(month_key)
        if month_key != self.current_month_key():
            self.append_log(
                f"Saved {len(docs)} document(s) for {display_month} "
                "(selection changed; table kept on current month)."
            )
            return
        self._documents = docs
        self._manual_dockets = None
        self._state = state
        self._refresh_all_views()
        msg = f"Loaded {len(docs)} document(s) for {display_month}."
        self.append_log(msg, "SUCCESS")
        self._on_status(msg)

    def on_load_manual_dockets(self) -> None:
        if self.is_busy():
            self._on_status("Cannot load docket list while a scan or download is running.")
            return
        file_path, _ = QFileDialog.getOpenFileName(
            self,
            "Load Docket List (Testing)",
            "",
            "Docket Lists (*.txt *.csv);;All Files (*.*)",
        )
        if not file_path:
            return
        try:
            loaded = load_docket_list(file_path)
        except Exception as exc:
            self.append_log(f"Failed to read docket list: {exc}", "ERROR")
            self._on_status("Could not read docket list file.")
            return

        self._manual_dockets = loaded.dockets
        if not self._current_month_key:
            self._manual_dockets = None
            self.start_scan_btn.setEnabled(self._can_start_scan())
            self._on_status("Select a month before loading a docket list.")
            return
        self.start_scan_btn.setEnabled(self._can_start_scan())
        self._refresh_hit_table()
        self._refresh_scan_progress_panel()
        self.append_log(
            f"[Testing] Loaded {len(loaded.dockets)} docket(s) from {Path(file_path).name} "
            f"({len(loaded.rejected)} line(s) had no docket number).",
            "SUCCESS",
        )
        self._on_status(f"Testing list ready: {len(loaded.dockets)} dockets.")

    def _selected_handdowns(self) -> list[HandDown]:
        selected_rows = sorted({idx.row() for idx in self.doc_table.selectionModel().selectedRows()})
        if not selected_rows:
            return []
        chosen: list[HandDown] = []
        state_documents = self._state.get("documents", {})
        if not isinstance(state_documents, dict):
            raise ValueError("Loaded month state has invalid document records.")
        for row in selected_rows:
            fname_item = self.doc_table.item(row, 2)
            if not fname_item:
                raise ValueError(
                    f"Selected document row {row + 1} has no document filename."
                )
            fname = fname_item.text().strip()
            cached = state_documents.get(fname)
            if cached is None:
                raise ValueError(
                    f"Selected document {fname!r} is not in the saved state. "
                    "Connect first to load documents, or select a different row."
                )
            if not isinstance(cached, dict):
                raise ValueError(
                    f"Selected document {fname!r} has invalid state records."
                )

            kind = cached.get("kind")
            date = cached.get("date")
            url = cached.get("url")
            filename = cached.get("filename", fname)
            status = cached.get("status", "Not scanned")
            date_iso = cached.get("date_iso", "")
            dockets = cached.get("dockets", [])
            if (
                not isinstance(kind, str)
                or kind not in {KIND_DECISION, KIND_MOTION_LIST}
                or not isinstance(date, str)
                or not date.strip()
                or not isinstance(url, str)
                or not url.strip()
                or not isinstance(filename, str)
                or filename != fname
                or not isinstance(status, str)
                or not isinstance(date_iso, str)
                or not isinstance(dockets, list)
                or any(not isinstance(docket, str) for docket in dockets)
            ):
                raise ValueError(
                    f"Cached metadata for selected document {fname!r} is incomplete."
                )
            chosen.append(
                HandDown(
                    kind=kind,
                    date=date,
                    filename=filename,
                    url=url,
                    status=status,
                    date_iso=date_iso,
                    dockets=list(dockets),
                )
            )
        return chosen

    def start_scan(self) -> None:
        if self.is_busy():
            self._on_status("Another browser action is already running.")
            return

        month_key = self.current_month_key()
        if not month_key:
            self.start_scan_btn.setEnabled(False)
            self._on_status("Select a month and at least one document row to scan.")
            return
        if self._manual_dockets is not None and not self._manual_dockets:
            self.start_scan_btn.setEnabled(False)
            self._on_status("Load a docket list with at least one valid docket number.")
            return
        self._current_month_key = month_key
        try:
            selected_docs = (
                self._selected_handdowns() if self._manual_dockets is None else None
            )
        except ValueError as exc:
            self.append_log(f"Cannot start scan: {exc}", "ERROR")
            self._on_status(str(exc))
            return
        if self._manual_dockets is None and not selected_docs:
            self.start_scan_btn.setEnabled(False)
            self._on_status("Select at least one document row to scan.")
            return
        rescan = self.rescan_check.isChecked()

        self.progress_bar.setRange(0, 1)
        self.progress_bar.setValue(0)
        self.progress_docket_label.setText("Starting…")
        self.append_log("Scan started.", "PROCESSING")

        self._active_scan_docs = (
            {doc.filename for doc in selected_docs} if selected_docs else set()
        )
        self._last_scan_docs = set(self._active_scan_docs)

        worker = make_scan_worker(
            config=self.config,
            month_key=month_key,
            selected_documents=selected_docs,
            manual_dockets=self._manual_dockets,
            rescan=rescan,
            parent=self,
        )
        self._start_worker(worker, self._on_scan_finished, mode="scanning")

    def _on_scan_finished(self, summary: Any) -> None:
        self._state = summary.state
        if self._cases_total > 0 and not summary.stopped:
            self._cases_done = self._cases_total
        final_mode = self._final_mode_for_summary(summary)
        self._finish_run_tracking(final_mode)
        self._refresh_all_views()
        self.progress_docket_label.setText(
            "Stopped" if summary.stopped else "Done"
        )
        if self._on_state_changed:
            self._on_state_changed()

    def _on_selection_changed(self) -> None:
        if not self.is_busy():
            self.start_scan_btn.setEnabled(self._can_start_scan())
        self._refresh_hit_table()
        self._update_detail_strip()
        self._refresh_scan_progress_panel()

    def _can_start_scan(self) -> bool:
        if not self.current_month_key():
            return False
        if self._manual_dockets is not None:
            return bool(self._manual_dockets)
        return bool(self.doc_table.selectionModel().selectedRows())

    def stop_active_worker(self) -> None:
        if self.is_busy() and self._worker is not None:
            self.stop_btn.setEnabled(False)
            self._worker.request_stop()
            self._on_status("Stopping after the current docket finishes…")
            self.append_log(
                "Stop requested — finishing current docket and saving state…",
                "PROCESSING",
            )

    def _on_verification_required(self, location: str) -> None:
        timestamp = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        loc_lower = location.casefold()

        # Detect challenge type from location string
        # "captcha", "hcaptcha", "recaptcha" → captcha
        # Otherwise (Cloudflare, handdowns, verification) → verification
        if "captcha" in loc_lower or "hcaptcha" in loc_lower or "recaptcha" in loc_lower:
            self._verification_label = "Waiting for captcha"
            message = (
                f"Manual captcha verification is waiting on {location}. Complete it in the "
                "visible browser; the task will resume automatically.\n\n"
                + MANUAL_VERIFICATION_REQUIRED_MESSAGE
            )
        else:
            self._verification_label = "Waiting for verification"
            message = (
                "Cloudflare is checking the page automatically; no checkbox may "
                "appear. Wait for the page to load and the task to resume. If it stays on "
                "“Performing security verification”, stop the task and try the site in "
                "Google Chrome, or contact NY Courts support."
            )
        self.append_log(f"[{timestamp}] {message}", "WARNING")
        if self._active_mode in {"scanning", "downloading"}:
            self._active_mode = "verification"
            self._refresh_scan_progress_panel()
        self._on_status(f"{self._verification_label} — see Developer Log.")

    def _on_verification_cleared(self, location: str) -> None:
        timestamp = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        self.append_log(
            f"[{timestamp}] Verification completed on {location} — resuming the task.",
            "PROCESSING",
        )
        if self._active_mode == "verification":
            self._active_mode = "scanning"
            self._refresh_scan_progress_panel()

    def _start_worker(
        self,
        worker: CollectorWorker,
        on_done: Callable[[Any], None],
        mode: str = "scanning",
    ) -> None:
        self._worker = worker
        self._set_busy_ui(True)
        self._start_run_tracking(mode)

        worker.log_message.connect(self._append_worker_log)
        worker.status_changed.connect(self._on_status)
        worker.progress_updated.connect(self._on_worker_progress)
        worker.state_updated.connect(self._on_worker_state)
        worker.verification_required.connect(self._on_verification_required)
        worker.verification_cleared.connect(self._on_verification_cleared)

        def handle_ok(result: Any) -> None:
            self._set_busy_ui(False)
            self._worker = None
            on_done(result)

        def handle_err(message: str) -> None:
            self._set_busy_ui(False)
            self._worker = None
            self.progress_docket_label.setText("Error")
            self._finish_run_tracking("error")
            self.append_log(f"ERROR: {message}", "ERROR")
            self._on_status("Operation failed — see Developer Log.")

        worker.finished_result.connect(handle_ok)
        worker.failed.connect(handle_err)
        worker.start()

    def _on_worker_progress(self, done: int, total: int, docket: str) -> None:
        self._cases_done = max(0, done)
        self._cases_total = max(0, total)
        self._current_docket_text = docket or ""
        self.progress_bar.setMaximum(max(total, 1))
        self.progress_bar.setValue(done)
        self.progress_count_label.setText(f"{done} of {max(total, 1)}")
        self.progress_docket_label.setText(docket or (f"{done} of {total}" if total else "Idle"))
        self._refresh_scan_progress_panel()
        self._update_active_doc_status_cells()

    def _on_worker_state(self, state: dict[str, Any]) -> None:
        self._state = state
        self._refresh_all_views()
        if self._on_state_changed:
            self._on_state_changed()

    def open_output_folder(self) -> None:
        out_dir = resolve_output_dir(self.config)
        if not out_dir.exists():
            # Never create an empty New York folder just to open it; show the
            # Manual Collect Download root instead (created only if missing).
            from bpm_court_autoscan import manual_collect_dir

            out_dir = manual_collect_dir()
            out_dir.mkdir(parents=True, exist_ok=True)
        QDesktopServices.openUrl(QUrl.fromLocalFile(str(out_dir)))

    def scan_selected_cases(self) -> None:
        if self.is_busy():
            self._on_status("Another browser action is already running.")
            return

        month_key = self.current_month_key()
        if not month_key:
            self._on_status("Select a month first.")
            return

        dockets = self._selected_hit_dockets(include_checked=True)
        if not dockets:
            self._on_status(
                "Check or select one or more rows in Matched Cases to re-scan."
            )
            return

        self.progress_bar.setRange(0, len(dockets))
        self.progress_bar.setValue(0)
        self.progress_docket_label.setText("Starting…")
        self.append_log(
            f"Re-scanning {len(dockets)} selected case(s): {', '.join(dockets)}",
            "PROCESSING",
        )

        # Keep the currently selected left-table document(s) highlighted in progress
        self._active_scan_docs = set(self._selected_doc_filenames())
        self._last_scan_docs = set(self._active_scan_docs)

        worker = make_scan_worker(
            config=self.config,
            month_key=month_key,
            selected_documents=None,
            manual_dockets=dockets,
            rescan=True,
            parent=self,
        )
        self._start_worker(worker, self._on_scan_finished, mode="scanning")

    def toggle_selected_done(self) -> None:
        dockets = self._selected_hit_dockets(include_checked=True)
        if not dockets:
            self._on_status("Select one or more rows in the Matched Cases first.")
            return
        done_map = self._state.setdefault("done", {})
        for docket in dockets:
            set_docket_done(self._state, docket, not bool(done_map.get(docket, False)))
        month_key = self.current_month_key()
        if not month_key:
            self._on_status("Select a month first.")
            return
        paths = ensure_dirs(self.config)
        save_month_state(paths["state_dir"], month_key, self._state)
        self._refresh_hit_table()
        self._on_status(f"Toggled Done status for {len(dockets)} case(s).")
        if self._on_state_changed:
            self._on_state_changed()

    def copy_selected_case(self) -> None:
        dockets = self._selected_hit_dockets(include_checked=False)
        if not dockets:
            self._on_status("Select a Matched Cases row to copy its Case #.")
            return
        text = ", ".join(dockets)
        clipboard = QApplication.clipboard()
        if clipboard is not None:
            clipboard.setText(text)
        self._on_status(f"Copied {text} to clipboard.")

    def clear_screen_and_optionally_state(self) -> None:
        if self.is_busy():
            self._on_status("Stop the running task before clearing.")
            return

        month_key = self.current_month_key()
        log_dir = resolve_log_dir(self.config)
        state_dir = log_dir / "state"
        cached_months = list_cached_month_keys(state_dir)

        dialog = _ResetOptionsDialog(
            month_key, cached_months, log_dir, resolve_output_dir(self.config), self
        )
        if dialog.exec() != QDialog.DialogCode.Accepted:
            return
        options = dialog.selected_options()
        if not any(options.values()):
            self._on_status("Nothing selected to clear.")
            return

        if options.get("factory_reset"):
            self._confirm_and_factory_reset(
                dialog.log_dir_path(), dialog.output_dir_path(), options
            )
            return

        deleted: list[str] = []

        if options["current_state"] and month_key:
            state_path = state_file_path(state_dir, month_key)
            state_path.unlink(missing_ok=True)
            self._state = new_month_state(month_key)
            deleted.append(f"state for {month_key}")

        if options["all_state"]:
            for key in cached_months:
                state_file_path(state_dir, key).unlink(missing_ok=True)
            deleted.append(f"{len(cached_months)} saved month state file(s)")

        if options["logs"]:
            for csv_path in sorted(log_dir.glob("*.csv")):
                csv_path.unlink(missing_ok=True)
            deleted.append("log CSV file(s)")

        if options["screenshots"]:
            shots = log_dir / "screenshots"
            if shots.exists():
                for shot in sorted(shots.iterdir()):
                    if shot.is_file():
                        shot.unlink(missing_ok=True)
                deleted.append("scan screenshot(s)")

        if options["screen"]:
            self._reset_screen()

        self._refresh_summaries()
        self._refresh_scan_progress_panel()
        if deleted:
            summary = ", ".join(deleted)
            self._on_status(f"Cleared: {summary}.")
            if not options["screen"]:
                self.append_log(f"Deleted {summary}.", "SUCCESS")
        else:
            self._on_status("Screen cleared.")
        if self._on_state_changed:
            self._on_state_changed()

    def clear_screen_only(self) -> None:
        """Clear tables, search text, log, and progress bars — no dialog.

        Called directly by the header "Clear & Reset All" dialog so the old
        "Choose what to clear or delete" dialog never pops up.
        """
        if self.is_busy():
            self._on_status("Stop the running task before clearing.")
            return
        self.search_edit.clear()
        self._reset_screen()
        self._refresh_summaries()
        self._refresh_scan_progress_panel()

    def _reset_screen(self) -> None:
        self._documents = []
        self._manual_dockets = None
        self._cases_done = 0
        self._cases_total = 0
        self._current_docket_text = ""
        self._active_mode = "idle"
        self._last_elapsed_seconds = 0.0
        self._active_scan_docs.clear()
        self._last_scan_docs.clear()
        if self._spinner_timer.isActive():
            self._spinner_timer.stop()
        self._spinner_index = 0
        self.doc_table.setRowCount(0)
        self.hit_table.setRowCount(0)
        self.scan_log.clear()
        self.detail_label.setText(
            "ⓘ  Click a row above to view full Case Caption & Target Document titles"
        )
        self.progress_bar.setValue(0)
        self.progress_count_label.setText("0 of 1")
        self.progress_docket_label.setText("Idle")

    def _confirm_and_factory_reset(self, log_dir: Path, output_dir: Path, options: dict[str, bool]) -> None:
        delete_pdfs = bool(options.get("factory_delete_pdfs"))
        settings_path = default_settings_path()
        lines = [
            "This will permanently delete:",
            "",
            f"•  Settings: {settings_path}",
            f"•  Log folder (state, screenshots, browser profile, logs): {log_dir}",
        ]
        if delete_pdfs:
            lines.append(f"•  Downloaded PDFs folder: {output_dir}")
        lines += [
            "",
            "Settings will be restored to defaults and the app will return to a "
            "fresh first-launch state.",
            "This cannot be undone.",
        ]

        box = QMessageBox(self)
        box.setWindowTitle("Confirm Factory Reset")
        box.setIcon(QMessageBox.Icon.Warning)
        box.setText("\n".join(lines))
        box.setStandardButtons(QMessageBox.StandardButton.Cancel | QMessageBox.StandardButton.Yes)
        box.setDefaultButton(QMessageBox.StandardButton.Cancel)
        box.button(QMessageBox.StandardButton.Yes).setText("Reset Everything")
        if box.exec() != QMessageBox.StandardButton.Yes:
            self._on_status("Factory reset cancelled.")
            return

        factory_reset(
            log_dir=log_dir,
            output_dir=output_dir if delete_pdfs else None,
            settings_path=settings_path,
        )
        self._reset_screen()
        self._state = new_month_state("")
        self._months = []
        self.month_combo.blockSignals(True)
        self.month_combo.clear()
        self.month_combo.blockSignals(False)
        self._refresh_summaries()
        self._refresh_scan_progress_panel()
        self.append_log("Factory reset complete. All settings and saved data were deleted.", "SUCCESS")
        self._on_status("Factory reset complete. Restore defaults applied.")
        if self._on_state_changed:
            self._on_state_changed()