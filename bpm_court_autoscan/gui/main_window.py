"""Main application window: header bar, court bar, and collection tabs."""

from __future__ import annotations

import logging
from pathlib import Path
from typing import Any

logger = logging.getLogger(__name__)

from PySide6.QtCore import QEvent, QSize, Qt, QTimer, QUrl
from PySide6.QtGui import (
    QCloseEvent,
    QColor,
    QDesktopServices,
    QFont,
    QGuiApplication,
    QKeySequence,
    QPainter,
    QPaintEvent,
    QPixmap,
    QResizeEvent,
    QScreen,
    QShortcut,
    QStandardItemModel,
)
from PySide6.QtWidgets import (
    QApplication,
    QCheckBox,
    QComboBox,
    QDialog,
    QFrame,
    QHBoxLayout,
    QLabel,
    QMainWindow,
    QLayout,
    QMenu,
    QMessageBox,
    QPushButton,
    QSizePolicy,
    QStackedWidget,
    QTabBar,
    QTableWidget,
    QVBoxLayout,
    QWidget,
    QWidgetAction,
)

from bpm_court_autoscan import APP_TITLE, __version__, default_config_path, app_root
from bpm_court_autoscan.browser_session import open_in_msedge_immediately
from bpm_court_autoscan.gui.auto_process_tab import AutoProcessTab
from bpm_court_autoscan.gui.collect_tab import CollectTab
from bpm_court_autoscan.gui.courts.registry import create_court_panel
from bpm_court_autoscan.gui.responsive import compute_ui_scale, scale_margins, scale_px
from bpm_court_autoscan.gui.settings_dialog import (
    AboutDialog,
    SettingsDialog,
)
from bpm_court_autoscan.gui.ny_workflow_guide import NYWorkflowGuideDialog
from bpm_court_autoscan.gui.theme import build_stylesheet, mono_font
from bpm_court_autoscan.gui.worker import ConnectBrowserWorker, UpdateCheckWorker
from bpm_court_autoscan.settings import default_settings_path, load_settings, save_settings
from bpm_court_autoscan.store import load_config, resolve_log_dir

NY_AD2_COURT_LABEL = "New York — AD2 (NYSCEF)"


class _StyledCheckBox(QCheckBox):
    """Compact checkbox that paints a crisp rounded box and white checkmark."""

    def __init__(self, checked: bool = False, parent: QWidget | None = None) -> None:
        super().__init__("", parent)
        self.setChecked(checked)
        self.setFixedSize(16, 16)
        self.setCursor(Qt.CursorShape.PointingHandCursor)

    def paintEvent(self, event: QPaintEvent) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)

        rect = self.rect().adjusted(1, 1, -1, -1)
        if self.isChecked():
            painter.setBrush(QColor("#10b981"))
            painter.setPen(QColor("#34d399"))
            painter.drawRoundedRect(rect, 4, 4)

            pen = painter.pen()
            pen.setColor(QColor("#ffffff"))
            pen.setWidthF(2.0)
            pen.setCapStyle(Qt.PenCapStyle.RoundCap)
            pen.setJoinStyle(Qt.PenJoinStyle.RoundJoin)
            painter.setPen(pen)
            painter.drawLine(4, 8, 7, 11)
            painter.drawLine(7, 11, 12, 5)
        else:
            painter.setBrush(QColor("#111827"))
            painter.setPen(QColor("#475569"))
            painter.drawRoundedRect(rect, 4, 4)

        painter.end()


class ClearResetDialog(QDialog):
    """Compact confirmation dialog for Clear & Reset All with plain-language labels."""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setWindowTitle("Clear & Reset All")
        self.setModal(True)
        self.setFixedWidth(400)
        self.setStyleSheet("""
            QDialog {
                background-color: #0f172a;
                color: #e2e8f0;
                font-family: "Segoe UI", "Inter", sans-serif;
                font-size: 11px;
            }
            QLabel#DangerPill {
                background-color: rgba(239, 68, 68, 0.14);
                color: #fca5a5;
                border: 1px solid rgba(239, 68, 68, 0.40);
                border-radius: 6px;
                padding: 5px 10px;
                font-weight: 600;
                font-size: 12px;
            }
            QLabel#Subtitle {
                color: #94a3b8;
                font-size: 11px;
                padding: 0px 2px 2px 2px;
            }
            QFrame#OptionCard {
                background-color: #0b1220;
                border: 1px solid #1e293b;
                border-radius: 7px;
            }
            QFrame#OptionCard:hover {
                border-color: #334155;
            }
            QLabel#OptionTitle {
                color: #f1f5f9;
                font-weight: 600;
                font-size: 11px;
            }
            QLabel#OptionDesc {
                color: #94a3b8;
                font-size: 10px;
            }
            QLabel#SafeNote {
                background-color: rgba(16, 185, 129, 0.10);
                color: #6ee7b7;
                border: 1px solid rgba(16, 185, 129, 0.30);
                border-left: 3px solid #10b981;
                border-radius: 6px;
                padding: 6px 10px;
                font-size: 10px;
            }
            QPushButton#CancelBtn {
                background-color: #1e293b;
                color: #e2e8f0;
                border: 1px solid #334155;
                border-radius: 6px;
                padding: 5px 14px;
                font-weight: 600;
                font-size: 11px;
            }
            QPushButton#CancelBtn:hover {
                background-color: #273549;
                border-color: #475569;
            }
            QPushButton#ConfirmDangerBtn {
                background-color: #dc2626;
                color: #fef2f2;
                border: 1px solid #ef4444;
                border-radius: 6px;
                padding: 5px 14px;
                font-weight: 600;
                font-size: 11px;
            }
            QPushButton#ConfirmDangerBtn:hover {
                background-color: #ef4444;
            }
            QPushButton#ConfirmDangerBtn:pressed {
                background-color: #b91c1c;
            }
        """)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(14, 12, 14, 12)
        layout.setSpacing(7)

        pill = QLabel("🗑  Clear & Reset App Data")
        pill.setObjectName("DangerPill")
        layout.addWidget(pill)

        subtitle = QLabel(
            "Choose what to clear. Active scans and open browsers will be stopped safely first."
        )
        subtitle.setObjectName("Subtitle")
        subtitle.setWordWrap(True)
        layout.addWidget(subtitle)

        def _add_option(title: str, desc: str, checked: bool) -> _StyledCheckBox:
            card = QFrame()
            card.setObjectName("OptionCard")
            card.setCursor(Qt.CursorShape.PointingHandCursor)

            row = QHBoxLayout(card)
            row.setContentsMargins(10, 8, 10, 8)
            row.setSpacing(10)
            row.setAlignment(Qt.AlignmentFlag.AlignTop)

            cb = _StyledCheckBox(checked=checked)
            row.addWidget(cb, 0, Qt.AlignmentFlag.AlignTop)

            text_col = QVBoxLayout()
            text_col.setContentsMargins(0, 0, 0, 0)
            text_col.setSpacing(2)

            title_lbl = QLabel(title)
            title_lbl.setObjectName("OptionTitle")
            text_col.addWidget(title_lbl)

            desc_lbl = QLabel(desc)
            desc_lbl.setObjectName("OptionDesc")
            desc_lbl.setWordWrap(True)
            text_col.addWidget(desc_lbl)

            row.addLayout(text_col, 1)
            card.mousePressEvent = lambda event: cb.toggle()

            layout.addWidget(card)
            return cb

        self.chk_ui = _add_option(
            "Clear screen and current lists",
            "Clears loaded tables, search text, filters, logs, and progress bars.",
            True,
        )
        self.chk_caches = _add_option(
            "Clear saved cache and old logs",
            "Removes saved month/docket lists, temporary files, and old log files.",
            True,
        )
        self.chk_profile = _add_option(
            "Reset browser profile and connection",
            "Stops active scans, disconnects Connect, closes Chrome, and resets the Playwright profile.",
            False,
        )
        self.chk_downloads = _add_option(
            "Delete downloaded court files",
            "Permanently deletes collected PDFs from your output folder.",
            False,
        )

        safe_note = QLabel(
            "Safe to run: Your app, settings, and folder preferences will not be deleted."
        )
        safe_note.setObjectName("SafeNote")
        safe_note.setWordWrap(True)
        layout.addWidget(safe_note)

        layout.addSpacing(2)

        btn_row = QHBoxLayout()
        btn_row.setSpacing(8)
        btn_row.addStretch()

        cancel_btn = QPushButton("Cancel")
        cancel_btn.setObjectName("CancelBtn")
        cancel_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        cancel_btn.clicked.connect(self.reject)
        btn_row.addWidget(cancel_btn)

        confirm_btn = QPushButton("Clear Selected")
        confirm_btn.setObjectName("ConfirmDangerBtn")
        confirm_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        confirm_btn.clicked.connect(self.accept)
        btn_row.addWidget(confirm_btn)

        layout.addLayout(btn_row)

    def selections(self) -> dict[str, bool]:
        return {
            "clear_ui": self.chk_ui.isChecked(),
            "clear_caches": self.chk_caches.isChecked(),
            "reset_profile": self.chk_profile.isChecked(),
            "delete_downloads": self.chk_downloads.isChecked(),
        }


class _DotsMenuButton(QPushButton):
    """Square icon button that paints three crisp, centered vertical dots."""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__("", parent)
        self.setObjectName("MenuButton")
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setToolTip("More options")
        self._dot_radius = 1.9
        self._dot_spacing = 5.5
        self.set_scaled_size(1.0)

    def set_scaled_size(self, scale: float) -> None:
        side = scale_px(34, scale)
        self.setFixedSize(side, side)
        radius = scale_px(7, scale)
        self.setStyleSheet(
            "QPushButton#MenuButton {"
            "  background-color: #212936;"
            "  border: 1px solid #2e3848;"
            f"  border-radius: {radius}px;"
            "  padding: 0px;"
            "}"
            "QPushButton#MenuButton:hover {"
            "  background-color: #283242;"
            "  border-color: #3d4b61;"
            "}"
            "QPushButton#MenuButton:pressed {"
            "  background-color: #1a212e;"
            "}"
        )
        self._dot_radius = max(1.2, 1.9 * scale)
        self._dot_spacing = max(3.0, 5.5 * scale)
        self.update()

    def sizeHint(self) -> QSize:
        # setFixedSize controls the real size; the QSS-derived default
        # sizeHint otherwise inflates past the fixed width.
        return QSize(self.width(), self.height())

    def paintEvent(self, event: QPaintEvent) -> None:
        super().paintEvent(event)
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QColor("#e2e8f0"))
        cx = self.width() / 2.0
        cy = self.height() / 2.0
        radius = self._dot_radius
        spacing = self._dot_spacing
        for dy in (-spacing, 0.0, spacing):
            painter.drawEllipse(
                int(round(cx - radius)),
                int(round(cy + dy - radius)),
                int(round(radius * 2)),
                int(round(radius * 2)),
            )
        painter.end()


class MainWindow(QMainWindow):
    """Top-level BPM Court Scanner desktop window (collection only)."""

    _SPINNER_FRAMES = ("◐", "◓", "◑", "◒")

    def __init__(
        self,
        config_path: Path | None = None,
        settings_path: Path | None = None,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self.config_path = Path(config_path) if config_path else default_config_path()
        self.settings_path = Path(settings_path) if settings_path else default_settings_path()

        self.config = load_config(self.config_path)
        self.user_settings, settings_notice = load_settings(self.settings_path)
        self._apply_user_settings_to_config()

        self._connected = False
        self._connecting = False
        self._connect_failed = False
        self._connect_worker: ConnectBrowserWorker | None = None
        self._workflow_guide_dlg: NYWorkflowGuideDialog | None = None
        self._spinner_idx = 0

        self._connect_timer = QTimer(self)
        self._connect_timer.setInterval(120)
        self._connect_timer.timeout.connect(self._advance_connect_spinner)

        self.setWindowTitle(APP_TITLE)
        self.setMinimumSize(940, 600)

        screen = self.screen() or QGuiApplication.primaryScreen()
        if screen is not None:
            avail = screen.availableGeometry()
            target_w = min(1380, int(avail.width() * 0.94))
            target_h = min(860, int(avail.height() * 0.92))
            self.resize(max(940, target_w), max(600, target_h))
        else:
            self.resize(1380, 860)

        self._ui_scale = compute_ui_scale(screen, self.size())
        app = QApplication.instance()
        if app is not None:
            app.setProperty("bpm_ui_scale", self._ui_scale)
        self._build_ui()
        self._layout_metrics = [
            (
                layout,
                (
                    layout.contentsMargins().left(),
                    layout.contentsMargins().top(),
                    layout.contentsMargins().right(),
                    layout.contentsMargins().bottom(),
                ),
                layout.spacing(),
            )
            for layout in self.findChildren(QLayout)
        ]
        self.statusBar().hide()
        self._bind_shortcuts()
        self._sync_header_to_active_court()
        self._set_connect_buttons()

        self._apply_ui_scale()
        window_handle = self.windowHandle()
        if window_handle is not None:
            window_handle.screenChanged.connect(self._on_screen_changed)

        if settings_notice:
            self.set_status(settings_notice)
            self.collect_tab.append_log(settings_notice)

        # Opt-in launch update check (default off — no network activity on launch).
        if self.user_settings.get("check_updates_on_launch"):
            self._check_for_updates(on_launch=True)

        # Live automatic update notifications: one quiet background check
        # shortly after the window shows, then every 30 minutes. Background
        # checks never pop dialogs — they only raise the UpdateBanner when a
        # newer release exists (explicit user request; supersedes the
        # no-network-on-launch rule for this single opt-out-able check).
        self._update_timer = QTimer(self)
        self._update_timer.setInterval(30 * 60 * 1000)
        self._update_timer.timeout.connect(
            lambda: self._check_for_updates(background=True)
        )
        QTimer.singleShot(90_000, lambda: self._check_for_updates(background=True))
        self._update_timer.start()

    # --- Responsive scaling -------------------------------------------------

    def resizeEvent(self, event: QResizeEvent) -> None:
        super().resizeEvent(event)
        self._maybe_update_ui_scale()

    def event(self, event: QEvent) -> bool:
        result = super().event(event)
        if event.type() in (QEvent.Type.Show, QEvent.Type.ScreenChangeInternal):
            self._maybe_update_ui_scale()
        return result

    def _on_screen_changed(self, screen: QScreen) -> None:
        self._maybe_update_ui_scale()

    def _maybe_update_ui_scale(self) -> None:
        if not hasattr(self, "_layout_metrics"):
            return
        scale = compute_ui_scale(self.screen(), self.size())
        if abs(scale - self._ui_scale) < 0.01:
            return
        self._apply_ui_scale()

    def _style_header_menu_button(self, button: QPushButton, scale: float) -> None:
        radius = f"{scale_px(6, scale)}px"
        padding = f"{scale_px(5, scale)}px {scale_px(10, scale)}px"
        if button.objectName() == "DangerButton":
            button.setStyleSheet(
                "QPushButton#DangerButton {"
                "  background-color: #2c1820;"
                "  border: 1px solid #5c2633;"
                f"  border-radius: {radius};"
                "  color: #f87171;"
                "  font-weight: 600;"
                "  text-align: left;"
                f"  padding: {padding};"
                f"  margin-bottom: {scale_px(3, scale)}px;"
                "}"
                "QPushButton#DangerButton:hover {"
                "  background-color: #3b1e29;"
                "  border-color: #7f2d3f;"
                "  color: #fca5a5;"
                "}"
            )
        else:
            button.setStyleSheet(
                "QPushButton {"
                "  background-color: transparent;"
                "  border: 1px solid transparent;"
                f"  border-radius: {radius};"
                "  color: #cbd5e1;"
                "  font-weight: 500;"
                "  text-align: left;"
                f"  padding: {padding};"
                "}"
                "QPushButton:hover {"
                "  background-color: #283242;"
                "  color: #f8fafc;"
                "}"
            )

    def _connect_dot_diameter(self, scale: float) -> int:
        return max(4, (scale_px(8, scale) // 2) * 2)

    def _connect_dot_color(self) -> str:
        if self._connected:
            return "#10b981"
        if self._connect_failed:
            return "#ef4444"
        return "#64748b" if self._active_court() is None else "#94a3b8"

    def _apply_ui_scale(self) -> None:
        scale = compute_ui_scale(self.screen(), self.size())
        previous_scale = self._ui_scale
        self._ui_scale = scale

        app = QApplication.instance()
        if app is not None:
            app.setStyleSheet(build_stylesheet(scale))
            app.setProperty("bpm_ui_scale", scale)

        if hasattr(self, "app_badge"):
            self._set_badge_pixmap(scale_px(36, scale))
        if hasattr(self, "menu_btn"):
            self.menu_btn.set_scaled_size(scale)
        if hasattr(self, "menu"):
            self.menu.setStyleSheet(
                "QMenu#HeaderMenu {"
                "  background-color: #1a212e;"
                "  border: 1px solid #2e3848;"
                f"  border-radius: {scale_px(8, scale)}px;"
                f"  padding: {scale_px(6, scale)}px;"
                "}"
            )
        if hasattr(self, "menu"):
            menu_buttons = [
                action.defaultWidget()
                for action in self.menu.actions()
                if isinstance(action.defaultWidget(), QPushButton)
            ]
            for button in menu_buttons:
                self._style_header_menu_button(button, scale)
                button.setSizePolicy(
                    QSizePolicy.Policy.Preferred, button.sizePolicy().verticalPolicy()
                )
            menu_width = max(
                [scale_px(168, scale)]
                + [button.sizeHint().width() for button in menu_buttons]
            )
            for button in menu_buttons:
                button.setMinimumWidth(menu_width)

        if hasattr(self, "_layout_metrics"):
            for layout, margins, spacing in self._layout_metrics:
                layout.setContentsMargins(*scale_margins(margins, scale))
                if spacing >= 0:
                    layout.setSpacing(scale_px(spacing, scale))

        self._rescale_monospace_fonts(scale, previous_scale)

        for button in self.findChildren(QPushButton):
            if isinstance(button, _DotsMenuButton):
                continue
            button.setSizePolicy(
                QSizePolicy.Policy.Preferred, button.sizePolicy().verticalPolicy()
            )
            button.setMinimumWidth(0)
        for checkbox in self.findChildren(QCheckBox):
            checkbox.setSizePolicy(
                QSizePolicy.Policy.Preferred, checkbox.sizePolicy().verticalPolicy()
            )
            checkbox.setMinimumWidth(0)

        if hasattr(self, "connect_dot"):
            dot = self._connect_dot_diameter(scale)
            self.connect_dot.setFixedSize(dot, dot)
            color = self._connect_dot_color()
            self.connect_dot.setStyleSheet(
                f"background-color: {color}; border-radius: {dot // 2}px; border: none;"
            )
            btn_inner = self.connect_btn.layout()
            if btn_inner is not None:
                btn_inner.setContentsMargins(*scale_margins((12, 6, 12, 6), scale))
                btn_inner.setSpacing(scale_px(6, scale))
                constraint = QHBoxLayout.SizeConstraint.SetFixedSize
                if btn_inner.sizeConstraint() == constraint:
                    btn_inner.activate()
            self._sync_connect_btn_size()
        if hasattr(self, "collect_tab"):
            self.collect_tab.splitter.setHandleWidth(scale_px(12, scale))
            icon_side = scale_px(14, scale)
            if hasattr(self.collect_tab, "expand_log_btn") and self.collect_tab.expand_log_btn is not None:
                self.collect_tab.expand_log_btn.setIconSize(QSize(icon_side, icon_side))

    def _rescale_monospace_fonts(self, scale: float, previous_scale: float) -> None:
        for widget in self.findChildren(QWidget):
            font = widget.font()
            if font.styleHint() == QFont.StyleHint.Monospace:
                base_size = max(6, round(font.pointSizeF() / previous_scale))
                widget.setFont(mono_font(base_size, scale))

        for table in self.findChildren(QTableWidget):
            for row in range(table.rowCount()):
                for column in range(table.columnCount()):
                    item = table.item(row, column)
                    if item is None:
                        continue
                    font = item.font()
                    if font.styleHint() == QFont.StyleHint.Monospace:
                        base_size = max(6, round(font.pointSizeF() / previous_scale))
                        item.setFont(mono_font(base_size, scale))

    # ------------------------------------------------------------------------

    def _apply_user_settings_to_config(self) -> None:
        out_cfg = self.config.setdefault("output", {})
        if self.user_settings.get("output_dir"):
            out_cfg["dir"] = self.user_settings["output_dir"]
        if self.user_settings.get("log_dir"):
            out_cfg["log_dir"] = self.user_settings["log_dir"]
        browser_cfg = self.config.setdefault("browser", {})
        if "browser_executable" in self.user_settings:
            browser_cfg["executable_path"] = self.user_settings["browser_executable"] or None

    def _set_badge_pixmap(self, side: int) -> None:
        """Size the header badge to ``side`` px; the QSS border takes 1px per
        edge, so the pixmap must fit the inner area or sizeHint exceeds width."""
        self.app_badge.setFixedSize(side, side)
        if not self._badge_icon_path.exists():
            self.app_badge.setText("⚖")
            return
        pix = QPixmap(str(self._badge_icon_path))
        inner = max(4, side - 2)
        self.app_badge.setPixmap(
            pix.scaled(
                inner,
                inner,
                Qt.AspectRatioMode.KeepAspectRatio,
                Qt.TransformationMode.SmoothTransformation,
            )
        )

    def _build_ui(self) -> None:
        central = QWidget()
        self.setCentralWidget(central)
        main_layout = QVBoxLayout(central)
        main_layout.setContentsMargins(12, 10, 12, 12)
        main_layout.setSpacing(10)

        # 1. Header bar: icon badge + title + version subtitle, then 3-dot overflow menu
        header = QFrame()
        header.setObjectName("HeaderBar")
        hdr_layout = QHBoxLayout(header)
        hdr_layout.setContentsMargins(14, 10, 14, 10)
        hdr_layout.setSpacing(10)

        self.app_badge = QLabel()
        self.app_badge.setObjectName("AppBadge")
        self._badge_icon_path = app_root() / "assets" / "app_icon.png"
        self._set_badge_pixmap(36)
        self.app_badge.setAlignment(Qt.AlignmentFlag.AlignCenter)
        hdr_layout.addWidget(self.app_badge)

        title_block = QVBoxLayout()
        title_block.setContentsMargins(0, 0, 0, 0)
        title_block.setSpacing(1)
        title_lbl = QLabel(APP_TITLE)
        title_lbl.setObjectName("TitleLabel")
        title_block.addWidget(title_lbl)
        subtitle_lbl = QLabel(f"v{__version__} • Live")
        subtitle_lbl.setObjectName("VersionLabel")
        title_block.addWidget(subtitle_lbl)
        hdr_layout.addLayout(title_block)

        hdr_layout.addStretch()

        self.menu_btn = _DotsMenuButton(self)

        self.menu = QMenu(self)
        self.menu.setObjectName("HeaderMenu")
        self.menu.setStyleSheet(
            "QMenu#HeaderMenu {"
            "  background-color: #1a212e;"
            "  border: 1px solid #2e3848;"
            "  border-radius: 8px;"
            "  padding: 6px;"
            "}"
        )

        def _add_menu_button(
            text: str,
            handler: Any,
            *,
            danger: bool = False,
        ) -> QPushButton:
            action = QWidgetAction(self.menu)
            btn = QPushButton(text)
            btn.setCursor(Qt.CursorShape.PointingHandCursor)
            btn.setMinimumWidth(168)
            if danger:
                btn.setObjectName("DangerButton")
                btn.setStyleSheet(
                    "QPushButton#DangerButton {"
                    "  background-color: #2c1820;"
                    "  border: 1px solid #5c2633;"
                    "  border-radius: 6px;"
                    "  color: #f87171;"
                    "  font-weight: 600;"
                    "  text-align: left;"
                    "  padding: 7px 12px;"
                    "  margin-bottom: 3px;"
                    "}"
                    "QPushButton#DangerButton:hover {"
                    "  background-color: #3b1e29;"
                    "  border-color: #7f2d3f;"
                    "  color: #fca5a5;"
                    "}"
                )
            else:
                btn.setStyleSheet(
                    "QPushButton {"
                    "  background-color: transparent;"
                    "  border: 1px solid transparent;"
                    "  border-radius: 6px;"
                    "  color: #cbd5e1;"
                    "  font-weight: 500;"
                    "  text-align: left;"
                    "  padding: 7px 12px;"
                    "}"
                    "QPushButton:hover {"
                    "  background-color: #283242;"
                    "  color: #f8fafc;"
                    "}"
                )

            def _triggered() -> None:
                self.menu.close()
                handler()

            btn.clicked.connect(_triggered)
            action.setDefaultWidget(btn)
            self.menu.addAction(action)
            return btn

        self.clear_btn = _add_menu_button(
            "🗑  Clear / Reset All",
            self._on_menu_clear_clicked,
            danger=True,
        )
        self.logs_btn = _add_menu_button("▤  Logs", self._open_logs_folder)
        self.check_updates_btn = _add_menu_button("↻  Check for Updates", self._check_for_updates)
        self.about_btn = _add_menu_button("ⓘ  About", self._open_about)

        self.menu_btn.clicked.connect(self._show_header_menu)
        hdr_layout.addWidget(self.menu_btn)

        main_layout.addWidget(header)

        # 2. Navigation tab bar row (placed ABOVE Assigned Court card)
        self.tab_bar = QTabBar()
        self.tab_bar.setExpanding(False)
        self.tab_bar.setDrawBase(False)
        self.tab_bar.addTab("Manual Court Collection")
        self.tab_bar.addTab("Auto-Process(Include/Exclude)")
        main_layout.addWidget(self.tab_bar)

        # 3. Assigned Court card: full-width, directly under the navigation tabs
        self.court_bar = QFrame()
        self.court_bar.setObjectName("CourtBar")
        court_card_layout = QVBoxLayout(self.court_bar)
        court_card_layout.setContentsMargins(14, 10, 14, 10)
        court_card_layout.setSpacing(8)

        step1_row = QHBoxLayout()
        step1_row.setContentsMargins(0, 0, 0, 0)
        self.step1_pill = QLabel("1. Select an assigned court and click Connect")
        self.step1_pill.setObjectName("StepGuidePill")
        step1_row.addWidget(self.step1_pill)
        step1_row.addStretch()
        court_card_layout.addLayout(step1_row)

        court_layout = QHBoxLayout()
        court_layout.setContentsMargins(0, 0, 0, 0)
        court_layout.setSpacing(10)

        court_lbl = QLabel("Assigned Court:")
        court_lbl.setObjectName("SecondaryLabel")
        court_layout.addWidget(court_lbl)

        self.court_combo = QComboBox()
        self.court_combo.setSizeAdjustPolicy(
            QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon
        )
        self._populate_court_dropdown()
        self.court_combo.currentIndexChanged.connect(self._on_court_selection_changed)
        court_layout.addWidget(self.court_combo)

        self.connect_btn = QPushButton()
        self.connect_btn.setObjectName("ConnectButton")
        self.connect_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.connect_btn.setStyleSheet("QPushButton#ConnectButton { padding: 0px; }")
        self.connect_btn.clicked.connect(self._on_connect_clicked)

        btn_inner = QHBoxLayout(self.connect_btn)
        btn_inner.setContentsMargins(12, 6, 12, 6)
        btn_inner.setSpacing(6)
        btn_inner.setSizeConstraint(QHBoxLayout.SizeConstraint.SetFixedSize)

        self.connect_dot = QFrame()
        self.connect_dot.setFixedSize(8, 8)
        self.connect_dot.setStyleSheet(
            "background-color: #64748b; border-radius: 4px; border: none;"
        )
        btn_inner.addWidget(self.connect_dot, 0, Qt.AlignmentFlag.AlignVCenter)

        self.connect_label = QLabel("Connect")
        self.connect_label.setStyleSheet(
            "background: transparent; border: none; font-weight: 600; color: #cbd5e1;"
        )
        btn_inner.addWidget(self.connect_label, 0, Qt.AlignmentFlag.AlignVCenter)

        court_layout.addWidget(self.connect_btn, 0, Qt.AlignmentFlag.AlignVCenter)

        self.open_sites_btn = QPushButton("↗  Open Court Sites")
        self.open_sites_btn.clicked.connect(self._open_court_sites)
        court_layout.addWidget(self.open_sites_btn)

        self.workflow_guide_btn = QPushButton("📖  NY Workflow Guide")
        self.workflow_guide_btn.setObjectName("SecondaryButton")
        self.workflow_guide_btn.setStyleSheet(
            "QPushButton#SecondaryButton {"
            "  background-color: transparent;"
            "  border: 1px solid transparent;"
            "  color: #cbd5e1;"
            "  font-weight: 500;"
            "  text-align: left;"
            "  padding: 7px 12px;"
            "}"
            "QPushButton#SecondaryButton:hover {"
            "  background-color: #283242;"
            "  color: #f8fafc;"
            "}"
        )
        self.workflow_guide_btn.clicked.connect(self._open_workflow_guide_dialog)
        self.workflow_guide_btn.setVisible(False)
        court_layout.addWidget(self.workflow_guide_btn)
        court_layout.addStretch()

        court_card_layout.addLayout(court_layout)
        main_layout.addWidget(self.court_bar)

        # 3.5 Update banner: hidden until a newer GitHub release is found.
        self.update_banner = QFrame()
        self.update_banner.setObjectName("UpdateBanner")
        self.update_banner.setVisible(False)
        banner_layout = QHBoxLayout(self.update_banner)
        banner_layout.setContentsMargins(14, 8, 14, 8)
        banner_layout.setSpacing(10)

        badge = QLabel("↑")
        badge.setObjectName("UpdateBannerBadge")
        badge.setFixedSize(18, 18)
        badge.setAlignment(Qt.AlignmentFlag.AlignCenter)
        banner_layout.addWidget(badge, 0, Qt.AlignmentFlag.AlignVCenter)

        banner_msg = QLabel("Update available:")
        banner_msg.setObjectName("UpdateBannerTitle")
        banner_layout.addWidget(banner_msg, 0, Qt.AlignmentFlag.AlignVCenter)

        self.update_banner_version = QLabel("")
        self.update_banner_version.setObjectName("UpdateBannerDetail")
        banner_layout.addWidget(self.update_banner_version, 0, Qt.AlignmentFlag.AlignVCenter)

        self.update_banner_build = QLabel("")
        self.update_banner_build.setObjectName("UpdateBannerMuted")
        banner_layout.addWidget(self.update_banner_build, 0, Qt.AlignmentFlag.AlignVCenter)

        banner_layout.addStretch()

        self.update_banner_open_btn = QPushButton("View Update")
        self.update_banner_open_btn.setObjectName("PrimaryButton")
        self.update_banner_open_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.update_banner_open_btn.setStyleSheet(
            "QPushButton#PrimaryButton {"
            "  padding: 4px 12px;"
            "  font-weight: 600;"
            "}"
        )
        self.update_banner_open_btn.clicked.connect(self._open_update_download_page)
        banner_layout.addWidget(self.update_banner_open_btn, 0, Qt.AlignmentFlag.AlignVCenter)

        self.update_banner_dismiss_btn = QPushButton("×")
        self.update_banner_dismiss_btn.setObjectName("UpdateBannerDismiss")
        self.update_banner_dismiss_btn.setFixedSize(26, 26)
        self.update_banner_dismiss_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.update_banner_dismiss_btn.setFlat(True)
        self.update_banner_dismiss_btn.setToolTip("Dismiss for this session")
        self.update_banner_dismiss_btn.setStyleSheet(
            "QPushButton#UpdateBannerDismiss {"
            "  background: transparent;"
            "  border: none;"
            "  border-radius: 6px;"
            "  color: #94a3b8;"
            "  font-weight: 600;"
            "  font-size: 14px;"
            "  padding: 0px;"
            "}"
            "QPushButton#UpdateBannerDismiss:hover {"
            "  background-color: #283242;"
            "  color: #f1f5f9;"
            "}"
        )
        self.update_banner_dismiss_btn.clicked.connect(self.update_banner.hide)
        banner_layout.addWidget(self.update_banner_dismiss_btn, 0, Qt.AlignmentFlag.AlignVCenter)

        main_layout.addWidget(self.update_banner)

        # 4. Stacked tab pages
        self.tab_stack = QStackedWidget()
        self.collect_tab = CollectTab(
            self.config,
            on_status=self.set_status,
            on_state_changed=self._refresh_secondary_tabs,
        )
        self.collect_tab.months_fetched.connect(self._on_months_fetched)
        self.auto_process_tab = AutoProcessTab(
            self.config,
            on_status=self.set_status,
        )
        self.auto_process_tab.folders_changed.connect(self._on_auto_process_folders_changed)
        self.auto_process_tab.lexis_site_changed.connect(self._on_auto_process_lexis_site_changed)

        self._court_panels = {"ny_ad2": self.collect_tab}
        # Set initial NY panel as active
        if hasattr(self.collect_tab, "set_active"):
            self.collect_tab.set_active(True)
        self.court_stack = QStackedWidget()
        self.court_stack.addWidget(self.collect_tab)
        self.tab_stack.addWidget(self.court_stack)
        self.tab_stack.addWidget(self.auto_process_tab)

        self.tab_bar.currentChanged.connect(self._on_tab_changed)
        main_layout.addWidget(self.tab_stack, 1)
        self._on_tab_changed(self.tab_bar.currentIndex())

    def _populate_court_dropdown(self) -> None:
        self.court_combo.addItem("Select a court...")
        self.court_combo.addItem("New York — AD2 (NYSCEF)")
        self.court_combo.addItem("Kentucky — C-Track (KYCOA / KYSUP) — coming later")
        self.court_combo.addItem("Ohio — 2nd District (OHCOA)")

        model = self.court_combo.model()
        if isinstance(model, QStandardItemModel):
            for disabled_row in (2,):
                item = model.item(disabled_row)
                if item is not None:
                    item.setEnabled(False)
        self.court_combo.setMinimumContentsLength(
            max(len(self.court_combo.itemText(i)) for i in range(self.court_combo.count()))
        )
        self.court_combo.setMinimumWidth(max(180, self.court_combo.sizeHint().width()))

    def _bind_shortcuts(self) -> None:
        """Bind keyboard shortcuts to the active court panel."""
        # Use a lambda to dynamically resolve the active panel at shortcut time
        QShortcut(QKeySequence("Ctrl+R"), self, activated=lambda: self._get_active_panel().start_scan() if hasattr(self._get_active_panel(), 'start_scan') else None)
        QShortcut(QKeySequence("Esc"), self, activated=lambda: self._get_active_panel().stop_active_worker())
        QShortcut(QKeySequence("Ctrl+L"), self, activated=lambda: self._get_active_panel().scan_log.setFocus() if hasattr(self._get_active_panel(), 'scan_log') else None)

    def set_status(self, message: str) -> None:
        """Do not display messages in the bottom QMainWindow status bar."""
        pass

    def _on_court_selection_changed(self, index: int) -> None:
        if self.collect_tab.is_busy():
            # Check if the outgoing court is busy
            outgoing_court_name = self.court_combo.currentText()
            confirm_dialog = QMessageBox()
            confirm_dialog.setIcon(QMessageBox.Question)
            confirm_dialog.setWindowTitle("Confirm Court Switch")
            confirm_dialog.setText(f"{outgoing_court_name} is currently scanning or downloading.\n"
                                 f"Stop the active job and switch to {outgoing_court_name}?")
            confirm_dialog.setStandardButtons(QMessageBox.Yes | QMessageBox.Cancel)
            confirm_dialog.setDefaultButton(QMessageBox.Cancel)

            confirm_result = confirm_dialog.exec()
            if confirm_result == QMessageBox.Cancel:
                # Revert the Assigned Court combo box back to the previous court
                self.court_combo.blockSignals(True)
                self.court_combo.setCurrentIndex(index)
                self.court_combo.blockSignals(False)
                return
            else:
                # Stop the active job and disconnect browser
                self.collect_tab.stop_active_worker()
                # Disconnect the outgoing panel
                if hasattr(self.collect_tab, "disconnect"):
                    self.collect_tab.disconnect()

        text = self.court_combo.currentText()
        if text == "New York — AD2 (NYSCEF)":
            court_id = "ny_ad2"
        elif text == "Ohio — 2nd District (OHCOA)":
            court_id = "Ohio"
        else:
            return

        # Deactivate the old panel before switching
        old_panel = self._get_active_panel()
        if hasattr(old_panel, "set_active"):
            old_panel.set_active(False)

        if court_id not in self._court_panels:
            panel = create_court_panel(court_id, self.config, self.set_status, self._refresh_secondary_tabs, self)
            self._court_panels[court_id] = panel
            self.court_stack.addWidget(panel)
        self.collect_tab = self._court_panels[court_id]
        # Activate the new panel
        if hasattr(self.collect_tab, "set_active"):
            self.collect_tab.set_active(True)
        self.court_stack.setCurrentWidget(self.collect_tab)
        self.collect_tab.update_config(self.config)
        self._connect_failed = False
        self._sync_header_to_active_court()
        self._set_connect_buttons()

    def _active_court(self) -> str | None:
        if self.court_combo.currentIndex() <= 0:
            return None
        return self.court_combo.currentText()

    def _get_active_panel(self) -> QWidget:
        """Return the currently active court panel."""
        court_text = self._active_court()
        if court_text is None:
            return self.collect_tab  # Default to NY AD2 panel

        if court_text == "New York — AD2 (NYSCEF)":
            court_id = "ny_ad2"
        elif court_text == "Ohio — 2nd District (OHCOA)":
            court_id = "Ohio"
        else:
            return self.collect_tab  # Default to NY AD2 panel

        return self._court_panels.get(court_id, self.collect_tab)

    def _sync_header_to_active_court(self) -> None:
        """Sync header buttons, connect state, and status bar to the active court."""
        court = self._active_court()
        if court is None:
            return

        # Map display text to court_id for panel lookup
        if court == "New York — AD2 (NYSCEF)":
            court_id = "ny_ad2"
        elif court == "Ohio — 2nd District (OHCOA)":
            court_id = "Ohio"
        else:
            court_id = "ny_ad2"  # fallback

        panel = self._court_panels.get(court_id)

        # Get connection state from the active panel
        connection_state = "idle"  # Default for NY AD2
        if panel is not None and hasattr(panel, "connection_state"):
            connection_state = panel.connection_state()

        # Strictly derive ALL header flags from the newly active panel's own
        # state — the previous court's flags must never bleed over.
        self._connected = (connection_state == "connected")
        self._connecting = (connection_state == "connecting")
        self._connect_failed = (connection_state == "failed")
        self._set_connect_buttons()

        # Update open_sites_btn and workflow_guide_btn
        self.open_sites_btn.setEnabled(court is not None)
        self.workflow_guide_btn.setVisible(court == NY_AD2_COURT_LABEL)

        # Update status bar - only active court should update it
        if panel is not None and hasattr(panel, "update_status_bar"):
            panel.update_status_bar()

    def _sync_connect_btn_size(self) -> None:
        scale = self._ui_scale
        self.connect_label.adjustSize()
        dot = self._connect_dot_diameter(scale)
        gap = scale_px(6, scale)
        dot_w = (dot + gap) if self.connect_dot.isVisible() else 0
        # The inner layout is SetFixedSize with unscaled margins, so derive the
        # width from it directly — a hand-rolled formula drifts out of sync
        # whenever scale_px rounds differently than the layout's own math.
        inner = self.connect_btn.layout()
        if inner is not None:
            total_w = inner.sizeHint().width()
        else:
            margin = scale_px(12, scale)
            total_w = 2 * margin + dot_w + self.connect_label.sizeHint().width() + scale_px(10, scale)
        total_h = max(scale_px(30, scale), self.connect_label.sizeHint().height() + 2 * scale_px(6, scale))
        self.connect_btn.setFixedSize(total_w, total_h)

    def _advance_connect_spinner(self) -> None:
        self._spinner_idx = (self._spinner_idx + 1) % len(self._SPINNER_FRAMES)
        frame = self._SPINNER_FRAMES[self._spinner_idx]
        self.connect_label.setText(f"{frame} Connecting...")
        self._sync_connect_btn_size()

    def _set_connect_buttons(self) -> None:
        court = self._active_court()
        busy = self.collect_tab.is_busy()
        self.open_sites_btn.setEnabled(court is not None)
        self.workflow_guide_btn.setVisible(
            court == NY_AD2_COURT_LABEL
        )
        connect_worker_running = (
            self._connect_worker is not None and self._connect_worker.isRunning()
        )
        self.connect_btn.setEnabled(
            court is not None
            and not busy
            and not self._connecting
            and (self._connected or not connect_worker_running)
        )

        if self._connecting:
            self.connect_btn.setToolTip("")
            if not self._connect_timer.isActive():
                self._spinner_idx = 0
                self._connect_timer.start()
            state = "connecting"
            self.connect_dot.setVisible(False)
            self.connect_label.setText(f"{self._SPINNER_FRAMES[self._spinner_idx]} Connecting...")
            self.connect_label.setStyleSheet(
                "background: transparent; border: none; font-weight: 600; color: #fbbf24;"
            )
        else:
            if self._connect_timer.isActive():
                self._connect_timer.stop()
            self.connect_dot.setVisible(True)
            if self._connected:
                state = "connected"
                dot_color = "#10b981"
                text_color = "#34d399"
                label = "Connected"
                self.connect_btn.setToolTip("Click to disconnect")
            elif self._connect_failed:
                state = "failed"
                dot_color = "#ef4444"
                text_color = "#f87171"
                label = "Failed — Retry"
                self.connect_btn.setToolTip("")
            else:
                state = ""
                dot_color = "#64748b" if court is None else "#94a3b8"
                text_color = "#64748b" if court is None else "#cbd5e1"
                label = "Connect"
                self.connect_btn.setToolTip("")

            dot = self._connect_dot_diameter(self._ui_scale)
            self.connect_dot.setFixedSize(dot, dot)
            self.connect_dot.setStyleSheet(
                f"background-color: {dot_color}; border-radius: {dot // 2}px; border: none;"
            )
            self.connect_label.setText(label)
            self.connect_label.setStyleSheet(
                f"background: transparent; border: none; font-weight: 600; color: {text_color};"
            )

        self.connect_btn.setProperty("state", state)
        self.connect_btn.style().unpolish(self.connect_btn)
        self.connect_btn.style().polish(self.connect_btn)
        self._sync_connect_btn_size()

    def _on_connect_clicked(self) -> None:
        if self._active_court() is None:
            self.set_status("Select a court before connecting.")
            return
        if self._connected:
            self._disconnect_court_browser()
            return
        if self._connecting or (
            self._connect_worker is not None and self._connect_worker.isRunning()
        ):
            return

        self._connected = False
        self._connect_failed = False
        self._connecting = True
        self._set_connect_buttons()
        message = "Connecting to handdowns page…"
        self.set_status(message)
        self.collect_tab.append_log(message, "PROCESSING")

        # For OH 2nd District, trigger filter loading via on_connect()
        court_text = self._active_court()
        court_id = "Ohio" if court_text == "Ohio — 2nd District (OHCOA)" else "ny_ad2"
        if court_id == "Ohio" and hasattr(self.collect_tab, "on_connect"):
            self.collect_tab.on_connect()
            return  # OH 2nd loads filters directly, no ConnectBrowserWorker

        worker = ConnectBrowserWorker(self.config, parent=self)
        self._connect_worker = worker
        # Capture the NY panel now: the worker only ever runs for NY, and
        # self.collect_tab may point at the Ohio panel if the user switches
        # courts mid-connect.
        ny_panel = self._court_panels.get("ny_ad2")
        worker.log_message.connect(
            lambda msg, panel=ny_panel: (
                panel.append_log(msg, "INFO") if panel is not None else None
            )
        )
        worker.months_loaded.connect(self._on_connect_months_loaded)
        worker.state_updated.connect(self.collect_tab._on_state_updated)
        worker.failed.connect(self._on_connect_failed)
        worker.browser_closed.connect(self._on_connect_browser_closed)
        worker.verification_required.connect(
            self.collect_tab._on_verification_required
        )
        worker.verification_cleared.connect(
            self.collect_tab._on_verification_cleared
        )
        worker.retrieval_phase_changed.connect(
            self.collect_tab.set_retrieval_phase
        )
        worker.finished.connect(self._on_connect_worker_finished)
        worker.start()

    def _on_months_fetched(self, count: int) -> None:
        # NY CollectTab signal — connection state belongs to the NY panel;
        # the header only flips when NY is the active court.
        ny_panel = self._court_panels.get("ny_ad2")
        if ny_panel is not None and hasattr(ny_panel, "set_connection_state"):
            ny_panel.set_connection_state("connected" if count > 0 else "failed")
        if self._get_active_panel() is not ny_panel:
            return
        self._connecting = False
        self._connected = count > 0
        self._connect_failed = count <= 0
        self._set_connect_buttons()
        if count > 0:
            message = f"Connected — {count} months available"
        else:
            message = "Connection failed — click Connect to retry"
        self.set_status(message)

    def _on_connect_months_loaded(self, months: list[Any]) -> None:
        # NY ConnectBrowserWorker callback — months and connection state
        # belong to the NY panel regardless of which court is active.
        ny_panel = self._court_panels.get("ny_ad2")
        if ny_panel is not None:
            ny_panel._on_months_loaded(months)
            if hasattr(ny_panel, "set_connection_state"):
                ny_panel.set_connection_state("connected")
        if self._get_active_panel() is not ny_panel:
            return
        self._connecting = False
        self._connected = True
        self._connect_failed = False
        self._set_connect_buttons()
        self.set_status(f"Connected — {len(months)} months available")

    def _on_connect_failed(self, error: str) -> None:
        # NY ConnectBrowserWorker callback — failure state belongs to the
        # NY panel; the header only flips when NY is the active court.
        ny_panel = self._court_panels.get("ny_ad2")
        if ny_panel is not None:
            if hasattr(ny_panel, "set_connection_state"):
                ny_panel.set_connection_state("failed")
            ny_panel.append_log(f"Connection failed: {error}", "ERROR")
        if self._get_active_panel() is not ny_panel:
            return
        self._connecting = False
        self._connected = False
        self._connect_failed = True
        self._set_connect_buttons()
        self.set_status("Connection failed — click Connect to retry")

    def _on_connect_browser_closed(self) -> None:
        # NY ConnectBrowserWorker callback — always target the NY panel,
        # never the (possibly Ohio) active panel. Header state only changes
        # when NY is the court the user is looking at.
        ny_panel = self._court_panels.get("ny_ad2")
        active_is_ny = self._get_active_panel() is ny_panel
        if active_is_ny and self._connected:
            return
        if ny_panel is not None:
            ny_panel.clear_connection()
            ny_panel.append_log("Court browser closed.", "INFO")
            if hasattr(ny_panel, "set_connection_state"):
                ny_panel.set_connection_state("idle")
        if not active_is_ny:
            return
        self._connecting = False
        self._connected = False
        self._connect_failed = False
        self._set_connect_buttons()
        self.set_status("Disconnected.")

    def _on_connect_worker_finished(self) -> None:
        worker = self._connect_worker
        if worker is None:
            return
        if worker.isRunning():
            return
        self._connect_worker = None
        # NY ConnectBrowserWorker callback — an un-connected NY worker
        # leaves the NY panel idle, never the (possibly Ohio) active panel.
        ny_panel = self._court_panels.get("ny_ad2")
        if ny_panel is not None and not (
            self._get_active_panel() is ny_panel and self._connected
        ):
            if hasattr(ny_panel, "set_connection_state"):
                ny_panel.set_connection_state("idle")
        if self._get_active_panel() is not ny_panel:
            return
        if not self._connected:
            self._connecting = False
            self._set_connect_buttons()

    def _disconnect_court_browser(self) -> bool:
        # Only the NY ConnectBrowserWorker / NY panel are touched here —
        # this can run while Ohio is the active panel (e.g. from
        # _apply_clear_reset), and must not clear Ohio's connection.
        ny_panel = self._court_panels.get("ny_ad2")
        worker = self._connect_worker
        if worker is not None:
            worker.request_disconnect()
            if worker.isRunning() and not worker.wait(10000):
                message = "Could not close the court browser. Try disconnecting again."
                if ny_panel is not None:
                    ny_panel.append_log(message, "ERROR")
                self.set_status(message)
                return False
            adapter = getattr(worker, "adapter", None)
            if adapter is not None:
                try:
                    adapter.terminate_browser()
                except Exception as exc:
                    if ny_panel is not None:
                        ny_panel.append_log(
                            f"Could not terminate court browser: {exc}", "WARNING"
                        )
            self._connect_worker = None

        if ny_panel is not None:
            ny_panel.clear_connection()
            # Belt-and-braces: NY must never stay stuck reporting
            # "connected"/"connecting" after a disconnect.
            if hasattr(ny_panel, "set_connection_state"):
                ny_panel.set_connection_state("idle")
        if self._get_active_panel() is not ny_panel:
            return True
        self._connecting = False
        self._connected = False
        self._connect_failed = False
        self._set_connect_buttons()
        self.set_status("Disconnected.")
        return True

    def _open_court_sites(self) -> None:
        if self._active_court() is None:
            message = "Select a court before opening court sites."
            self.collect_tab.append_log(message, "WARNING")
            return

        urls = self.config.get("urls", {})
        sites = (
            ("NY handdowns", urls.get("handdowns")),
            ("NYSCEF CaseSearch", urls.get("case_search")),
        )
        missing: list[str] = []
        open_urls: list[str] = []
        for label, url in sites:
            if not url:
                missing.append(label)
                continue
            open_urls.append(url)

        if missing:
            message = f"Missing URL(s): {', '.join(missing)}"
            self.collect_tab.append_log(message, "ERROR")
            return

        # Detached, untracked Edge: if it is missing or fails to launch we
        # report the error and stop. No worker, queue, or adapter is touched.
        ok, message = open_in_msedge_immediately(open_urls)
        self.collect_tab.append_log(message, "INFO" if ok else "ERROR")

    def _on_auto_process_folders_changed(self, collected: str, processed: str) -> None:
        self.collect_tab.append_log(
            f"Auto-Process folders: collected={collected}, processed={processed}", "INFO"
        )

    def _on_auto_process_lexis_site_changed(self, label: str, url: str) -> None:
        self.collect_tab.append_log(f"Lexis site set: {label} ({url})", "INFO")

    def _on_tab_changed(self, idx: int) -> None:
        self.tab_stack.setCurrentIndex(idx)
        self.court_bar.setVisible(idx == 0)

    def _refresh_secondary_tabs(self) -> None:
        """Sync header Connect button with the active court panel's connection state.

        Each court panel reports its own connection state via connection_state();
        this method updates the header based on the currently active panel only.
        """
        active_panel = self._get_active_panel()
        if hasattr(active_panel, "connection_state"):
            state = active_panel.connection_state()
            if state == "connected":
                self._connecting = False
                self._connected = True
                self._connect_failed = False
            elif state == "failed":
                self._connecting = False
                self._connected = False
                self._connect_failed = True
            else:
                self._connecting = False
                self._connected = False
                self._connect_failed = False
        self._set_connect_buttons()

    def _on_menu_clear_clicked(self) -> None:
        dlg = ClearResetDialog(parent=self)
        if dlg.exec() != QDialog.DialogCode.Accepted:
            return
        self._apply_clear_reset(dlg.selections())

    def _apply_clear_reset(self, opts: dict[str, bool]) -> None:
        """Run the "Clear & Reset All" selections directly — no second dialog.

        This is the ONLY clear/reset interface: the legacy "Choose what to
        clear or delete" dialog (collect_tab._ResetOptionsDialog) is never
        opened from here.
        """
        import shutil
        from pathlib import Path

        from bpm_court_autoscan import chrome_profiles_dir, manual_collect_dir
        from bpm_court_autoscan.browser_session import terminate_all_browser_sessions

        done: list[str] = []

        # 1. Clear screen and current lists (tables, search text, logs, progress).
        if opts["clear_ui"]:
            for panel in self._court_panels.values():
                if hasattr(panel, "clear_screen_only"):
                    panel.clear_screen_only()
            done.append("screen and current lists")

        # 2. Clear saved cache and old logs (month/docket state, CSVs,
        #    screenshots, rotated app.log backups).
        if opts["clear_caches"]:
            log_dir = resolve_log_dir(self.config)
            removed = 0
            state_dir = log_dir / "state"
            if state_dir.exists():
                for f in sorted(state_dir.glob("*.json")):
                    f.unlink(missing_ok=True)
                    removed += 1
            for f in sorted(log_dir.glob("*.csv")):
                f.unlink(missing_ok=True)
                removed += 1
            shots = log_dir / "screenshots"
            if shots.exists():
                for f in sorted(shots.iterdir()):
                    if f.is_file():
                        f.unlink(missing_ok=True)
                        removed += 1
            for f in sorted(log_dir.glob("app.log.*")):
                f.unlink(missing_ok=True)
                removed += 1
            loader = getattr(self.collect_tab, "_load_cached_months_from_local_storage", None)
            if callable(loader):
                loader()
            done.append(f"cache and old logs ({removed} file(s))")

        # 3. Reset browser profile & connection: stop active workers,
        #    disconnect header Connect state, terminate launched Chrome
        #    processes, and delete every persistent profile directory.
        if opts["reset_profile"]:
            # Disconnect header ConnectBrowserWorker (NY) if active
            self._disconnect_court_browser()

            # Stop and clear connection state on all court panels (NY, Ohio, etc.)
            for panel in self._court_panels.values():
                if hasattr(panel, "is_busy") and panel.is_busy():
                    if hasattr(panel, "stop_active_worker"):
                        try:
                            panel.stop_active_worker()
                        except Exception:
                            pass
                if hasattr(panel, "disconnect"):
                    try:
                        panel.disconnect()
                    except Exception:
                        pass
                if hasattr(panel, "clear_connection"):
                    try:
                        panel.clear_connection()
                    except Exception:
                        pass

            terminate_all_browser_sessions()

            profiles_root = chrome_profiles_dir()
            cleared = 0
            locked: list[str] = []
            if profiles_root.exists():
                for profile in sorted(profiles_root.iterdir()):
                    if not profile.is_dir():
                        continue
                    try:
                        shutil.rmtree(profile)
                        cleared += 1
                    except PermissionError:
                        locked.append(profile.name)
                    except OSError:
                        # Fall back to clearing cookies/site data if root dir is locked
                        for pattern in ("Cookies*", "Site Data*"):
                            for item in sorted(
                                profile.rglob(pattern),
                                key=lambda p: len(p.parts),
                                reverse=True,
                            ):
                                try:
                                    if item.is_dir():
                                        shutil.rmtree(item, ignore_errors=True)
                                    else:
                                        item.unlink(missing_ok=True)
                                    cleared += 1
                                except OSError:
                                    pass

            # Force header Connect button back to idle state
            self._connected = False
            self._connecting = False
            self._connect_failed = False
            self._set_connect_buttons()

            if locked:
                done.append(
                    f"browser profile reset ({cleared} cleared; locked: {', '.join(locked)} — close Chrome and retry)"
                )
            else:
                done.append(f"browser profile and connection reset ({cleared} profile(s) removed)")

        # 4. Delete downloaded court files under Manual Collect Download.
        if opts["delete_downloads"]:
            mcd = manual_collect_dir()
            deleted = 0
            if mcd.exists():
                # Delete files first (deepest paths first so parents are safe),
                # then prune emptied directories bottom-up.
                for p in sorted(mcd.rglob("*"), key=lambda p: len(p.parts), reverse=True):
                    if p.is_file():
                        p.unlink(missing_ok=True)
                        deleted += 1
                for p in sorted(mcd.rglob("*"), key=lambda p: len(p.parts), reverse=True):
                    if p.is_dir():
                        try:
                            p.rmdir()  # prune emptied folders only
                        except OSError:
                            pass  # non-empty dir — skip safely
            done.append(f"downloaded court files ({deleted} file(s))")

        if done:
            self.collect_tab.append_log(
                "Clear & Reset All — done: " + "; ".join(done) + ".", "SUCCESS"
            )
        else:
            self.collect_tab.append_log("Clear & Reset All — nothing selected.", "INFO")
        self._sync_header_to_active_court()

    def _show_header_menu(self) -> None:
        self.menu.adjustSize()
        pos = self.menu_btn.mapToGlobal(self.menu_btn.rect().bottomLeft())
        menu_width = self.menu.sizeHint().width()
        pos.setX(pos.x() - menu_width + self.menu_btn.width())
        pos.setY(pos.y() + 4)
        self.menu.exec(pos)

    def _open_logs_folder(self) -> None:
        log_dir = resolve_log_dir(self.config)
        log_dir.mkdir(parents=True, exist_ok=True)
        QDesktopServices.openUrl(QUrl.fromLocalFile(str(log_dir)))

    # --- Update check -------------------------------------------------------

    def _check_for_updates(self, *, on_launch: bool = False, background: bool = False) -> None:
        if getattr(self, "_update_worker", None) is not None and self._update_worker.isRunning():
            return
        if not on_launch and not background:
            self.collect_tab.append_log("Checking for updates...")
            self.check_updates_btn.setEnabled(False)
        self._update_worker = UpdateCheckWorker(__version__, parent=self)
        self._update_worker.update_available.connect(self._on_update_available)
        self._update_worker.up_to_date.connect(
            lambda: self._on_update_up_to_date(on_launch, background)
        )
        self._update_worker.failed.connect(
            lambda msg: self._on_update_failed(msg, on_launch, background)
        )
        self._update_worker.finished.connect(self._update_worker.deleteLater)
        self._update_worker.finished.connect(lambda: setattr(self, "_update_worker", None))
        self._update_worker.start()

    def _maybe_check_for_updates_on_launch(self) -> None:
        if self.user_settings.get("check_updates_on_launch"):
            self._check_for_updates(on_launch=True)

    def _on_update_available(self, info: Any) -> None:
        self.check_updates_btn.setEnabled(True)
        self._last_update_info = info
        detail = f"v{info.version} (you're on v{__version__})"
        self.update_banner_version.setText(detail)
        build_date = getattr(info, "build_date", "") or ""
        self.update_banner_build.setText(
            f"Released {build_date}" if build_date else ""
        )
        self.update_banner.show()
        self.collect_tab.append_log(
            f"Update available: v{info.version} (you're on v{__version__})."
        )

    def _on_update_up_to_date(self, on_launch: bool = False, background: bool = False) -> None:
        self.check_updates_btn.setEnabled(True)
        if background:
            return
        self.collect_tab.append_log("You're up to date.")
        if not on_launch:
            QMessageBox.information(
                self,
                "BPM Court AutoScan",
                f"You're up to date\n\nBPM Court AutoScan v{__version__} is the latest release.",
            )

    def _on_update_failed(self, message: str, on_launch: bool = False, background: bool = False) -> None:
        self.check_updates_btn.setEnabled(True)
        if background:
            if "No published release" in message:
                self.collect_tab.append_log("You're up to date — no newer release on GitHub.", "INFO")
            else:
                self.collect_tab.append_log(f"Update check failed: {message}", "WARNING")
            return
        if "No published release" in message:
            self.collect_tab.append_log("You're up to date — no newer release on GitHub.", "INFO")
        else:
            self.collect_tab.append_log(f"Update check failed: {message}", "WARNING")
        if not on_launch and "No published release" not in message:
            QMessageBox.warning(
                self,
                "BPM Court AutoScan",
                f"Could not check for updates:\n\n{message}",
            )

    def _open_update_download_page(self) -> None:
        info = getattr(self, "_last_update_info", None)
        if info is None:
            return
        from bpm_court_autoscan.gui.update_dialog import UpdateDialog

        dlg = UpdateDialog(info, current_version=__version__, parent=self)
        dlg.exec()

    def _open_about(self) -> None:
        dlg = AboutDialog(
            config_path=self.config_path,
            settings_path=self.settings_path,
            on_open_settings=self._open_settings,
            parent=self,
        )
        dlg.exec()

    def _open_workflow_guide_dialog(self) -> None:
        if self._workflow_guide_dlg is None:
            dlg = NYWorkflowGuideDialog(parent=None)
            dlg.setWindowModality(Qt.WindowModality.ApplicationModal)

            # Center over MainWindow without tying the native HWND to it
            target = dlg.geometry()
            target.moveCenter(self.frameGeometry().center())
            screen = self.screen() or QGuiApplication.primaryScreen()
            if screen is not None:
                avail = screen.availableGeometry()
                x = max(avail.left(), min(target.left(), avail.right() - target.width()))
                y = max(avail.top(), min(target.top(), avail.bottom() - target.height()))
                dlg.move(x, y)
            else:
                dlg.move(target.topLeft())

            self._workflow_guide_dlg = dlg

        self._workflow_guide_dlg.exec()

    def _open_settings(self) -> None:
        dlg = SettingsDialog(self.user_settings, parent=self)
        if dlg.exec():
            self.user_settings = dlg.updated_settings(self.user_settings)
            save_settings(self.user_settings, self.settings_path)
            self._apply_user_settings_to_config()
            self.collect_tab.update_config(self.config)
            self.auto_process_tab.update_config(self.config)
            self.set_status("Settings saved.")

    def closeEvent(self, event: QCloseEvent) -> None:
        # Stop any active Auto-Process worker first.
        ap_tab = getattr(self, "auto_process_tab", None) or getattr(self, "collect_tab", None)
        # AutoProcessTab may live as an attribute; check common names.
        for candidate in (getattr(self, "auto_process_tab", None), getattr(self, "collect_tab", None)):
            if candidate is None:
                continue
            pw = getattr(candidate, "_processor_worker", None)
            if pw is not None and pw.isRunning():
                try:
                    pw.request_stop()
                    pw.wait(10000)
                except Exception:  # noqa: BLE001
                    pass
            lw = getattr(candidate, "_lexis_worker", None)
            if lw is not None and lw.isRunning():
                try:
                    lw.request_stop()
                    lw.wait(10000)
                except Exception:  # noqa: BLE001
                    pass

        if self.collect_tab.is_busy():
            reply = QMessageBox.question(
                self,
                "Stop Scan?",
                "Stop the current scan and close? Progress is saved.",
            )
            if reply != QMessageBox.StandardButton.Yes:
                event.ignore()
                return
            self.collect_tab.stop_active_worker()
            if self.collect_tab._worker is not None:
                self.collect_tab._worker.wait(10000)
        if not self._disconnect_court_browser():
            event.ignore()
            return
        if not self.collect_tab.close_month_browser():
            self.set_status("Close the live month browser and try again.")
            event.ignore()
            return
        if self._workflow_guide_dlg is not None:
            self._workflow_guide_dlg.close()
            self._workflow_guide_dlg.deleteLater()
            self._workflow_guide_dlg = None
        event.accept()