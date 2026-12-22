"""Dark navy-slate theme palette, fonts, status colors, and QSS stylesheet for BPM Court AutoScan."""

from __future__ import annotations

from PySide6.QtGui import QColor, QFont, QPalette
from PySide6.QtWidgets import QApplication

from bpm_court_autoscan.gui.responsive import scale_pt, scale_px

BG_WINDOW = "#111622"
BG_PANEL = "#1a212e"
BG_HEADER = "#222b3a"
BG_INPUT = "#131823"
BG_SECONDARY_BTN = "#202837"
BORDER_COLOR = "#2a3444"
BORDER_SUBTLE = "#283242"

TEXT_PRIMARY = "#f1f5f9"
TEXT_SECONDARY = "#cbd5e1"
TEXT_MUTED = "#64748b"
TEXT_DISABLED = "#475569"
BG_DISABLED = "#171d28"

ACCENT_GREEN = "#10b981"
ACCENT_GREEN_HOVER = "#34d399"
ACCENT_GREEN_TEXT = "#06281e"
ROW_SELECTED = "#16382c"

STEP_PILL_BG = "#112d2a"
STEP_PILL_BORDER = "#1d5e4c"
STEP_PILL_TEXT = "#34d399"

HINT_BANNER_BG = "#192334"
HINT_BANNER_BORDER = "#263854"
HINT_BANNER_TEXT = "#93c5fd"

DANGER_RED = "#f87171"
DANGER_RED_HOVER = "#fca5a5"
CLEAR_PILL_BG = "#351822"
CLEAR_PILL_BORDER = "#991b1b"

CONNECT_RED = "#ef4444"

BG_CARD_INFO = "#161D27"
DANGER_CARD_BG = "#23171b"
DANGER_CARD_BORDER = "#7f1d1d"

TAG_MOTION_LIST_BG = "#1f3548"
TAG_MOTION_LIST_FG = "#68b5e8"
TAG_DECISION_BG = "#342648"
TAG_DECISION_FG = "#c299e8"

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
    """Build the dark navy-slate QSS stylesheet matching the BPM Court AutoScan theme.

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
        color: {TEXT_PRIMARY};
        font-family: "Segoe UI", "Inter", Arial, sans-serif;
        font-size: {pt(9.5)};
    }}
    QFrame#PanelFrame, QGroupBox {{
        background-color: {BG_PANEL};
        border: 1px solid {BORDER_COLOR};
        border-radius: {px(8)};
    }}
    QFrame#HeaderBar, QFrame#CourtBar, QFrame#DetailStrip, QFrame#LogCard {{
        background-color: {BG_PANEL};
        border: 1px solid {BORDER_COLOR};
        border-radius: {px(8)};
    }}
    QFrame#SummaryStrip {{
        background-color: {BG_HEADER};
        border: 1px solid {BORDER_SUBTLE};
        border-radius: {px(6)};
    }}
    QFrame#HintBanner {{
        background-color: {HINT_BANNER_BG};
        border: 1px solid {HINT_BANNER_BORDER};
        border-radius: {px(6)};
    }}
    QFrame#UpdateBanner {{
        background-color: #13231f;
        border: 1px solid {ACCENT_GREEN};
        border-radius: {px(8)};
    }}
    QFrame#UpdateBannerBadge {{
        background-color: {ACCENT_GREEN};
        border-radius: {px(10)};
        color: #06281e;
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
        background-color: #1f2a3a;
        color: {TEXT_PRIMARY};
    }}
    QLabel {{
        background-color: transparent;
        color: {TEXT_PRIMARY};
    }}
    QLabel#SecondaryLabel {{
        color: {TEXT_SECONDARY};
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
        background-color: #132a28;
        border: 1px solid #1f5c52;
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
        padding: {px(3)} {px(10)};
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
        background-color: #242e3f;
        border: 1px solid {BORDER_COLOR};
        border-radius: {px(8)};
        color: #94a3b8;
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
        color: #94a3b8;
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
        background-color: {BG_SECONDARY_BTN};
        border-color: #3b4a61;
    }}
    QPushButton {{
        background-color: {BG_SECONDARY_BTN};
        color: {TEXT_SECONDARY};
        border: 1px solid #303b4e;
        border-radius: {px(6)};
        padding: {px(5)} {px(10)};
        font-weight: 600;
    }}
    QPushButton[compactToolbar="true"] {{
        padding: {px(5)} {px(6)};
    }}
    QPushButton:hover {{
        background-color: #2a3447;
        color: {TEXT_PRIMARY};
        border-color: #3f4e68;
    }}
    QPushButton:pressed {{
        background-color: #19202d;
    }}
    QPushButton:disabled {{
        background-color: {BG_DISABLED};
        color: {TEXT_DISABLED};
        border-color: #242d3d;
    }}
    QPushButton#PrimaryButton {{
        background-color: {ACCENT_GREEN};
        color: {ACCENT_GREEN_TEXT};
        border: 1px solid {ACCENT_GREEN};
        border-radius: {px(6)};
        font-weight: 700;
    }}
    QPushButton#PrimaryButton:hover {{
        background-color: {ACCENT_GREEN_HOVER};
        border-color: {ACCENT_GREEN_HOVER};
    }}
    QPushButton#PrimaryButton:disabled {{
        background-color: {BG_DISABLED};
        color: {TEXT_DISABLED};
        border-color: #242d3d;
    }}
    QPushButton#OutlineGreenButton {{
        background-color: {STEP_PILL_BG};
        color: {STEP_PILL_TEXT};
        border: 1px solid #1f6f58;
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
        border-color: #242d3d;
    }}
    QPushButton#DangerButton {{
        background-color: {CLEAR_PILL_BG};
        color: {DANGER_RED};
        border: 1px solid {CLEAR_PILL_BORDER};
        border-radius: {px(6)};
        font-weight: 700;
        padding: {px(5)} {px(10)};
    }}
    QPushButton#DangerButton:hover {{
        background-color: #4a1e2b;
        color: {DANGER_RED_HOVER};
        border-color: #dc2626;
    }}
    QLabel#DialogTitle {{
        font-size: {pt(15)};
        font-weight: 700;
        color: {TEXT_PRIMARY};
        background-color: transparent;
    }}
    QLabel#DialogSubtitle {{
        font-size: {pt(11)};
        color: #94a3b8;
        background-color: transparent;
    }}
    QLabel#DialogSubLabel {{
        font-size: {pt(10)};
        color: {TEXT_SECONDARY};
        background-color: transparent;
    }}
    QLabel#PathLabel {{
        font-family: "Consolas", "Courier New", monospace;
        font-size: {pt(10)};
        color: #94a3b8;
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
        border: 1px solid #303b4e;
        font-weight: 600;
        border-radius: {px(6)};
        padding: {px(5)} {px(10)};
    }}
    QPushButton#ConnectButton:hover {{
        background-color: #2a3447;
        border-color: #3f4e68;
    }}
    QPushButton#ConnectButton:disabled {{
        background-color: {BG_DISABLED};
        color: {TEXT_DISABLED};
        border-color: #242d3d;
    }}
    QPushButton#ConnectButton[state="connected"] {{
        background-color: {STEP_PILL_BG};
        color: {STEP_PILL_TEXT};
        border: 1px solid #1f6f58;
    }}
    QPushButton#ConnectButton[state="failed"] {{
        background-color: {CLEAR_PILL_BG};
        color: {DANGER_RED};
        border: 1px solid {CLEAR_PILL_BORDER};
    }}
    QPushButton#MenuButton {{
        background-color: #212936;
        color: #cbd5e1;
        border: 1px solid #2e3848;
        border-radius: {px(6)};
    }}
    QPushButton#MenuButton:hover {{
        background-color: #2a3447;
        border-color: #3f4e68;
        color: {TEXT_PRIMARY};
    }}
    QMenu#HeaderMenu {{
        background-color: {BG_PANEL};
        border: 1px solid {BORDER_COLOR};
        border-radius: {px(6)};
        padding: {px(4)} 0;
    }}
    QMenu#HeaderMenu::item {{
        color: {TEXT_SECONDARY};
        padding: {px(6)} {px(12)};
    }}
    QMenu#HeaderMenu::item:selected {{
        background-color: {BORDER_SUBTLE};
        color: {TEXT_PRIMARY};
    }}
    QMenu#HeaderMenu::item.danger {{
        color: {DANGER_RED};
    }}
    QMenu#HeaderMenu::item.danger:selected {{
        background-color: #351c24;
        color: #f87171;
    }}

    QComboBox {{
        background-color: {BG_INPUT};
        color: {TEXT_PRIMARY};
        border: 1px solid {BORDER_SUBTLE};
        border-radius: {px(6)};
        padding: {px(5)} {px(10)};
        combobox-popup: 0;
    }}
    QComboBox:hover, QLineEdit:hover {{
        border-color: #3b4a61;
    }}
    QComboBox:focus, QLineEdit:focus {{
        border-color: {ACCENT_GREEN};
    }}
    QLineEdit {{
        background-color: {BG_INPUT};
        color: {TEXT_PRIMARY};
        border: 1px solid {BORDER_SUBTLE};
        border-radius: {px(6)};
        padding: {px(5)} {px(10)};
    }}
    QComboBox::drop-down {{
        border: none;
        width: {px(24)};
    }}
    QComboBox QAbstractItemView {{
        background-color: {BG_PANEL};
        color: {TEXT_PRIMARY};
        border: 1px solid {BORDER_COLOR};
        border-radius: {px(6)};
        padding: {px(4)};
        outline: 0;
        selection-background-color: {ROW_SELECTED};
        selection-color: {STEP_PILL_TEXT};
    }}
    QComboBox QAbstractItemView::item {{
        min-height: {px(26)};
        padding: {px(4)} {px(10)};
        border-radius: {px(4)};
    }}
    QComboBox QAbstractItemView::item:hover {{
        background-color: {BG_SECONDARY_BTN};
    }}
    QCheckBox {{
        color: {TEXT_PRIMARY};
        spacing: {px(6)};
        background-color: transparent;
    }}
    QTableWidget {{
        background-color: {BG_INPUT};
        alternate-background-color: #161c28;
        color: {TEXT_PRIMARY};
        gridline-color: #222b3a;
        border: 1px solid {BORDER_SUBTLE};
        border-radius: {px(6)};
        selection-background-color: {ROW_SELECTED};
        selection-color: {TEXT_PRIMARY};
    }}
    QHeaderView::section {{
        background-color: {BG_HEADER};
        color: {TEXT_SECONDARY};
        border: none;
        border-right: 1px solid {BORDER_SUBTLE};
        border-bottom: 1px solid {BORDER_SUBTLE};
        padding: {px(6)} {px(8)};
        font-weight: 600;
    }}
    QProgressBar {{
        background-color: #242e3f;
        border: none;
        border-radius: {px(2)};
        text-align: center;
        color: transparent;
        min-height: {px(4)};
        max-height: {px(4)};
    }}
    QProgressBar::chunk {{
        background-color: {ACCENT_GREEN};
        border-radius: {px(2)};
    }}
    QPlainTextEdit#ScanLog {{
        background-color: {BG_INPUT};
        color: {ACCENT_GREEN};
        border: 1px solid {BORDER_SUBTLE};
        border-radius: {px(6)};
        font-family: Consolas, "Courier New", monospace;
        font-size: {pt(9)};
    }}
    QPlainTextEdit, QTextEdit {{
        background-color: {BG_INPUT};
        color: {TEXT_PRIMARY};
        border: 1px solid {BORDER_SUBTLE};
        border-radius: {px(6)};
    }}
    QScrollBar:vertical {{
        background: {BG_INPUT};
        width: {px(10)};
        margin: 0px;
    }}
    QScrollBar::handle:vertical {{
        background: #33405a;
        border-radius: {px(4)};
        min-height: {px(20)};
    }}
    QScrollBar:horizontal {{
        background: {BG_INPUT};
        height: {px(10)};
        margin: 0px;
    }}
    QScrollBar::handle:horizontal {{
        background: #33405a;
        border-radius: {px(4)};
        min-width: {px(20)};
    }}
    """


def apply_dark_theme(app: QApplication, scale: float = 1.0) -> None:
    """Apply the Fusion dark palette and BPM Court AutoScan QSS stylesheet."""
    app.setStyle("Fusion")
    palette = QPalette()
    palette.setColor(QPalette.ColorRole.Window, QColor(BG_WINDOW))
    palette.setColor(QPalette.ColorRole.WindowText, QColor(TEXT_PRIMARY))
    palette.setColor(QPalette.ColorRole.Base, QColor(BG_INPUT))
    palette.setColor(QPalette.ColorRole.AlternateBase, QColor("#161c28"))
    palette.setColor(QPalette.ColorRole.Text, QColor(TEXT_PRIMARY))
    palette.setColor(QPalette.ColorRole.Button, QColor(BG_SECONDARY_BTN))
    palette.setColor(QPalette.ColorRole.ButtonText, QColor(TEXT_PRIMARY))
    palette.setColor(QPalette.ColorRole.Highlight, QColor(ROW_SELECTED))
    palette.setColor(QPalette.ColorRole.HighlightedText, QColor(TEXT_PRIMARY))
    app.setPalette(palette)
    app.setStyleSheet(build_stylesheet(scale))
