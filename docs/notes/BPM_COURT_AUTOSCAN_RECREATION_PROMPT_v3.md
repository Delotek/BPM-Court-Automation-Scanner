# BPM Court AutoScan Recreation Prompt v3: BPM Collect, New York (Appellate Division 2nd Dept)

This version supersedes v1 and v2. It corrects the collection flow. Paste everything below the line into the AI coding assistant (Antigravity, Google Copilot, or similar). Attach: the NY job aid (`NY_Supreme_-_2nd_Dept_Manual_Download_Job_Aid_106e7a.docx`), the three screenshots of the existing BPM Court Scanner (visual reference), and the existing scanner's New York source code if available.

---

When working in an existing repository, first read its `AGENTS.md`, `CLAUDE.md`,
and the latest handoff in `PROJECT_STATUS.md`. This prompt remains the source of
requirements; `PROJECT_STATUS.md` records implementation history and verified
work. Update that status file at the end of each task as described in `AGENTS.md`.

## 1. Your role

You are building a Windows desktop application that collects court briefs for the New York Appellate Division, 2nd Department. It has a dark-themed interface modeled on the attached screenshots. Team members run it by double-clicking an executable.

It does **collection only**. Processing (Auto-Process) is a separate tool. Do not build it, show a button for it, or mention it in the UI.

Only New York is built now. The court selector shows Kentucky and Ohio as disabled entries marked "coming later." Design the code so other courts can be added as separate adapters later.

## 2. The corrected flow

The user works through six stages in order. Nothing downloads until the user chooses it.

**Stage 1: Scan the handdowns page for available months.**
Only after the user has selected "New York — AD2 (NYSCEF)" in the Assigned Court dropdown and clicked **Connect**, open `https://www.nycourts.gov/courts/ad2/handdowns.shtml`. Selecting the court alone opens nothing. Read every month that has at least one motion list or decision. Record, for each month, the documents listed (type, date, file name, link). Fill the Month dropdown with those months, newest first, shown as `DECEMBER 2026`. Do not download any PDF in this stage. Do not hardcode a month range.

**Stage 2: The user selects a month and the documents to scan.**
The user picks a month and clicks Load. The app lists that month's documents: Date, Type (Motion List or Decision), Document (file name), and Status. The user selects one or more documents. The user decides what to scan. Nothing is scanned for documents the user did not select.

**Stage 3: Read the docket numbers from the selected documents.**
For each selected document only, the app downloads the PDF to a working folder, reads the text, and extracts docket numbers. A decision may name one case or several. Show the result per document: "N dockets read from 12-11-2026_MOTION_LIST.pdf." If a PDF yields no dockets, mark that document as an error and send it to the later-check queue. Do not guess.

**Stage 4: Search each docket on NYSCEF.**
For each docket from Stage 3, open `https://iapps.courts.state.ny.us/nyscef/CaseSearch`, search the docket number, and open the result. Read the case's documents. Identify brief documents by title. Record the result for that docket: HIT (case has brief documents), NO_BRIEF (case found, no brief titles), or NOT_FOUND (no case returned). This stage downloads no brief PDFs. It only identifies them.

**Stage 5: Review the hit list and select what to download.**
The right panel shows one row per HIT docket. The user reviews the rows, reads the caption and brief titles in the detail strip, selects rows, and can mark them Done or not Done.

**Stage 6: Download selected briefs.**
The user clicks **Download All PDFs** or **Download Selected**. The app clicks
each brief in NYSCEF, saves the file exactly as the server names it (no renaming,
as the job aid requires), and marks the docket Done when all its briefs are
saved. Downloaded briefs remain in the configured local output folder. AutoScan
has no team-share destination or copy-to-share stage; any later transfer is
outside the application.

Stages 1 to 3 and Stage 4 can run separately. The user may scan today and download next week. State is saved after every docket.

## 3. What the job aid says

- The motion lists are on the handdowns page. The user uses the calendar on that page.
- The user starts collection by searching the case on NYSCEF CaseSearch, then clicks the search result to see the available documents.
- The user clicks a document title to open the file, then downloads the available document(s).
- Files are saved as-is. Names are never modified.
- The manual job aid describes a team-share destination. AutoScan does not
  perform that transfer; downloaded briefs remain in the local output folder.

**Gap in the job aid:** the section "List of Documents to Collect:" is empty. The job aid does not say which docket numbers come from which motion list or decision. The prompt assumes the docket numbers are read from the selected handdown PDFs (Stage 3). Mark this assumption `TODO(verify)` and confirm it with the user before building Stage 3's extraction rules.

**Known from the existing scanner screenshots (observed, confirm on the live page):** motion lists are named `MM-DD-YYYY_MOTION_LIST.pdf` and listed by date within a month. The existing scanner shows a Hit-List with Done, Date, Case #, Brief PDFs, and Brief Documents columns, and a separate Download step.

**Unknown until recon:** the handdowns page HTML (month and document links), decision file names and layout, the docket pattern inside the PDFs, the NYSCEF search results layout, the case document list, and the caption. Ship each as `UNVERIFIED` (section 6) and mark it `TODO(verify):`.

## 4. Non-negotiable rules

1. **Never guess page elements.** All selectors live in `config/ny_ad2.yaml`. Any `UNVERIFIED` selector makes the matching stage raise `SelectorNotVerified` before any browser action for that stage.
2. **Stage 1 downloads nothing.** Stage 3 downloads only the documents the user selected. Stage 6 downloads only the briefs the user selected.
3. **Never rename downloaded briefs.** Use the server's suggested filename.
4. **Never overwrite.** If a target name exists in staging, skip it and record `COLLISION`.
5. **Never skip silently.** Every docket from a selected document gets a Stage 4 result.
6. **Dockets that are NO_BRIEF, NOT_FOUND, ERROR, or COLLISION go to `later_check.csv`** (cumulative across sessions).
7. **Keep request rate low.** Pause between NYSCEF requests (config, default 2 seconds). One browser, no parallel requests.
8. **No credentials in code or config.** NY needs no login. Plan a secure login hook for later (Windows Credential Manager via `keyring`). Do not copy any password from any job aid.
9. **Errors never stop the run.** Catch per-docket exceptions, save a full-page screenshot, log `ERROR`, and continue.
10. **The UI never freezes.** Browser and file work runs in a background thread. The UI updates through Qt signals.
11. **The GUI never calls Playwright directly.** The GUI and the CLI both call the same functions in `collect.py`.
12. **No features beyond this spec.** No database, no web server, no scheduling, no Auto-Process, no processing or redaction.
13. **No network activity on launch.** When the application opens, it makes no network request of any kind. It does not open the handdowns page, NYSCEF, or any other site, and it does not start a browser. Selecting a court in the dropdown never causes network activity. The only network activity allowed without a further click is the handdowns month-list fetch, and it starts only when the user has selected "New York — AD2 (NYSCEF)" and clicked **Connect**. Every other network action (Refresh, NYSCEF search, source PDF download, brief download) requires its own button click. If no court is selected or the user has not clicked Connect, the Month dropdown stays empty and the status line says "Select a court, then click Connect."

## 5. Stage specifications

### 5.1 Stage 1: handdowns scan
- `fetch_handdown_index() -> list[HandDownMonth]`. Each month has `label` (`DECEMBER 2026`), `year`, `month`, and a list of `HandDownDocument` items. Each document has `kind` (`MOTION_LIST` or `DECISION`), `date`, `filename`, `url`, and `status`.
- Parse the page with selectors from config: `handdowns.month_links`, `handdowns.motion_list_links`, `handdowns.decision_links`. All `UNVERIFIED`.
- Pure function `parse_month_label("DECEMBER 2026") -> (2026, 12)`. Unit test valid, invalid, and mixed-case input.
- Motion list date comes from `MM-DD-YYYY_MOTION_LIST.pdf`. Decision date and file pattern are unknown: parse them from the link text or the page calendar, and mark `TODO(verify):`.
- A month appears if it has at least one document. Sort newest first. Drop duplicates.
- If the page cannot be read, show a message in the status line and the scan log. Leave the dropdown empty.
- Cache the index for the session. A "Refresh" button rereads the page.

### 5.2 Stage 2: month and document selection
- Loading a month fills the document table from the cached index. No network call is needed unless the user refreshes.
- Multi-select. The default is no selection. If nothing is selected, Start Scan is disabled, and the status line says "Select at least one document."
- Each row shows its Status: `Not scanned`, `Dockets read` (with the count), `Scanned — N with briefs`, `Partially scanned`, or `Error`.

### 5.3 Stage 3: docket extraction
- `download_source_pdf(document) -> Path` saves to `<log_dir>/source_pdfs/<filename>`. Skip the download if the file exists with the same size, unless Re-scan is ticked.
- `extract_dockets(text) -> list[str]` is pure. Use the regex `(\d{4})\s*-\s*(\d{4,6})` and normalize to `YYYY-NNNN...`. Mark the pattern `TODO(verify)`. Deduplicate within the document.
- `read_pdf_text(path) -> str` is the only function that imports `pypdf`. Import it inside the function.
- Record the docket count per document in the scan log and the document row.
- Zero dockets: status `Error`, note "no docket numbers read; the PDF may be scanned images, open it to check." Add to `later_check.csv`.

### 5.4 Stage 4: NYSCEF search per docket
1. If this docket already has a Stage 4 result for this month, and Re-scan is not ticked, skip it.
2. `adapter.search(docket)`: no case returned gives `NOT_FOUND`.
3. `adapter.brief_documents()` returns `(title, locator)` for each brief-titled document on the case page. Empty gives `NO_BRIEF`.
4. Otherwise `HIT`, with the matched titles, the caption if readable, and the brief count.
5. On any exception: `ERROR`, screenshot, continue.
6. Save state after every docket.
7. If a search returns several cases, the adapter must not guess. Mark the result `ERROR` with the note "multiple cases returned; choose manually." `TODO(verify)`: confirm how NYSCEF shows multiple results.

### 5.5 Brief matching
- Case-insensitive. The title must contain an include word and no exclude word. Exclude wins.
- Default include: `brief`. Default exclude: `motion`, `notice`, `order`, `decision`, `affirmation`, `affidavit`, `letter`, `stipulation`.
- Pure function in `rules.py`. Unit test it.

### 5.6 Stage 6: download selected briefs
1. `adapter.download(locator)` returns a Playwright `Download`. Read `suggested_filename`.
2. `unique_target(staging_dir, name)`. `None` means collision: record and skip.
3. Otherwise `save_as`. Zero bytes: `ERROR` for that docket.
4. A docket becomes `DOWNLOADED` and Done when all its selected briefs are saved.
5. Downloaded briefs remain in the configured local output folder. AutoScan does not copy them to a team share.

### 5.7 State file
- One JSON file per month: `<log_dir>/state/NY_AD2_<YYYY-MM>.json`.
- Contents: documents for the month with their scan status, docket results from Stage 4 (status, titles, caption, brief count, time), Done flags, and last updated time.
- Write atomically: temp file, then rename.
- Corrupt file: rename it to `*.corrupt-<time>.json` and start fresh. Never delete it.
- Pure merge rules: a re-scan replaces a docket's result, and Done survives a re-scan. Unit test both.

### 5.8 Statuses (exact strings)

Stage 4 results:
| Status | Meaning | later_check.csv |
|---|---|---|
| HIT | Case has brief documents | No |
| NO_BRIEF | Case found, no brief titles | Yes |
| NOT_FOUND | No case returned | Yes |
| ERROR | Exception, or multiple cases returned | Yes |

Stage 6 results:
| Status | Meaning | later_check.csv |
|---|---|---|
| DOWNLOADED | All selected briefs saved | No |
| COLLISION | Name already exists; nothing overwritten | Yes |
| ERROR | Exception or empty file | Yes |

Stage 3 results (source PDFs):
| ERROR | No docket numbers read from the PDF | Yes |

### 5.9 Folders and logs
- `<log_dir>/state/`: month state files.
- `<log_dir>/source_pdfs/`: downloaded handdown PDFs (motion lists and decisions).
- `<log_dir>/download_<run_id>_log.csv`: one per download action. Columns: `timestamp, run_id, docket, status, files, note`.
- `<log_dir>/later_check.csv`: cumulative. Same columns. Header written once.
- `<log_dir>/screenshots/`: error screenshots.
- Output folder (default `BPMCourtAutoScan_Data\collect\NY_AD2` next to `BPMCourtAutoScan.exe`): downloaded briefs remain here.

### 5.10 CLI (kept for testing and automation)
```
python -m bpm_collect.cli months                                       # Stage 1
python -m bpm_collect.cli documents --month 2026-12                    # list Stage 2 documents
python -m bpm_collect.cli dockets --month 2026-12 --doc 12-11-2026_MOTION_LIST.pdf   # Stage 3
python -m bpm_collect.cli search --month 2026-12 [--docket 2023-01234]  # Stage 4
python -m bpm_collect.cli download --month 2026-12 [--docket ...]      # Stage 6 download
```
The CLI and the GUI call the same functions. Browser is visible by default; `--headless` is opt-in.

### 5.11 Accuracy support (kept from earlier versions)
- Accuracy tab: pick a manual results CSV (`docket,manual_result` with values HIT, DOWNLOADED, NO_BRIEF, NOT_FOUND) and a month's state file. Show agreement percent, false positives, misses, and dockets missing from the state. Uses `compare.py`.
- "Load docket list (testing)": loads a plain CSV or TXT of dockets and skips Stages 1 to 3. Labeled clearly as a testing tool.

## 6. Configuration (`config/ny_ad2.yaml`)

- `startup.fetch_on_launch`: `false`. Must stay false. The app never fetches a site at launch. The month list is fetched only when the user clicks Connect for a selected court.
- `urls.handdowns`: `https://www.nycourts.gov/courts/ad2/handdowns.shtml`
- `urls.case_search`: `https://iapps.courts.state.ny.us/nyscef/CaseSearch`
- `output.staging_dir`: `C:/BPM/collect/NY_AD2`
- `output.log_dir`: `C:/BPM/collect/logs`
- `brief_match.include_any`, `brief_match.exclude_any`
- `timeouts_ms.{navigation,action,download}`
- `pause_seconds_between_dockets`
- `browser.channel`: `chrome` (default on work PCs) or `chromium`
- `selectors.handdowns.{month_links,motion_list_links,decision_links}`: `UNVERIFIED`
- `selectors.nyscef.{case_search_input,case_search_submit,result_link,document_link,caption}`: `UNVERIFIED`

Use forward slashes or quote Windows paths in YAML.

Each stage checks only its own selectors. Stage 1 needs the handdowns selectors. Stages 4 and 6 need the NYSCEF selectors. A stage with `UNVERIFIED` selectors refuses to run and shows which selectors are missing and how to run recon.

## 7. Desktop application

### 7.1 Framework and launch
- PySide6 with the Fusion style and a Qt stylesheet. No web view, no Electron, no web server.
- `python -m bpm_collect.app` opens the window. The packaged `BPMCollect.exe` does the same with a double-click.

### 7.2 Look and feel (match the screenshots)
The colors are approximations taken from the screenshots. Match them visually.
- Window background: very dark charcoal, about `#161616`. Panels: `#1f1f1f`. Table headers and raised surfaces: `#262626`.
- Text: `#e8e8e8` primary, `#9a9a9a` secondary.
- Primary buttons (Start Scan, Download All PDFs): bright green, about `#3ddc7a`, dark text.
- Clear / Reset All: dark red, about `#a52a2a`.
- Secondary buttons: `#2e2e2e` with a `#3a3a3a` border. Disabled: `#444` with `#777` text.
- Selected row: dark green tint, about `#1f3a2a`.
- Status colors: HIT `#3ddc7a`, NO_BRIEF `#e0a030`, NOT_FOUND `#9a9a9a`, ERROR `#f05a5a`, DOWNLOADED `#3ddc7a`, COLLISION `#ec7b2e`.
- Type tags: Motion List and Decision in two different accent colors.
- Scan log and file paths: Consolas, fallback Courier New. The scan log uses green monospace text.
- All colors and fonts live in `gui/theme.py`.

### 7.3 Window layout
**Header:** title "BPM Court AutoScan" with version. Tabs: **Collect Briefs (NY)** (default), **Collected Hub**, **Later Check**, **Accuracy**. No Auto-Process tab. Right side: status text, **Clear / Reset All** (red, confirm first), **Logs**, **About**.

**Court bar:** "Assigned Court:" dropdown that starts on a blank "Select a court…" entry. It lists "New York — AD2 (NYSCEF)" as enabled, and Kentucky and Ohio as disabled with "coming later." New York is not preselected.
- Next to the dropdown, a **Connect** button (green). It is disabled until a court is selected, and it does nothing when a disabled court or the blank entry is chosen.
- After Connect, the button changes to **Disconnect** (grey), and a status label shows the state: "Not connected," "Connecting to handdowns page…," "Connected — N months available," or "Connection failed — click Connect to retry." Changing the dropdown while connected does not connect or disconnect by itself; the user must click Disconnect first.
- Disconnect clears the month list and document table from the screen and makes no network request. It does not delete any files or saved state. Text: "1 court active — New York."

**Left panel (stages 1 to 4):**
- Month dropdown, **Refresh** and **Load**. Summary: "N months available • N documents • N selected."
- Document table: Date, Type, Document, Status. Multi-select.
- **Start Scan** (green): runs Stages 3 and 4 for the selected documents. **Stop**. Checkbox **Re-scan from scratch (verify)**. **Load docket list (testing)**.
- Progress bar with "done of total" and the current docket.
- **Scan Log**: green monospace, append-only, auto-scroll, with **Clear** and **Expand**.

**Right panel (stages 5 and 6): Hit-List:**
- Filter: Whole month or one document. Search box. **Hide downloaded** checkbox. Counter line: "N cases • N brief PDFs • Done: x/y cases."
- Columns: checkbox, #, Done, Date, Case #, Brief PDFs, Brief Documents.
- Detail strip: full caption and brief titles for the selected row. When nothing is selected: "Click a row above to view full Case Caption & Brief Document titles."

**Bottom row:** **Download All PDFs (N)** (green), **Download Selected**, **Open Staging Folder**, **Mark / Unmark**, **Copy Case #**.

**Collected Hub:** downloaded files by month and docket. Open staging, Reload.

**Later Check:** read-only view of `later_check.csv` with status colors. Reload. Open file.

**Accuracy:** as in 5.11.

### 7.4 Behavior
- **Startup:** the window opens with no court selected and status "Not connected." The Month dropdown and document table are empty, and the status line reads "Select a court, then click Connect." No browser, no network request, no handdowns fetch.
- **Selecting a court:** choosing "New York — AD2 (NYSCEF)" only changes the dropdown and enables the Connect button. It makes no network request and starts no browser.
- **Connect:** clicking Connect fetches the handdowns month list once. Progress appears in the scan log. On success the Month dropdown fills, and the status reads "Connected — N months available." On failure the status says "Connection failed," and nothing else is attempted until the user clicks Connect again.
- **Refresh** (left panel) rereads the handdowns page. It is enabled only while connected.
- Only one browser action runs at a time. Other action buttons are disabled while one runs, and the status line says why.
- Stop finishes the docket in progress, saves state, and returns. Stop stays disabled until the worker has finished.
- Closing during a scan asks: "Stop the current scan and close? Progress is saved." It then stops, saves, and closes.
- Clear / Reset All clears what is on screen after confirmation. It never deletes downloaded files or source PDFs. Deleting state requires a second confirmation.
- Double-click a hit row to open the staging folder. Copy Case # copies the docket and confirms in the status line.
- Settings are JSON in `%APPDATA%\BPMCollect\settings.json`. Corrupt settings fall back to defaults with a notice.
- Keyboard: Ctrl+R starts a scan, Ctrl+D downloads all hits, Esc stops, Ctrl+L focuses the scan log.
- Plain English everywhere. "No brief found on the case page," not "NO_BRIEF."

### 7.5 Packaging
- `BPMCollect.spec` for PyInstaller, `--windowed`, `--onedir`. State the choice in the README. Icon placeholder at `assets/app.ico`. `config` folder next to the executable.
- The executable does not bundle browsers. It uses installed Chrome by default, with a clear message if Chrome is missing.
- `build_app.bat` creates or reuses a virtual environment, installs requirements, runs PyInstaller, and prints the output path. No administrator rights.

## 8. Project structure

```
bpm_collect/
  README.md
  requirements.txt             playwright>=1.47, PyYAML>=6.0, PySide6>=6.7, pypdf>=4.0, pytest>=8.0
  BPMCollect.spec
  build_app.bat
  assets/app.ico
  config/ny_ad2.yaml
  bpm_collect/
    __init__.py
    rules.py                   brief matching (pure)
    docket_list.py             docket normalization, CSV/TXT loading (pure)
    handdowns.py               month label parsing, document date parsing (pure)
    pdf_dockets.py             extract_dockets(text) (pure); read_pdf_text() (imports pypdf inside the function)
    state.py                   month state file, atomic save, merge rules (pure)
    store.py                   statuses, unique_target(), logs, later-check queue
    compare.py                 accuracy comparison (pure)
    settings.py                user settings file I/O (no GUI)
    ny_ad2.py                  Playwright adapter: handdowns, source PDF download, NYSCEF search, brief locators, download
    collect.py                 stage functions with callbacks and a stop event
    cli.py                     command-line entry point
    app.py                     GUI entry point
    gui/
      theme.py
      main_window.py
      collect_tab.py           left panel, hit-list, bottom actions
      hub_tab.py
      later_check_tab.py
      accuracy_tab.py
      settings_dialog.py
      worker.py                QThread wrapper around collect.py
  tools/
    recon_ny.py                saves handdowns and NYSCEF HTML, screenshots, element lists, one motion list PDF, one decision PDF, one NYSCEF case
  tests/
    test_rules_and_dockets.py
    test_handdowns.py
    test_pdf_dockets.py
    test_state.py
    test_collect_stages.py     each stage with a fake adapter; no browser
    test_gui_smoke.py          skipped without a display
```

Pure modules must not import Playwright, PySide6, or pypdf at module level.

## 9. Recon and the first real test

The existing BPM Court Scanner's New York code is the best reference for the handdowns and NYSCEF selectors. If you have it, copy the selectors and patterns into `config/ny_ad2.yaml` with a comment naming the source. Keep them `UNVERIFIED` until a live check confirms them.

`tools/recon_ny.py` must:
- Save the handdowns page HTML, a screenshot, and the element list with all month options and document links.
- Download one motion list and one decision into `recon/`, and print the first 40 lines of extracted text from each.
- Save the link text and URL for each document on the page, so the two file name patterns can be compared.
- Open one NYSCEF case from a known docket and save its HTML, caption, and document list.

## 10. Tests

- Pure-function tests for: brief matching, docket normalization and loading, month label parsing, document date parsing, docket extraction from sample text (including zero dockets and duplicates), state save and load (atomic write, corrupt file renamed), merge rules (re-scan replaces, Done survives), `unique_target`, logs, and comparison counts.
- `test_collect_stages.py` with a fake adapter: Stage 1 downloads nothing; Stage 3 downloads only selected documents; Stage 4 produces HIT, NO_BRIEF, NOT_FOUND, and ERROR correctly; a multiple-case result becomes ERROR; resume skips finished dockets; Stage 6 saves only selected briefs and records collisions; Stop ends after the current docket and saves state.
- `test_gui_smoke.py`: the window builds, the theme applies, the tabs and court dropdown show the correct enabled and disabled entries, and the court dropdown starts blank. Creating the window makes no network request and starts no browser (patch both and assert neither is called). Selecting New York makes no fetch. Clicking Connect triggers exactly one handdowns fetch. Clicking Disconnect triggers none. Skip without a display.
- No test touches the network or launches a browser.

## 11. Verification and report

Confirm each item and report the result:
1. `pytest -q` passes.
2. `py_compile` passes on every module.
3. With the shipped config: Stage 1 refuses to run and names the handdowns selectors. Stage 4 refuses and names the NYSCEF selectors. No browser starts in either case.
4. Stage 1 downloads no PDF. Confirm with a test.
4a. Launching the app makes no network request and starts no browser. Confirm with a test that patches the network and browser entry points and asserts neither is called when the window is created. Confirm that selecting "New York" makes no network request, that clicking Connect with New York selected triggers exactly one handdowns fetch, and that Connect with the blank entry, Kentucky, or Ohio triggers none (the button is disabled for them). Confirm that Disconnect makes no network request.
5. Stage 3 downloads only the selected documents. Confirm with a test.
6. State survives a restart: a stopped scan resumes at the next unfinished docket.
7. The window matches the screenshots' structure. If there is no display, say so and confirm by code review.
9. `python -m bpm_collect.app` and `python -m bpm_collect.cli --help` run.
10. `build_app.bat` produces `dist/BPMCollect/BPMCollect.exe`, or the exact steps to build it.
11. No password, email, or hardcoded URL appears outside config.

State plainly that the live sites are untested and that every selector is `UNVERIFIED` until recon. List every `TODO(verify)` left in the code.

## 12. Open questions the AI must flag, not guess

- Do docket numbers come from the handdown PDFs (Stage 3)? The job aid's "List of Documents to Collect" is empty.
- Decision file names and layout, and whether a decision names one case or several.
- How NYSCEF shows multiple cases for one docket.
- Whether documents open in a new tab instead of downloading.

---

## Notes for the user (not for the AI)

- Attach the three screenshots and the job aid.
- Attach the existing scanner's New York code if you have it. It saves recon work.
- Answer the open questions before Stage 3 is built, especially whether the docket numbers come from the handdown PDFs.
- Fill in the "List of Documents to Collect" section of the job aid, or tell us the source of the docket numbers.
- PySide6 and pypdf are new dependencies. Ask IT to approve them, plus PyInstaller.
- Remove any password from the Illinois job aid before sharing it with any AI tool, and rotate that password.
