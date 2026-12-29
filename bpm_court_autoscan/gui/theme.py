"""Dark slate & emerald theme palette (matched to Ohio panel), fonts, status colors, and QSS stylesheet for BPM Court AutoScan."""

from __future__ import annotations

from PySide6.QtGui import QColor, QFont, QPalette
from PySide6.QtWidgets import QApplication

from bpm_court_autoscan.gui.responsive import scale_pt, scale_px

# Matched directly to _OH2ND_STYLE (Tailwind slate + emerald)
BG_WINDOW = "#0b1220"
BG_PANEL = "#0f172a"
BG_HEADER = "#172033"
BG_INPUT = "#111827"
BG_SECONDARY_BTN = "#1e293b"
BORDER_COLOR = "#1e293b"
BORDER_SUBTLE = "#334155"

TEXT_PRIMARY = "#f1f5f9"
TEXT_SECONDARY = "#e2e8f0"
TEXT_MUTED = "#94a3b8"
TEXT_DISABLED = "#64748b"
BG_DISABLED = "#131c2e"

ACCENT_GREEN = "#10b981"
ACCENT_GREEN_HOVER = "#34d399"
ACCENT_GREEN_TEXT = "#052e16"
ROW_SELECTED = "rgba(16, 185, 129, 0.20)"

STEP_PILL_BG = "rgba(16, 185, 129, 0.12)"
STEP_PILL_BORDER = "rgba(16, 185, 129, 0.35)"
STEP_PILL_TEXT = "#34d399"

HINT_BANNER_BG = "#0b1220"
HINT_BANNER_BORDER = "#1e293b"
HINT_BANNER_TEXT = "#cbd5e1"

DANGER_RED = "#fca5a5"
DANGER_RED_HOVER = "#fecaca"
CLEAR_PILL_BG = "rgba(239, 68, 68, 0.16)"
CLEAR_PILL_BORDER = "rgba(239, 68, 68, 0.55)"

CONNECT_RED = "#ef4444"

BG_CARD_INFO = "#0b1220"
DANGER_CARD_BG = "#1f1216"
DANGER_CARD_BORDER = "rgba(239, 68, 68, 0.45)"

TAG_MOTION_LIST_BG = "rgba(16, 185, 129, 0.12)"
TAG_MOTION_LIST_FG = "#34d399"
TAG_DECISION_BG = "#1e293b"
TAG_DECISION_FG = "#6ee7b7"

STATUS_COLORS: dict[str, str] = {
    "HIT": "#10b981",
    "NO_BRIEF": "#e0a030",
    "NOT_FOUND": "#94a3b8",
    "ERROR": "#ef4444",
    "DOWNLOADED": "#10b981",
    "COLLISION": "#ec7b2e",
    "REJECTED": "#94a3b8",
}

MONO_FONT_FAMILIES = ["Consolas", "Courier New", "monospace"]


def mono_font(point_size: int = 9, scale: float = 1.0) -> QFont:
    """Return a monospace QFont preferring Consolas, falling back to Courier New."""
    app = QApplication.instance()
    if scale == 1.0 and app is not None:
        app_scale = app.property("bpm_ui_scale")
        if isinstance(app_scale, (int, float)):
            scale = float(app_scale)
    font = QFont("Consolas", max(6, round(point_size * scale)))
    font.setStyleHint(QFont.StyleHint.Monospace)
    return font


def status_color(status: str) -> str:
    """Return the hex color string for a scan or download status."""
    return STATUS_COLORS.get((status or "").strip().upper(), TEXT_PRIMARY)


def build_stylesheet(scale: float = 1.0) -> str:
    """Build the dark slate & emerald QSS stylesheet matching the Ohio panel.

    All px and pt values are authored against the 1440x900 reference window
    and multiplied by ``scale``. The scale compresses small-screen chrome and
    is capped at the reference size on larger displays.
    """

    def px(v: int) -> str:
        return f"{scale_px(v, scale)}px"

    def pt(v: float) -> str:
        return f"{scale_pt(v, scale)}pt"

    return f"""
    QMainWindow, QDialog, QWidget {{
        background-color: {BG_WINDOW};
        color: {TEXT_SECONDARY};
        font-family: "Segoe UI", "Inter", Arial, sans-serif;
        font-size: {pt(9.5)};
    }}
    QFrame#PanelFrame, QGroupBox {{
        background-color: {BG_PANEL};
        border: 1px solid {BORDER_COLOR};
        border-radius: {px(10)};
    }}
    QFrame#HeaderBar, QFrame#CourtBar, QFrame#DetailStrip, QFrame#LogCard {{
        background-color: {BG_PANEL};
        border: 1px solid {BORDER_COLOR};
        border-radius: {px(8)};
    }}
    QFrame#LogCard {{
        background-color: {BG_WINDOW};
    }}
    QFrame#SummaryStrip {{
        background-color: {BG_HEADER};
        border: 1px solid {BORDER_COLOR};
        border-radius: {px(6)};
    }}
    QFrame#HintBanner {{
        background-color: {HINT_BANNER_BG};
        border: 1px solid {HINT_BANNER_BORDER};
        border-left: 3px solid {ACCENT_GREEN};
        border-radius: {px(6)};
    }}
    QFrame#UpdateBanner {{
        background-color: #0b241d;
        border: 1px solid {ACCENT_GREEN};
        border-radius: {px(8)};
    }}
    QFrame#UpdateBannerBadge {{
        background-color: {ACCENT_GREEN};
        border-radius: {px(10)};
        color: {ACCENT_GREEN_TEXT};
        font-size: {pt(8)};
        font-weight: 700;
        padding: {px(2)} {px(8)};
        min-height: {px(14)};
        max-height: {px(14)};
    }}
    QLabel#UpdateBannerTitle {{
        font-weight: 700;
        color: {TEXT_PRIMARY};
    }}
    QLabel#UpdateBannerDetail {{
        color: {TEXT_SECONDARY};
    }}
    QLabel#UpdateBannerMuted {{
        color: {TEXT_MUTED};
    }}
    QPushButton#UpdateBannerDismiss {{
        background-color: transparent;
        color: {TEXT_MUTED};
        border: none;
        border-radius: {px(6)};
        padding: {px(3)} {px(8)};
        font-weight: 600;
    }}
    QPushButton#UpdateBannerDismiss:hover {{
        background-color: #1e293b;
        color: {TEXT_PRIMARY};
    }}
    QLabel {{
        background-color: transparent;
        color: {TEXT_SECONDARY};
    }}
    QLabel#SecondaryLabel {{
        color: #cbd5e1;
    }}
    QLabel#MutedLabel {{
        color: {TEXT_MUTED};
    }}
    QLabel#TitleLabel {{
        font-size: {pt(13)};
        font-weight: 700;
        color: {TEXT_PRIMARY};
    }}
    QLabel#VersionLabel {{
        font-size: {pt(8.5)};
        color: {TEXT_MUTED};
    }}
    QLabel#StatusLabel {{
        color: {ACCENT_GREEN};
        font-weight: 600;
    }}
    QLabel#AppBadge {{
        background-color: {STEP_PILL_BG};
        border: 1px solid {STEP_PILL_BORDER};
        border-radius: {px(8)};
        color: {ACCENT_GREEN};
        font-size: {pt(12)};
        font-weight: 700;
    }}
    QLabel#StepGuidePill {{
        background-color: {STEP_PILL_BG};
        border: 1px solid {STEP_PILL_BORDER};
        border-radius: {px(6)};
        color: {STEP_PILL_TEXT};
        font-size: {pt(8.5)};
        font-weight: 600;
        padding: {px(5)} {px(10)};
    }}
    QLabel#PillCounter {{
        background-color: {STEP_PILL_BG};
        border: 1px solid {STEP_PILL_BORDER};
        border-radius: {px(8)};
        color: {STEP_PILL_TEXT};
        font-size: {pt(8)};
        font-weight: 700;
        padding: {px(1)} {px(6)};
    }}
    QLabel#NeutralPillCounter {{
        background-color: {BG_SECONDARY_BTN};
        border: 1px solid {BORDER_SUBTLE};
        border-radius: {px(8)};
        color: {TEXT_MUTED};
        font-size: {pt(8)};
        font-weight: 700;
        padding: {px(1)} {px(6)};
    }}
    QLabel#InfoBanner {{
        color: {HINT_BANNER_TEXT};
        font-size: {pt(8.5)};
    }}
    QTabWidget::pane {{
        border: none;
        background-color: {BG_WINDOW};
    }}
    QTabBar::tab {{
        background-color: {BG_PANEL};
        color: {TEXT_MUTED};
        border: 1px solid {BORDER_COLOR};
        padding: {px(5)} {px(10)};
        margin-right: {px(6)};
        border-radius: {px(6)};
        font-weight: 600;
    }}
    QTabBar::tab:selected {{
        background-color: {STEP_PILL_BG};
        color: {STEP_PILL_TEXT};
        border: 1px solid {ACCENT_GREEN};
    }}
    QTabBar::tab:hover:!selected {{
        color: {TEXT_PRIMARY};
        background-color: #273549;
        border-color: #475569;
    }}
    QPushButton {{
        background-color: {BG_SECONDARY_BTN};
        color: {TEXT_SECONDARY};
        border: 1px solid {BORDER_SUBTLE};
        border-radius: {px(6)};
        padding: {px(6)} {px(12)};
        font-weight: 600;
    }}
    QPushButton[compactToolbar="true"] {{
        padding: {px(5)} {px(6)};
    }}
    QPushButton:hover {{
        background-color: #273549;
        color: {TEXT_PRIMARY};
        border-color: #475569;
    }}
    QPushButton:pressed {{
        background-color: #162032;
    }}
    QPushButton:disabled {{
        background-color: {BG_DISABLED};
        color: {TEXT_DISABLED};
        border-color: {BORDER_COLOR};
    }}
    QPushButton#PrimaryButton {{
        background-color: {ACCENT_GREEN};
        color: {ACCENT_GREEN_TEXT};
        border: 1px solid {ACCENT_GREEN_HOVER};
        border-radius: {px(6)};
        font-weight: 700;
    }}
    QPushButton#PrimaryButton:hover {{
        background-color: {ACCENT_GREEN_HOVER};
        border-color: {ACCENT_GREEN_HOVER};
    }}
    QPushButton#PrimaryButton:pressed {{
        background-color: #059669;
        color: #ecfdf5;
    }}
    QPushButton#PrimaryButton:disabled {{
        background-color: #164e3d;
        color: #6ee7b7;
        border-color: #1f6b53;
    }}
    QPushButton#OutlineGreenButton {{
        background-color: {STEP_PILL_BG};
        color: {STEP_PILL_TEXT};
        border: 1px solid {STEP_PILL_BORDER};
        border-radius: {px(6)};
        font-weight: 700;
    }}
    QPushButton#OutlineGreenButton:hover {{
        background-color: {ROW_SELECTED};
        border-color: {ACCENT_GREEN};
    }}
    QPushButton#OutlineGreenButton:disabled {{
        background-color: {BG_DISABLED};
        color: {TEXT_DISABLED};
        border-color: {BORDER_COLOR};
    }}
    QPushButton#DangerButton {{
        background-color: {BG_SECONDARY_BTN};
        color: {TEXT_SECONDARY};
        border: 1px solid {BORDER_SUBTLE};
        border-radius: {px(6)};
        font-weight: 600;
        padding: {px(6)} {px(12)};
    }}
    QPushButton#DangerButton:hover {{
        background-color: {CLEAR_PILL_BG};
        color: {DANGER_RED};
        border-color: {CLEAR_PILL_BORDER};
    }}
    QLabel#DialogTitle {{
        font-size: {pt(15)};
        font-weight: 700;
        color: {TEXT_PRIMARY};
        background-color: transparent;
    }}
    QLabel#DialogSubtitle {{
        font-size: {pt(11)};
        color: {TEXT_MUTED};
        background-color: transparent;
    }}
    QLabel#DialogSubLabel {{
        font-size: {pt(10)};
        color: #cbd5e1;
        background-color: transparent;
    }}
    QLabel#PathLabel {{
        font-family: "Consolas", "Courier New", monospace;
        font-size: {pt(10)};
        color: {TEXT_MUTED};
    }}
    QFrame#InfoCard {{
        background-color: {BG_CARD_INFO};
        border: 1px solid {BORDER_COLOR};
        border-radius: {px(8)};
    }}
    QFrame#DangerCard {{
        background-color: {DANGER_CARD_BG};
        border: 1px solid {DANGER_CARD_BORDER};
        border-radius: {px(8)};
    }}
    QFrame#Divider {{
        background-color: {BORDER_COLOR};
        border: none;
        max-height: {px(1)};
        min-height: {px(1)};
    }}
    QPushButton#ConnectButton {{
        background-color: {BG_SECONDARY_BTN};
        color: {TEXT_SECONDARY};
        border: 1px solid {BORDER_SUBTLE};
        font-weight: 600;
        border-radius: {px(6)};
        padding: {px(5)} {px(10)};
    }}
    QPushButton#ConnectButton:hover {{
        background-color: #273549;
        border-color: #475569;
    }}
    QPushButton#ConnectButton:disabled {{
        background-color: {BG_DISABLED};
        color: {TEXT_DISABLED};
        border-color: {BORDER_COLOR};
    }}
    QPushButton#ConnectButton[state="connected"] {{
        background-color: {STEP_PILL_BG};
        color: {STEP_PILL_TEXT};
        border: 1px solid {STEP_PILL_BORDER};
    }}
    QPushButton#ConnectButton[state="failed"] {{
        background-color: {CLEAR_PILL_BG};
        color: {DANGER_RED};
        border: 1px solid {CLEAR_PILL_BORDER};
    }}
    QPushButton#MenuButton {{
        background-color: {BG_SECONDARY_BTN};
        color: #cbd5e1;
        border: 1px solid {BORDER_SUBTLE};
        border-radius: {px(6)};
    }}
    QPushButton#MenuButton:hover {{
        background-color: #273549;
        border-color: #475569;
        color: {TEXT_PRIMARY};
    }}
    QMenu#HeaderMenu {{
        background-color: {BG_PANEL};
        border: 1px solid {BORDER_COLOR};
        border-radius: {px(6)};
        padding: {px(4)} 0;
    }}
    QMenu#HeaderMenu::item {{
        color: #cbd5e1;
        padding: {px(6)} {px(12)};
    }}
    QMenu#HeaderMenu::item:selected {{
        background-color: #065f46;
        color: #ecfdf5;
    }}
    QMenu#HeaderMenu::item.danger {{
        color: {DANGER_RED};
    }}
    QMenu#HeaderMenu::item.danger:selected {{
        background-color: {CLEAR_PILL_BG};
        color: {DANGER_RED_HOVER};
    }}

    QComboBox, QLineEdit {{
        background-color: {BG_INPUT};
        color: {TEXT_PRIMARY};
        border: 1px solid {BORDER_SUBTLE};
        border-radius: {px(6)};
        padding: {px(4)} {px(10)};
        selection-background-color: #059669;
    }}
    QComboBox {{
        combobox-popup: 0;
    }}
    QComboBox:hover, QLineEdit:hover {{
        border-color: #475569;
    }}
    QComboBox:focus, QLineEdit:focus {{
        border-color: {ACCENT_GREEN};
        background-color: {BG_WINDOW};
    }}
    QComboBox::drop-down {{
        border: none;
        width: {px(24)};
    }}
    QComboBox QAbstractItemView {{
        background-color: {BG_PANEL};
        color: {TEXT_PRIMARY};
        border: 1px solid {BORDER_SUBTLE};
        border-radius: {px(6)};
        padding: {px(4)};
        outline: 0;
        selection-background-color: #065f46;
        selection-color: #ecfdf5;
    }}
    QComboBox QAbstractItemView::item {{
        min-height: {px(24)};
        padding: {px(2)} {px(8)};
        border-radius: {px(4)};
    }}
    QComboBox QAbstractItemView::item:hover {{
        background-color: {BG_SECONDARY_BTN};
    }}
    QCheckBox {{
        color: {TEXT_SECONDARY};
        spacing: {px(6)};
        background-color: transparent;
    }}
    QTableWidget {{
        background-color: {BG_WINDOW};
        alternate-background-color: {BG_PANEL};
        color: {TEXT_SECONDARY};
        gridline-color: {BORDER_COLOR};
        border: 1px solid {BORDER_COLOR};
        border-radius: {px(8)};
        selection-background-color: rgba(16, 185, 129, 0.18);
        selection-color: #f8fafc;
        outline: 0;
    }}
    QTableWidget::item {{
        padding: {px(4)} {px(8)};
        border: none;
    }}
    QTableWidget::item:selected {{
        background-color: {ROW_SELECTED};
        color: #ecfdf5;
    }}
    QHeaderView::section {{
        background-color: {BG_HEADER};
        color: #cbd5e1;
        border: none;
        border-right: 1px solid {BORDER_COLOR};
        border-bottom: 1px solid {BORDER_SUBTLE};
        padding: {px(7)} {px(8)};
        font-weight: 600;
    }}
    QProgressBar {{
        background-color: {BG_SECONDARY_BTN};
        border: none;
        border-radius: {px(6)};
        text-align: center;
        color: #f8fafc;
        font-weight: 600;
    }}
    QProgressBar::chunk {{
        background-color: {ACCENT_GREEN};
        border-radius: {px(6)};
    }}
    QPlainTextEdit#ScanLog {{
        background-color: {BG_WINDOW};
        color: {ACCENT_GREEN};
        border: 1px solid {BORDER_COLOR};
        border-radius: {px(6)};
        font-family: Consolas, "Courier New", monospace;
        font-size: {pt(9)};
    }}
    QPlainTextEdit, QTextEdit {{
        background-color: {BG_WINDOW};
        color: {TEXT_SECONDARY};
        border: 1px solid {BORDER_COLOR};
        border-radius: {px(6)};
    }}
    QScrollBar:vertical, QScrollBar:horizontal {{
        background: {BG_WINDOW};
        width: {px(10)};
        height: {px(10)};
        margin: 0px;
    }}
    QScrollBar::handle:vertical, QScrollBar::handle:horizontal {{
        background: {BORDER_SUBTLE};
        border-radius: {px(5)};
        min-height: {px(24)};
        min-width: {px(24)};
    }}
    QScrollBar::handle:vertical:hover, QScrollBar::handle:horizontal:hover {{
        background: #475569;
    }}
    QScrollBar::add-line, QScrollBar::sub-line {{
        width: 0;
        height: 0;
    }}
    """


def apply_dark_theme(app: QApplication, scale: float = 1.0) -> None:
    """Apply the Fusion dark palette and BPM Court AutoScan QSS stylesheet."""
    app.setStyle("Fusion")
    palette = QPalette()
    palette.setColor(QPalette.ColorRole.Window, QColor(BG_WINDOW))
    palette.setColor(QPalette.ColorRole.WindowText, QColor(TEXT_PRIMARY))
    palette.setColor(QPalette.ColorRole.Base, QColor(BG_INPUT))
    palette.setColor(QPalette.ColorRole.AlternateBase, QColor(BG_PANEL))
    palette.setColor(QPalette.ColorRole.Text, QColor(TEXT_SECONDARY))
    palette.setColor(QPalette.ColorRole.Button, QColor(BG_SECONDARY_BTN))
    palette.setColor(QPalette.ColorRole.ButtonText, QColor(TEXT_SECONDARY))
    palette.setColor(QPalette.ColorRole.Highlight, QColor("#065f46"))
    palette.setColor(QPalette.ColorRole.HighlightedText, QColor("#ecfdf5"))
    app.setPalette(palette)
    app.setStyleSheet(build_stylesheet(scale))