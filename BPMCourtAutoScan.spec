# -*- mode: python ; coding: utf-8 -*-
import certifi

# Single-file build: dist/BPMCourtAutoScan.exe (no sibling files required).
# Read-only resources (config, icon) are bundled inside the exe and extracted
# to sys._MEIPASS at runtime; user data lives next to the exe under
# BPMCourtAutoScan_Data\: downloaded PDFs in "Manual Collect Download\"
# (New York / Ohio/<County> <Year>), all Chrome profiles in "chrome_profile\",
# state/logs in "logs\".
#
a = Analysis(
    ['bpm_court_autoscan/app.py'],
    pathex=[],
    binaries=[],
    datas=[
        ('config/ny_ad2.yaml', 'config'),
        ('assets/app_icon.ico', 'assets'),
        ('assets/app_icon.png', 'assets'),
        # CA bundle for the updater's HTTPS check to api.github.com inside
        # the frozen exe (updater.py uses it via ssl.create_default_context).
        (certifi.where(), 'certifi'),
    ],
    hiddenimports=['certifi'],
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=[
        # Qt/PySide6 modules the app never imports (app uses QtWidgets/QtGui/
        # QtCore/QtSvg only; collection runs CDP against the user's own Edge).
        # Workflow guide uses QTextBrowser, not QtWebEngine.
        'PySide6.QtWebEngineCore',
        'PySide6.QtWebEngineWidgets',
        'PySide6.QtWebEngineQuick',
        'PySide6.QtWebChannel',
        'PySide6.QtWebSockets',
        'PySide6.QtQuick',
        'PySide6.QtQuickWidgets',
        'PySide6.QtQml',
        'PySide6.Qt3DCore',
        'PySide6.Qt3DRender',
        'PySide6.Qt3DInput',
        'PySide6.Qt3DLogic',
        'PySide6.Qt3DAnimation',
        'PySide6.Qt3DExtras',
        'PySide6.QtMultimedia',
        'PySide6.QtMultimediaWidgets',
        'PySide6.QtSql',
        'PySide6.QtTest',
        'PySide6.QtDesigner',
        'PySide6.QtCharts',
        'PySide6.QtDataVisualization',
        'PySide6.QtPdf',
        'PySide6.QtPdfWidgets',
        'PySide6.QtVirtualKeyboard',
        'PySide6.QtBluetooth',
        'PySide6.QtNfc',
        'PySide6.QtPositioning',
        'PySide6.QtLocation',
        'PySide6.QtSensors',
        'PySide6.QtSerialPort',
        'PySide6.QtRemoteObjects',
        'PySide6.QtScxml',
        'PySide6.QtStateMachine',
        'PySide6.QtTextToSpeech',
        # Dev/test/optional packages not used by app code.
        'pytest',
        'tkinter',
        'unittest',
        'matplotlib',
        'numpy',
        'pandas',
        'PIL',
    ],
    noarchive=False,
    optimize=0,
)
pyz = PYZ(a.pure)

# The app drives the user's own Edge/Chrome over CDP and never launches
# Playwright's downloaded browsers, so drop the ~1 GB of .local-browsers
# (chromium, headless shell, ffmpeg, winldd) the Playwright hook bundles.
# driver/node.exe is kept: the Playwright driver process needs it even for
# connect_over_cdp.
a.binaries = [b for b in a.binaries if '.local-browsers' not in b[1]]
a.datas = [d for d in a.datas if '.local-browsers' not in d[1]]

# Filter out unused Qt6 DLLs and plugins to reduce exe size.
# These are explicitly unnecessary for the app's current features:
# - opengl32sw.dll: software OpenGL renderer, app uses QtWidgets only
# - Qt6Pdf/Qml/Quick/VirtualKeyboard: not imported
# - qoffscreen/qminimal: headless/minimal platforms not needed
# - qpdf/qwebp/qtiff: image format plugins not used
_unused_binaries = {
    'opengl32sw.dll',
    'qt6pdf.dll',
    'qt6virtualkeyboard.dll',
    'qt6quick.dll',
    'qt6qml.dll',
    'qt6qmlmeta.dll',
    'qt6qmlmodels.dll',
    'qt6qmlworkerscript.dll',
    'qtvirtualkeyboardplugin.dll',
    'qoffscreen.dll',
    'qminimal.dll',
    'qpdf.dll',
    'qwebp.dll',
    'qtiff.dll',
}

def _is_unused_binary(b):
    """Check if binary is in the unused set (match by basename, case-insensitive)."""
    dest_path = b[0].replace('/', '\\').lower()
    basename = dest_path.split('\\')[-1] if '\\' in dest_path else dest_path
    return basename in _unused_binaries

a.binaries = [b for b in a.binaries if not _is_unused_binary(b)]

exe = EXE(
    pyz,
    a.scripts,
    a.binaries,
    a.datas,
    [],
    name='BPMCourtAutoScan',
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=False,
    upx_exclude=[],
    runtime_tmpdir=None,
    console=False,
    disable_windowed_traceback=False,
    argv_emulation=False,
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None,
    icon='assets/app_icon.ico',
    onefile=True,
)

# Output: 'dist/BPMCourtAutoScan.exe' — a single standalone executable.
