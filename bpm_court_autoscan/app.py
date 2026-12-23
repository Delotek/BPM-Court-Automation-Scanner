"""GUI entry point for BPM Court Scanner."""

from __future__ import annotations

import ctypes
import sys
from pathlib import Path
import signal
signal.signal(signal.SIGINT, signal.SIG_DFL)

from PySide6.QtCore import Qt
from PySide6.QtGui import QIcon
from PySide6.QtWidgets import QApplication

# Must be set before creating QApplication.
QApplication.setAttribute(Qt.ApplicationAttribute.AA_ShareOpenGLContexts, True)

from bpm_court_autoscan import APP_TITLE, app_root, ensure_data_root  # noqa: E402
from bpm_court_autoscan.gui.main_window import MainWindow  # noqa: E402
from bpm_court_autoscan.gui.theme import apply_dark_theme  # noqa: E402


def main(argv: list[str] | None = None) -> int:
    """Launch the PySide6 BPM Court Scanner desktop application."""
    if sys.platform == "win32":
        # Ensure taskbar shows the correct app icon on Windows
        try:
            ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID("BPM.CourtAutoScan.App")
        except AttributeError:
            pass

    app = QApplication(argv if argv is not None else sys.argv)
    app.setApplicationName(APP_TITLE)
    apply_dark_theme(app)

    # Create the exe-relative user-data folder (BPMCourtAutoScan_Data) on startup
    try:
        ensure_data_root()
    except OSError:
        pass

    # Global window icon (sys._MEIPASS safe via app_root helper)
    icon_path = app_root() / "assets" / "app_icon.ico"
    if not icon_path.exists():
        icon_path = app_root() / "assets" / "app_icon.png"
    if not icon_path.exists():
        icon_path = app_root() / "assets" / "app.ico"

    if icon_path.exists():
        app.setWindowIcon(QIcon(str(icon_path)))

    window = MainWindow()
    window.show()
    return app.exec()


if __name__ == "__main__":
    raise SystemExit(main())