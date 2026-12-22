# GUI_MAP.md — BPM Court AutoScan widget map

Descriptive map of every window, tab, container, widget, and table in the
PySide6 GUI (`bpm_court_autoscan/gui/`). **Read-only reference** — the layout is
locked per `CLAUDE.md` ("GUI & Layout Lock: DO NOT MODIFY WITHOUT EXPLICIT
PERMISSION"). This file describes what exists; it does not change anything.

Layout order below matches `_build_ui()` in `main_window.py` and
`collect_tab.py`. All geometry numbers are unscaled — `theme.apply_dark_theme()`
multiplies them through `responsive.scale_px()` / `scale_pt()` at startup.

```
MainWindow
├── HeaderBar (QFrame, objectName "HeaderBar")
│   ├── app_badge  QLabel "⚖"  (AppBadge, 36×36)
│   ├── title block (TitleLabel "BPM Court AutoScan" + VersionLabel "v1.0 • Live")
│   ├── <stretch>
│   └── menu_btn  _DotsMenuButton (objectName "MenuButton", 34×34)
│       └── self.menu  QMenu (objectName "HeaderMenu")
│           ├── clear_btn   "🗑  Clear / Reset All"  (DangerButton)
│           ├── logs_btn    "▤  Logs"                (plain row button)
│           └── about_btn   "ⓘ  About"               (plain row button)
├── tab_bar  QTabBar  (expanding=False, drawBase=False — ABOVE CourtBar)
│   ├── "Manual Court Collection"
│   ├── "Collected Hub"
│   ├── "Later Check   +0"      (count updated by MainWindow)
│   └── "Accuracy   • 0"
├── court_bar  QFrame (objectName "CourtBar")
│   ├── step1_pill  StepGuidePill  "1. Select an assigned court and click Connect"
│   ├── court_lbl   SecondaryLabel "Assigned Court:"
│   ├── court_combo QComboBox (setSizeAdjustPolicy AdjustToContents)
│   ├── connect_btn (objectName "ConnectButton") — inner QHBoxLayout (SetFixedSize):
│   │   ├── connect_dot   QFrame 8×8, border-radius 4 (state-colored)
│   │   └── connect_label QLabel ("Connect" / "Connecting..." spinner / "Connected" / "Failed — Retry")
│   ├── open_sites_btn  "↗  Open Court Sites"
│   └── workflow_guide_btn "📖  NY Workflow Guide" (SecondaryButton, visible only for NY AD2)
└── tab_stack  QStackedWidget (tab_bar.currentChanged → _on_tab_changed)
    ├── [0] CollectTab   — see §1
    ├── [1] HubTab       — see §2
    ├── [2] LaterCheckTab— see §3
    └── [3] AccuracyTab  — see §4
```

Not visible but part of the window: `self.statusBar().hide()` at startup and
`MainWindow.set_status()` is a no-op — all status/error text goes to the Scan
Log. Keyboard shortcuts (`_bind_shortcuts`): **Ctrl+R** start scan,
**Ctrl+D** download all hits, **Esc** stop active worker, **Ctrl+L** focus
Scan Log.

Connect button states (`setProperty("state", …)` on ConnectButton):
`""` (default) → spinner `QTimer` 120 ms cycling `_SPINNER_FRAMES`
`◐◓◑◒` with "Connecting..." → `connected` (emerald) or `failed`
(crimson). Never append extra status text inside the button.

---

## §1 CollectTab — "Manual Court Collection" (`gui/collect_tab.py`)

Root: `QSplitter` (Horizontal, handleWidth 12) — left stretch **38**, right **62**.

### Left panel — PanelFrame (scan controls + documents)

Top → bottom in `_build_ui()`:

| Widget | Type / objectName | Notes |
|---|---|---|
| step2_pill | StepGuidePill | Step 2 guide text (select month & scan) |
| month_row | QHBoxLayout | |
| └ month_lbl | SecondaryLabel | "Month:" |
| └ month_combo | QComboBox | placeholder "Select Month & Year...", `setMaxVisibleItems(10)`, QSS `combobox-popup: 0`; `_on_months_loaded()` calls `setCurrentIndex(-1)` to stay on placeholder until user picks |
| summary_strip | SummaryStrip | month/docket summary line |
| doc_table | `_EmptyStateTable(0, 4)` | Headers: **Date, Type, Document, Status**. Empty state paints centered "No documents" text only (no emoji/icon). Double-click (`_on_doc_double_clicked`) opens local source PDF → stored URL fallback |
| step3_pill | StepGuidePill | Step 3 guide text (review hit list) |
| btn_row | QHBoxLayout | |
| └ start_scan_btn | PrimaryButton | "▶  Start Scan" (Ctrl+R) |
| └ stop_btn | plain button | "☐  Stop" (Esc) |
| └ rescan_check | QCheckBox | "Re-scan (verify)" |
| └ load_docket_list_btn | plain button | "Load docket list" |
| log_card | LogCard (progress dashboard) | contents below |

LogCard contents:

- `scan_progress_title` — activity heading label
- `scan_status_dot` QFrame 8×8 (radius 4) + `scan_status_label` "Idle"
- `expand_log_btn` ExpandLogButton → `_ExpandedLogDialog` (full log viewer)
- `detail_progress_bar` QProgressBar (6 px) + `detail_progress_caption`
- `activity_card` CurrentActivityCard — current activity text
- `self._step_labels` — 4-step checklist labels
- pill counters row: `pill_briefs`, `pill_scanned`, `pill_remaining`, `pill_elapsed`
  (PillCounter / NeutralPillCounter)
- `scan_log` — QPlainTextEdit (objectName "ScanLog", read-only, mono 9 pt,
  `maxBlockCount 2000`) — **hidden**; visible only via the expand dialog.
  Ctrl+L focuses it.

### Right panel — PanelFrame (hit list)

Top → bottom:

| Widget | Type / objectName | Notes |
|---|---|---|
| top_row | QHBoxLayout | filter/search row |
| └ date_filter_combo | QComboBox | "Whole month" default; maxVisibleItems 10, `combobox-popup: 0` |
| └ search_edit | QLineEdit | placeholder "🔍  Search Case #, caption, or brief title..." |
| └ hide_done_check | QCheckBox | "Hide downloaded" |
| └ hit_counter_label | SecondaryLabel | "N cases • N PDFs" |
| action_row | QHBoxLayout — 6 buttons, all `setProperty("compactToolbar", True)` | |
| └ download_all_btn | PrimaryButton | "All (N)" — Download All PDFs (Ctrl+D) |
| └ download_selected_btn | OutlineGreenButton | "Selected" — Download Selected |
| └ open_pdfs_btn | plain | "Open PDFs" — Open PDFs Folder |
| └ scan_downloads_btn | plain | "Scan DLs" (accessibleName "Scan Downloads") |
| └ mark_btn | plain | "Mark / Unmark" |
| └ copy_case_btn | plain | "Copy Case #" |
| `self.hit_table` | QTableWidget(0, 7) | Headers: **⇅, #, Done, Date, Case #, Brief PDFs, Brief Documents**. Sorting enabled for the user; cols 0–5 ResizeToContents, col 6 Stretch. Numeric cells use `_NumericItem` so sorting stays numeric |
| detail_frame | HintBanner | bottom preview strip |
| └ detail_label | InfoBanner | "ⓘ  Click a row above to view full Case Caption & Brief Document titles" — `_update_detail_strip()` maps clicked row (col 4 = Case #) to `self._state["results"][docket]` caption/titles |

#### Hit-table row order (locked behavior)

`_refresh_hit_table()` rebuilds rows in strict PDF-list order:

1. `setSortingEnabled(False)`
2. `setRowCount(0)`
3. `insertRow(row)` in `enumerate(filtered, start=1)` order — first case
   number is row 1 at top; later listings append at the bottom; never
   prepend, never re-order
4. restore prior sort indicator / `setSortingEnabled(True)`

Upstream, `collect.merge_scan_result()` relies on Python dict insertion
order so month-state JSON and scan results keep the same order.
Regression tests: `tests/test_gui_hit_table_order.py`.

### CollectTab dialogs

- `_ResetOptionsDialog(QDialog)` — Clear/Reset options
  (InfoCard / DialogTitle / DialogSubtitle / FormLabel / PathLabel / Divider
  styling from `theme.py` dialog QSS).
- `_ExpandedLogDialog(QDialog)` — expanded Scan Log viewer.

---

## §2 HubTab — "Collected Hub" (`gui/hub_tab.py`)

`QTableWidget(0, 5)`, sorting enabled. Headers:
**Docket, Month, File Count, File Names, Downloaded Time**.
`reload()` globs `state_dir/NY_AD2_*.json` month-state files and fills rows.

## §3 LaterCheckTab — "Later Check" (`gui/later_check_tab.py`)

`QTableWidget(0, 6)`, sorting enabled. Headers:
**Timestamp, Run ID, Docket, Status, Files, Note**.
Renders `reversed(rows)` newest-first; Status cell foreground uses
`theme.status_color(status)`. Tab label shows pending count ("Later Check   +N").

## §4 AccuracyTab — "Accuracy" (`gui/accuracy_tab.py`)

`QFormLayout` (no table):

- `manual_csv_edit` — path editor for the manual CSV
- `state_json_edit` — path editor for month-state JSON
- Compare button → `run_comparison()` → `compare.compare_manual_to_state`
- `summary_label` — result counts line
- `report_view` QPlainTextEdit (read-only) — full comparison report

Tab label shows report count ("Accuracy   • N").

---

## §5 Dialogs opened from the main window

| Dialog | Class / file | Contents |
|---|---|---|
| Settings | `SettingsDialog(QDialog)` in `gui/settings_dialog.py`, title "Settings", min width 520 | output_dir_edit, log_dir_edit, browser_channel_combo ["chrome","msedge","chromium"], browser_executable_edit |
| About | `AboutDialog(QDialog)` in `gui/settings_dialog.py`, title "About BPM Court AutoScan v1.0.0" | app info text |
| NY Workflow Guide | `NYWorkflowGuideDialog(QDialog)` in `gui/ny_workflow_guide.py`, title "New York — AD2 (NYSCEF) Workflow Guide" | built from module constants: JOB_AID_SOURCES, AUTOSCAN_OUTPUT_DIR "BPMCourtAutoScan_Data\collect\NY_AD2", TARGET_DOCUMENTS, STEPS (4 sections); helpers `_section()`, `_targets_frame()`, `_rules_frame()`. **Auto-sync rule:** any NY AD2 scraping/matching/URL/download change must update this file in the same commit |

---

## §6 theme.py — palette and QSS contract

Palette constants (dark navy-slate):

| Constant | Value |
|---|---|
| BG_WINDOW | #111622 |
| BG_PANEL | #1a212e |
| BG_HEADER | #222b3a |
| BG_INPUT | #131823 |
| BORDER_COLOR | #2a3444 |
| TEXT_PRIMARY | #f1f5f9 |
| ACCENT_GREEN | #10b981 |

`STATUS_COLORS`: HIT #10b981 · NO_BRIEF #e0a030 · NOT_FOUND #94a3b8 ·
ERROR #ef4444 · DOWNLOADED #10b981 · COLLISION #ec7b2e · REJECTED #94a3b8
(fallback TEXT_PRIMARY). `status_color()` resolves a status string to color.

`build_stylesheet(scale)` emits QSS keyed on objectNames — renaming an
objectName changes styling:
PanelFrame, HeaderBar, CourtBar, LogCard, SummaryStrip, HintBanner,
DetailStrip, InfoBanner, StepGuidePill, PillCounter, NeutralPillCounter,
SecondaryLabel, MutedLabel, TitleLabel, VersionLabel, AppBadge, ScanLog,
PrimaryButton, OutlineGreenButton, DangerButton, ConnectButton[state=…],
MenuButton, HeaderMenu, ExpandLogButton, CurrentActivityCard, plus dialog
classes (InfoCard, DialogTitle, DialogSubtitle, FormLabel, PathLabel,
Divider) and `QComboBox { combobox-popup: 0; }` +
`setMaxVisibleItems(10)` dropdown compactness.
`apply_dark_theme(app, scale)`: Fusion style + dark QPalette + stylesheet.

## §7 responsive.py — scaling engine

`REFERENCE_WIDTH 1440 × REFERENCE_HEIGHT 900`, `SCALE_MIN 0.72`,
max 1.0. `compute_ui_scale()` uses the limiting ratio and the formula
`1.0 + (limiting_ratio - 1.0) * 0.9`, clamped to [0.72, 1.0]; stored as
`QApplication.property("bpm_ui_scale")`. `scale_px()`, `scale_pt()`,
`scale_margins()` read that property.

## §8 worker.py — threading contract (GUI never calls Playwright)

QThread workers with Qt signals only; factories wrap `collect.py` calls:

| Worker | Made by | Signals |
|---|---|---|
| ConnectBrowserWorker | `make_connect_browser_worker` | opened, failed(str), finished_result |
| MonthBrowserWorker | `make_fetch_months_worker`, `make_month_browser_worker` | months_loaded, log_message, failed |
| CollectorWorker | `make_load_documents_worker`, `make_scan_worker`, `make_download_worker` | log_message, progress_updated(int,int,str), status_changed, state_updated(dict), verification_required / verification_cleared, finished_result, failed(str), browser_closed |

Manual-verification handling: `VERIFICATION_TIMEOUT_SECONDS = 300` polled
at 1 s → `HumanVerificationRequired`; browser-window-closed detection via
`_is_close_shaped()` → `BROWSER_CLOSED_MESSAGE`. All browser/file work runs
in the worker thread — the UI never freezes (CLAUDE.md rule 9).

---

## §9 Quick index: tables

| Table | File | Columns | Sorting |
|---|---|---|---|
| doc_table | collect_tab.py (left) | Date, Type, Document, Status | disabled (list order) |
| hit_table | collect_tab.py (right) | ⇅, #, Done, Date, Case #, Brief PDFs, Brief Documents | user-sortable; rows inserted in PDF-list order (see §1) |
| HubTab table | hub_tab.py | Docket, Month, File Count, File Names, Downloaded Time | enabled |
| LaterCheckTab table | later_check_tab.py | Timestamp, Run ID, Docket, Status, Files, Note | enabled; data newest-first |
| AccuracyTab | accuracy_tab.py | (no table — form + report_view) | — |
