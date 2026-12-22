"""About and Settings dialogs."""

from __future__ import annotations

from pathlib import Path
from typing import Any

from PySide6.QtCore import QRect, Qt
from PySide6.QtGui import QPixmap
from PySide6.QtWidgets import (
    QApplication,
    QCheckBox,
    QDialog,
    QFileDialog,
    QFormLayout,
    QFrame,
    QHBoxLayout,
    QLabel,
    QLayout,
    QLineEdit,
    QPushButton,
    QSizePolicy,
    QVBoxLayout,
    QWidget,
)

from bpm_court_autoscan import APP_TITLE, __version__, BUILD_DATE, app_root
from bpm_court_autoscan.gui.responsive import scale_margins
from bpm_court_autoscan.gui.theme import mono_font
from bpm_court_autoscan.settings import DEFAULT_SETTINGS, default_settings_path


DIALOG_STYLE = """
QDialog {
    background-color: #141A21;
    color: #E6EDF3;
}
QLabel {
    color: #CBD5E1;
    background: transparent;
    border: none;
    font-size: 13px;
}
QLabel#DialogTitle {
    color: #F8FAFC;
    font-size: 16px;
    font-weight: 600;
}
QLabel#DialogSubtitle {
    color: #94A3B8;
    font-size: 12px;
}
QLabel#FormLabel {
    color: #CBD5E1;
    font-size: 12px;
    font-weight: 500;
}
QFrame#InfoCard {
    background-color: #1A222C;
    border: 1px solid #2A3441;
    border-radius: 8px;
}
QLabel#PathLabel {
    color: #94A3B8;
    background: transparent;
    border: none;
    font-size: 12px;
}
QFrame#Divider {
    background-color: #242E3A;
    max-height: 1px;
    min-height: 1px;
    border: none;
}
QLineEdit, QComboBox {
    background-color: #1C242E;
    color: #F1F5F9;
    border: 1px solid #2E3A48;
    border-radius: 6px;
    padding: 6px 10px;
    min-height: 20px;
    selection-background-color: #10B981;
    selection-color: #0B1410;
}
QLineEdit:focus, QComboBox:focus {
    border: 1px solid #10B981;
}
QComboBox::drop-down {
    border: none;
    width: 24px;
}
QComboBox QAbstractItemView {
    background-color: #1C242E;
    color: #F1F5F9;
    border: 1px solid #2E3A48;
    selection-background-color: #10B981;
    selection-color: #0B1410;
    outline: none;
}
QPushButton {
    background-color: #1E2631;
    color: #E2E8F0;
    border: 1px solid #334155;
    border-radius: 6px;
    padding: 6px 14px;
    font-size: 12px;
    font-weight: 500;
    min-height: 20px;
}
QPushButton:hover {
    background-color: #273140;
    border-color: #475569;
}
QPushButton:pressed {
    background-color: #1A222C;
}
QPushButton#PrimaryButton {
    background-color: #10B981;
    color: #071A12;
    border: 1px solid #10B981;
    font-weight: 600;
}
QPushButton#PrimaryButton:hover {
    background-color: #34D399;
    border-color: #34D399;
}
QPushButton#PrimaryButton:pressed {
    background-color: #059669;
    border-color: #059669;
}
"""


def _avail_screen_rect(dialog: QDialog) -> QRect | None:
    screen = dialog.screen()
    if screen is None:
        screen = QApplication.primaryScreen()
    return screen.availableGeometry() if screen is not None else None


def _scale_dialog_layouts(dialog: QDialog) -> None:
    app = QApplication.instance()
    value = app.property("bpm_ui_scale") if app is not None else 1.0
    scale = float(value) if isinstance(value, (int, float)) else 1.0
    for layout in dialog.findChildren(QLayout):
        margins = layout.contentsMargins()
        layout.setContentsMargins(
            *scale_margins(
                (margins.left(), margins.top(), margins.right(), margins.bottom()),
                scale,
            )
        )
        if layout.spacing() >= 0:
            layout.setSpacing(max(1, round(layout.spacing() * scale)))


def _keep_button_labels_visible(dialog: QDialog) -> None:
    for button in dialog.findChildren(QPushButton):
        button.setSizePolicy(
            QSizePolicy.Policy.Preferred, button.sizePolicy().verticalPolicy()
        )
        button.setMinimumWidth(max(button.minimumWidth(), button.sizeHint().width()))


def _make_divider() -> QFrame:
    line = QFrame()
    line.setObjectName("Divider")
    line.setFrameShape(QFrame.Shape.HLine)
    line.setFrameShadow(QFrame.Shadow.Plain)
    return line


def _make_form_label(text: str) -> QLabel:
    lbl = QLabel(text)
    lbl.setObjectName("FormLabel")
    return lbl


class SettingsDialog(QDialog):
    """Dialog for editing user output/log folders and optional browser executable."""

    def __init__(self, current_settings: dict[str, Any], parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setWindowTitle("Settings")
        self.setStyleSheet(DIALOG_STYLE)
        self.setMinimumWidth(520)

        root = QVBoxLayout(self)
        root.setContentsMargins(24, 22, 24, 20)
        root.setSpacing(16)

        # Header
        header_box = QVBoxLayout()
        header_box.setContentsMargins(0, 0, 0, 0)
        header_box.setSpacing(4)
        title = QLabel("Settings")
        title.setObjectName("DialogTitle")
        subtitle = QLabel("Configure output folders for scanning.")
        subtitle.setObjectName("DialogSubtitle")
        subtitle.setWordWrap(True)
        header_box.addWidget(title)
        header_box.addWidget(subtitle)
        root.addLayout(header_box)

        root.addWidget(_make_divider())

        # Form
        form = QFormLayout()
        form.setContentsMargins(0, 4, 0, 4)
        form.setHorizontalSpacing(16)
        form.setVerticalSpacing(14)
        form.setLabelAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        form.setFieldGrowthPolicy(QFormLayout.FieldGrowthPolicy.ExpandingFieldsGrow)

        # Output folder
        self.output_dir_edit = QLineEdit(
            str(current_settings.get("output_dir", DEFAULT_SETTINGS["output_dir"]))
        )
        self.output_dir_edit.setFont(mono_font(9))
        out_row = QHBoxLayout()
        out_row.setContentsMargins(0, 0, 0, 0)
        out_row.setSpacing(8)
        out_row.addWidget(self.output_dir_edit, 1)
        out_browse = QPushButton("Browse…")
        out_browse.clicked.connect(lambda: self._browse_dir(self.output_dir_edit))
        out_row.addWidget(out_browse)
        form.addRow(_make_form_label("Briefs Output Folder:"), out_row)

        # Log folder
        self.log_dir_edit = QLineEdit(
            str(current_settings.get("log_dir", DEFAULT_SETTINGS["log_dir"]))
        )
        self.log_dir_edit.setFont(mono_font(9))
        log_row = QHBoxLayout()
        log_row.setContentsMargins(0, 0, 0, 0)
        log_row.setSpacing(8)
        log_row.addWidget(self.log_dir_edit, 1)
        log_browse = QPushButton("Browse…")
        log_browse.clicked.connect(lambda: self._browse_dir(self.log_dir_edit))
        log_row.addWidget(log_browse)
        form.addRow(_make_form_label("Logs & State Folder:"), log_row)

        # Browser executable override
        stored_executable = str(
            current_settings.get("browser_executable", DEFAULT_SETTINGS["browser_executable"])
        ).strip()
        self.browser_executable_edit = QLineEdit(stored_executable)
        self.browser_executable_edit.setPlaceholderText(
            "Optional: full path to browser .exe"
        )
        self.browser_executable_edit.setFont(mono_font(9))
        exe_row = QHBoxLayout()
        exe_row.setContentsMargins(0, 0, 0, 0)
        exe_row.setSpacing(8)
        exe_row.addWidget(self.browser_executable_edit, 1)
        exe_browse = QPushButton("Browse…")
        exe_browse.clicked.connect(lambda: self._browse_executable(self.browser_executable_edit))
        exe_row.addWidget(exe_browse)
        form.addRow(_make_form_label("Browser Executable:"), exe_row)

        # Auto-update opt-in
        self.check_updates_checkbox = QCheckBox("Check for updates on launch")
        self.check_updates_checkbox.setFont(mono_font(9))
        self.check_updates_checkbox.setChecked(
            bool(current_settings.get("check_updates_on_launch", DEFAULT_SETTINGS["check_updates_on_launch"]))
        )
        form.addRow("", self.check_updates_checkbox)

        root.addLayout(form)
        root.addStretch(1)
        root.addWidget(_make_divider())

        # Footer buttons
        btn_row = QHBoxLayout()
        btn_row.setContentsMargins(0, 0, 0, 0)
        btn_row.setSpacing(10)
        btn_row.addStretch(1)

        cancel_btn = QPushButton("Cancel")
        cancel_btn.clicked.connect(self.reject)
        btn_row.addWidget(cancel_btn)

        save_btn = QPushButton("Save")
        save_btn.setObjectName("PrimaryButton")
        save_btn.setDefault(True)
        save_btn.clicked.connect(self.accept)
        btn_row.addWidget(save_btn)

        root.addLayout(btn_row)

        _scale_dialog_layouts(self)
        _keep_button_labels_visible(self)

        avail = _avail_screen_rect(self)
        if avail is not None:
            self.resize(
                min(max(self.sizeHint().width(), 540), int(avail.width() * 0.90)),
                min(self.sizeHint().height(), int(avail.height() * 0.90)),
            )

    def _browse_dir(self, target: QLineEdit) -> None:
        chosen = QFileDialog.getExistingDirectory(self, "Select Folder", target.text())
        if chosen:
            target.setText(chosen)

    def _browse_executable(self, target: QLineEdit) -> None:
        chosen, _ = QFileDialog.getOpenFileName(
            self,
            "Select Browser Executable",
            target.text(),
            "Programs (*.exe);;All Files (*)",
        )
        if chosen:
            target.setText(chosen)

    def updated_settings(self, base: dict[str, Any]) -> dict[str, Any]:
        result = dict(base)
        result["output_dir"] = self.output_dir_edit.text().strip()
        result["log_dir"] = self.log_dir_edit.text().strip()
        result["browser_executable"] = self.browser_executable_edit.text().strip()
        result["check_updates_on_launch"] = bool(self.check_updates_checkbox.isChecked())
        return result


class AboutDialog(QDialog):
    """Displays version, config path, settings path, and optional Settings launcher."""

    def __init__(
        self,
        config_path: Path,
        settings_path: Path | None = None,
        on_open_settings: Any = None,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self.setWindowTitle(f"About {APP_TITLE}")
        self.setStyleSheet(DIALOG_STYLE)
        self.setMinimumWidth(460)

        root = QVBoxLayout(self)
        root.setContentsMargins(24, 22, 24, 20)
        root.setSpacing(16)

        # Logo & Header
        logo_box = QHBoxLayout()
        logo_box.setContentsMargins(0, 0, 0, 0)
        logo_box.setSpacing(16)

        logo_lbl = QLabel()
        logo_path = app_root() / "assets" / "app_icon.png"
        if logo_path.exists():
            pix = QPixmap(str(logo_path))
            logo_lbl.setPixmap(
                pix.scaled(
                    64, 64, Qt.AspectRatioMode.KeepAspectRatio, Qt.TransformationMode.SmoothTransformation
                )
            )
        logo_box.addWidget(logo_lbl)

        header_box = QVBoxLayout()
        header_box.setContentsMargins(0, 0, 0, 0)
        header_box.setSpacing(6)
        title = QLabel(f"{APP_TITLE} v{__version__}")
        title.setObjectName("DialogTitle")
        if BUILD_DATE != "dev":
            build_lbl = QLabel(f"Build {BUILD_DATE}")
            build_lbl.setObjectName("SecondaryLabel")
            build_lbl.setWordWrap(True)
            header_box.addWidget(build_lbl)
        desc = QLabel(
            "Collection-only desktop tool for New York Appellate Division, "
            "2nd Department (NYSCEF)."
        )
        desc.setObjectName("DialogSubtitle")
        desc.setWordWrap(True)
        header_box.addWidget(title)
        header_box.addWidget(desc)
        logo_box.addLayout(header_box)
        root.addLayout(logo_box)

        # Paths card
        card = QFrame()
        card.setObjectName("InfoCard")
        card_layout = QVBoxLayout(card)
        card_layout.setContentsMargins(14, 12, 14, 12)
        card_layout.setSpacing(10)

        set_path = settings_path or default_settings_path()
        for label_text, path_value in (
            ("Config path", str(config_path)),
            ("Settings path", str(set_path)),
        ):
            item_box = QVBoxLayout()
            item_box.setContentsMargins(0, 0, 0, 0)
            item_box.setSpacing(2)

            k_lbl = QLabel(label_text)
            k_lbl.setObjectName("FormLabel")
            v_lbl = QLabel(path_value)
            v_lbl.setObjectName("PathLabel")
            v_lbl.setFont(mono_font(9))
            v_lbl.setWordWrap(True)
            v_lbl.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)

            item_box.addWidget(k_lbl)
            item_box.addWidget(v_lbl)
            card_layout.addLayout(item_box)

        root.addWidget(card)
        root.addStretch(1)
        root.addWidget(_make_divider())

        # Footer buttons
        btn_row = QHBoxLayout()
        btn_row.setContentsMargins(0, 0, 0, 0)
        btn_row.setSpacing(10)

        if on_open_settings is not None:
            settings_btn = QPushButton("Settings…")
            settings_btn.clicked.connect(lambda: (self.accept(), on_open_settings()))
            btn_row.addWidget(settings_btn)

        btn_row.addStretch(1)

        close_btn = QPushButton("Close")
        close_btn.setObjectName("PrimaryButton")
        close_btn.setDefault(True)
        close_btn.clicked.connect(self.accept)
        btn_row.addWidget(close_btn)

        root.addLayout(btn_row)

        _scale_dialog_layouts(self)
        _keep_button_labels_visible(self)

        avail = _avail_screen_rect(self)
        if avail is not None:
            self.resize(
                min(max(self.sizeHint().width(), 480), int(avail.width() * 0.90)),
                min(self.sizeHint().height(), int(avail.height() * 0.90)),
            )