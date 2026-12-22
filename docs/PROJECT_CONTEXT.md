# BPM Court AutoScan — Project Context

Last checked against source: **2026-12-18**. This document describes the current
repository implementation; when it conflicts with source code, verify the code
and report the discrepancy rather than treating this document as proof.

## Project overview

- **Application:** BPM Court AutoScan (`bpm_court_autoscan`), version 1.0.0.
- **Purpose:** Internal Windows desktop and CLI tool for collecting New York
  Appellate Division, Second Department (NY AD2) court briefs. It identifies
  brief-titled NYSCEF documents, downloads selected files under server-suggested
  names, and keeps downloaded files in the configured local output folder.
- **Users:** BPM team members doing NY AD2 court-document collection.
- **Scope:** Collection only. Processing, redaction, and Auto-Process are separate
  tools and are not part of this application.
- **Technologies:** Python; PySide6/Qt desktop GUI; synchronous Playwright browser
  automation isolated in QThread workers; PyYAML configuration; `pypdf` imported
  lazily for PDF text extraction; pytest; keyring hook for future credentials;
  PyInstaller `--onedir` packaging.
- **Persistence:** No database. Per-month state is JSON under the configured log
  directory; operational records use CSV files. Downloaded PDFs are stored in
  the configured staging/output directory.

## Verified source layout and responsibilities

### Application package

- `bpm_court_autoscan/app.py`: creates the `QApplication`, applies the theme,
  builds `MainWindow`, and starts the Qt event loop.
- `bpm_court_autoscan/cli.py`: CLI commands (`scan`, `download`, `status`);
  dispatches into the shared collection core.
- `bpm_court_autoscan/collect.py`: shared month discovery, document listing,
  scanning, NYSCEF result handling, and downloading.
- `bpm_court_autoscan/ny_ad2.py`: `CourtAdapter` interface and `NYAD2Adapter`,
  which owns Playwright runtime/browser/context/page and implements NY AD2 and
  NYSCEF navigation.
- `bpm_court_autoscan/motion_list.py`: month/date parsing, `HandDown` and
  `MonthOption` data structures, per-entry docket extraction, and lazy PDF text
  reading.
- `bpm_court_autoscan/rules.py`: brief-title matching.
- `bpm_court_autoscan/docket_list.py`: docket normalization/loading for the
  manual testing-list workflow.
- `bpm_court_autoscan/state.py`: pure JSON state creation, loading, merging, and
  atomic saving.
- `bpm_court_autoscan/store.py`: status constants, YAML loading, path helpers,
  collision-safe filenames, selector validation, and CSV logging.
- `bpm_court_autoscan/compare.py`: accuracy comparison between manual results
  and saved state.
- `bpm_court_autoscan/settings.py`: user settings paths and JSON settings I/O.
- `bpm_court_autoscan/court_registry.py`: NY AD2 adapter configuration/registry;
  Kentucky and Ohio adapters are not implemented.
- `bpm_court_autoscan/human_verification.py`: manual website verification
  callback helpers.
- `bpm_court_autoscan/gui/`: `MainWindow`, the collection tab and secondary
  tabs, theme/responsive helpers, settings/about dialogs, workflow guide, and
  QThread workers.

### GUI/browser relationship

- `gui/main_window.py` owns court selection, Connect state, top-level tabs, and
  application-exit cleanup.
- `gui/collect_tab.py` owns month/document selection, Start Scan and download
  controls, the Scan Progress dashboard, scan log, and Hit-List.
- `gui/worker.py` contains `CollectorWorker` for finite collection work,
  `MonthBrowserWorker` for the separate Open Site action, and
  `ConnectBrowserWorker` for the persistent Connect browser. Browser/file work
  runs outside the GUI thread; updates return through Qt signals.
- `collect.py` is shared by GUI workers and CLI commands. Collection workers
  create/use their own adapter contexts; the persistent Connect browser is not
  the same browser session used by a later scan/download operation.

### Configuration and supporting directories

- `config/ny_ad2.yaml`: court identity, configured URLs, browser channel,
  selectors, timeouts, output/log/share directories, and brief matching rules.
- `tests/`: unit and GUI tests, including `test_gui_connect.py`.
- `tools/recon_ny.py`: live-site recon tool. Recon output may be saved under
  `recon/`; `docs/LIVE_SITE_VERIFICATION_PROCEDURE.md` documents the current
  manual verification procedure.
- `BPM_COURT_AUTOSCAN_RECREATION_PROMPT_v3.md`: authoritative feature
  requirements and standalone project-recreation prompt.
- `AGENTS.md` and `CLAUDE.md`: shared and project-specific agent workflow and
  restrictions.
- `PROJECT_STATUS.md`: dated handoff and development history.
- `README.md`: installation, run, collection, and packaging instructions.
- `build/`, `bin/`, and `dist/` are packaging/build outputs, not the source of
  truth for implementation.

## Current implemented workflow

### Startup and Connect

1. The application opens with no court selected and makes no network request or
   browser launch.
2. The court dropdown enables NY AD2; Kentucky and Ohio are disabled. Selecting
   a court alone does not connect.
3. Clicking Connect starts a visible (`headless=False`) `ConnectBrowserWorker`.
   It uses the configured `urls.handdowns` URL (currently
   `https://www.nycourts.gov/courts/ad2/handdowns.shtml`) and asks the adapter to
   fetch available months.
4. On success, `MainWindow._connect_worker` retains the worker. The worker keeps
   the adapter's Playwright runtime, browser, context, and page alive while
   waiting for explicit disconnect or page closure. The button displays
   **Connected**; its tooltip says **Click to disconnect**. Repeated Connect
   clicks do not create another browser.
5. Clicking the Connected button requests worker shutdown; the worker closes
   adapter resources in `finally`. Manually closing the browser also ends the
   worker. `MainWindow.closeEvent` requests shutdown on application exit.
   Navigation/adapter errors are logged and do not leave the UI marked connected.
6. Cloudflare/hCaptcha verification is not bypassed. The visible page is left
   available for manual verification through the existing callback mechanism.
7. The bottom QMainWindow status bar is intentionally hidden and `set_status()`
   is a no-op; the Connect button and Scan Log are the visible connection/error
   indicators.

### Month, document, scan, and results flow

1. At startup, `CollectTab._load_cached_months_from_local_storage()` lists
    locally cached `NY_AD2_<YYYY-MM>.json` month files. The dropdown stays
    unselected, the document table stays empty, and startup makes no network
    request.
2. Connect opens the visible browser and fetches available months. The retained
    `ConnectBrowserWorker` then calls `collect.retrieve_all_months_documents()`
    to retrieve document listings and save per-month JSON state. This is
    background retrieval; it does not select a month or populate the table.
3. Selecting a month calls `CollectTab._on_month_changed()`, which reads local
    month state only. It never launches a browser or makes a network request. A
    missing cache shows a prompt to Connect and complete retrieval; incomplete
    retrieval shows its available cached documents and a warning. The dropdown
    stays at its placeholder after month loading/connection until the user picks
    a month.
4. The document table lists motion lists/decisions. In normal GUI mode, Start
    Scan is disabled until a month and at least one document row are selected;
    only selected documents are scanned. When cached state supplies the table
    while `_documents` is empty, `_selected_handdowns()` reconstructs selected
    `HandDown` objects from state before passing them to `make_scan_worker()`.
    The manual testing-list workflow
    enables Start Scan for a selected month once a valid docket list is loaded.
    The CLI can scan all documents for a month or use a manual docket list.
5. `collect.scan_month()` downloads selected source PDFs into the log-side
   `motion_lists` directory, extracts per-entry docket data using
   `motion_list.extract_case_entries()`, and searches each unique docket. It
   saves month state after work and records applicable failures in
   `later_check.csv`.
6. NYSCEF search, caption reading, and brief matching are implemented by
   `NYAD2Adapter`; brief titles are filtered by `rules.is_brief_title()`.
   NYSCEF manual verification is fail-closed: the adapter checks for a visible
   configured form/result, never reads hCaptcha response fields, and does not
   reload or resubmit after manual verification. A recurring challenge or a
   post-submit challenge without a confirmed result raises
   `HumanVerificationRequired`; `collect.scan_month()` stops and leaves the
   current docket retryable rather than recording a false NOT_FOUND.
   Results include HIT, NO_BRIEF, NOT_FOUND, and ERROR; the Hit-List presents
   reviewable hits.
7. Download All/Selected uses `collect.download_hits()`. Brief PDFs use the
   server-suggested filename; collisions are recorded rather than overwritten.
8. Downloaded files remain in the local output folder. The Accuracy tab compares
   manual CSV results with saved month state.

The left collection panel has a flexible document table above fixed Step 3 and
scan controls, with a separate Scan Progress dashboard below. The dashboard
shows run status, progress/ETA, current activity, a four-step checklist, metric
pills, and an icon action that opens the Developer Scan Log dialog. The old
bottom progress strip is removed, but its three legacy progress widgets remain
unparented attributes and are still updated for compatibility.

## Feature status and known gaps

### Implemented (automated tests exist)

- PySide6 dark-theme GUI, court dropdown, tabs, scan log, Hit-List, settings, and
  responsive layout.
- Shared GUI/CLI collection workflows.
- Config-driven NY AD2 handdowns and NYSCEF adapter, month/document parsing,
  PDF text extraction, docket scanning, brief matching, and download.
- JSON month state, CSV logs/later-check queue, collision protection, and
  manual docket-list testing input.
- Connect's visible browser retention, disconnect, manual-close, failure, and
  app-exit lifecycle are covered with fake-adapter/GUI tests.
- NYSCEF hCaptcha handling waits for manual verification without inspecting
  response tokens or automatically reloading/resubmitting. A repeated or
  unresolved post-submit challenge stops the scan with the current docket
  retryable; focused fake-page tests cover the stop conditions.
- Cached-month Start Scan resolves selected rows from saved month state when
  the in-memory document list is empty or lacks a selected filename. Tests
  cover single/multiple rows and the scan-worker handoff.
- Start Scan enablement is gated by a selected month and valid input, including
  restoration after worker completion; tests cover selected-document and manual
  docket-list paths.
- Responsive layout tests check table/footer separation and Hit-List controls;
  offscreen GUI tests exercise dashboard progress/ETA/activity updates and the
  expanded developer log. The responsive checks include a 1280x600 viewport.

### Implemented but not live-site verified

- The Connect lifecycle code opens the configured NY AD2 URL in visible mode and
  keeps the worker and adapter alive. The tests use fakes; they do not prove
  actual site navigation, visible browser usability, or physical interaction.
- Calendar parsing, NYSCEF searches, CAPTCHA handoff, and PDF
  naming/download behavior have not been verified end to end on the live service
  in the latest recorded validation.

### Explicitly incomplete or unverified

- `config/ny_ad2.yaml` currently marks NYSCEF selectors `caption`,
  `document_link`, and `result_link` as `UNVERIFIED`. Saved
  `recon/nyscef_search.html` and `recon/nyscef_search_elements.json` show the
  CaseSearch input and submit controls, but no result/case/document page. Do not
  claim all NYSCEF selectors are verified or guess replacements.
- `motion_list.py` retains `TODO(verify)` notes for docket row/pattern
  confirmation against additional real PDFs and decision-date/file patterns.
- `ny_ad2.py` retains a `TODO(verify)` for whether NYSCEF document clicks
  download files or open a new tab.
- hCaptcha/Cloudflare may require user interaction. No bypass, stealth behavior,
  fingerprint manipulation, or alternate-browser evasion is allowed.
- The new fail-closed hCaptcha behavior is covered by fake-page tests only.
  Neither the reported live rejection loop nor live NYSCEF behavior has been
  independently reproduced or verified; no live recon was performed for that
  change.
- The project status records that live recon was not performed. Treat tests,
  saved artifacts, and source review as distinct from live-site verification.
- Patchright and a persistent browser profile for preserving hCaptcha
  clearance were never introduced, and as of 2026-12-18 Patchright is fully
  removed from the project: Playwright is now the exclusive browser automation
  engine. Dependencies and the ephemeral Playwright context architecture remain
  unchanged under the no-stealth restriction.
- The Copy to Share core/CLI workflow and configured team-share path were
  removed at the user's request. Downloaded briefs remain in local output.
- The layout lock keeps the existing Hit-List toolbar at six buttons.
- `README.md` now documents local cached-month loading and the requirement to
  select at least one document row before Start Scan.

## Recent development history

- **2026-12-16 — Cached-month Start Scan selection:** `_selected_handdowns()`
  now reconstructs selected `HandDown` records from saved month state when the
  in-memory document list is empty or lacks a selected filename. Invalid cached
  metadata is surfaced instead of silently omitting the row. Added tests for
  single/multiple cached rows, selection from date/type/document columns,
  mixed in-memory/cache records, Start Scan enablement, and the worker handoff.
  Updated README and continuity docs. Existing recon confirms only the
  CaseSearch input/submit controls; `caption`, `document_link`, and `result_link`
  remain `UNVERIFIED`. No engine change was made at that point; Patchright was fully
  removed later, on 2026-12-18, so Playwright is now the exclusive engine.
  Files:
  `bpm_court_autoscan/gui/collect_tab.py`,
  `tests/test_collect_tab_month_selection.py`, `README.md`,
  `PROJECT_STATUS.md`, `PROJECT_CONTEXT.md`, `NEXT_CHAT_PROMPT.md`.
  Validation: targeted month-selection tests 16 passed; full suite 131 passed;
  compileall passed. No live NYSCEF recon was run.

- **2026-12-16 — NYSCEF hCaptcha fail-closed handling:** Removed hCaptcha
  response-field inspection and the automatic return navigation after manual
  verification. NYSCEF search now accepts only visible configured form/result
  state, makes at most one manual-verification handoff per docket, and stops
  with `HumanVerificationRequired` if the challenge recurs or clears without a
  confirmed post-submit result. The recon tool warns against repeated attempts
  and stops without result capture if hCaptcha remains visible. Removed
  `ignore_default_args` settings that suppressed Playwright's automation
  indicator from the adapter, GUI worker recon, and recon script; no
  anti-detection workaround or remote-debugging session was used. Updated the
  NY workflow guide and README. Files: `bpm_court_autoscan/ny_ad2.py`,
  `bpm_court_autoscan/gui/worker.py`,
  `bpm_court_autoscan/gui/ny_workflow_guide.py`, `tools/recon_ny.py`,
  `tests/test_ny_ad2_adapter.py`, `README.md`, `PROJECT_STATUS.md`,
  `PROJECT_CONTEXT.md`, and `NEXT_CHAT_PROMPT.md`. Validation:
  `python -m pytest -q` → 128 passed; `python -m compileall -q
  bpm_court_autoscan tools tests` → passed. Tests are simulated/offline;
  no live NYSCEF recon or browser interaction was performed.
- **2026-12-16 — Start Scan selection gating:** Disabled Start Scan until a
  selected month and valid input are present. Normal mode requires selected
  document rows; manual test mode requires at least one valid docket. Added
  tests for startup, selection, busy-state restoration, and manual-list loading.
  Final full suite: 120 passed; compile check passed.
- **2026-12-16 — CollectTab responsive layout and progress dashboard:** Adjusted
  compact Hit-List/dashboard labels to avoid clipping, restored the icon-only
  expand-log affordance, and added offscreen responsive geometry and live
  dashboard-update tests. Final full suite: 118 passed; compile check passed.
  Physical-screen and live-site behavior were not tested.
- **2026-12-16 — Project continuity handoff:** Created this context document and
  `NEXT_CHAT_PROMPT.md`, and updated `PROJECT_STATUS.md`. Documentation was
  checked against source, config, README, spec, and test inventory. No tests
  were run because this was documentation-only.
- **2026-12-16 — Connect browser lifecycle:** Added
  `gui/ConnectBrowserWorker` behavior in `gui/worker.py`; updated Connect state
  and shutdown in `gui/main_window.py`; added `tests/test_gui_connect.py` and
  extended `tests/test_gui_smoke.py`. Full suite: 90 passed; package compile
  passed. Live browser/site behavior was not verified.
- **2026-12-16 — Browser launch and docket scan corrections:** Historical status
  records supported launch-argument handling in `ny_ad2.py`,
  `tools/recon_ny.py`, and `gui/worker.py`, plus per-entry extraction/deduping
  in `motion_list.py` and `collect.py`. The recorded test run was 87 passed;
  compile check passed.
- **2026-12-16 — Copy to Share:** Historical status records the `share.py`,
  `store.py`, `collect.py`, `cli.py`, config, workflow-guide, and focused test
  changes. The recorded full suite was 87 passed; compile check passed.
- **2026-12-16 — Selection-only scanning:** Historical status records changes
  to `gui/collect_tab.py`, `collect.py`, and `gui/ny_workflow_guide.py`, ensuring
  the GUI scans selected document rows only. See `PROJECT_STATUS.md` for the
  preserved chronological details and validation records.

## Development restrictions and sources of truth

1. Read `AGENTS.md`, `CLAUDE.md`, the newest entry and Current handoff in
   `PROJECT_STATUS.md`, and the relevant requirements in
   `BPM_COURT_AUTOSCAN_RECREATION_PROMPT_v3.md` before behavior changes. Read
   `README.md` for setup or user-workflow changes.
2. Keep changes surgical; preserve the existing PySide6/Playwright architecture
   and GUI layout. Do not redesign, add unrelated features, or duplicate existing
   functionality.
3. No network activity or browser launch on app startup or on court selection.
   Connect is an explicit user action.
4. Selectors belong in `config/ny_ad2.yaml`. An `UNVERIFIED` selector blocks
   that stage; never invent URLs, selectors, or page structure.
5. Never bypass CAPTCHA/security challenges. Allow manual verification in the
   visible browser. No stealth plugins, fingerprint changes, or unsupported
   launch flags.
6. Never rename downloaded briefs or overwrite files. Use the server filename;
   collisions must be logged. Preserve later-check recording for failure
   statuses.
7. Respect selected-document-only GUI scanning, worker-thread UI responsiveness,
   lazy imports in pure modules, and separate collection-only scope.
8. Changes to scraping, matching, URLs, download behavior, or NY SOPs require a
   corresponding update to `gui/ny_workflow_guide.py`.
9. Run relevant tests and report exact results. Never claim live-site behavior
   based only on mocks/unit tests.
10. **Never execute Git commands** (including status, diff, add, commit, push,
    pull, checkout, reset, or stash).

## Current development state

- **Latest completed task:** fixed Start Scan to resolve selected cached-month
  rows from saved state when the in-memory document list is empty or lacks a
  selected filename, then pass those `HandDown` records to the scan worker.
- **Previous documentation task:** created `PROJECT_CONTEXT.md` and
  `NEXT_CHAT_PROMPT.md` and updated `PROJECT_STATUS.md`.
- **Latest application/code task:** fixed Connect's premature browser closure
  by adding `ConnectBrowserWorker`, retaining it on `MainWindow`, keeping the
  Connected button actionable for disconnect, and cleaning up on disconnect,
  manual browser closure, navigation failure, and app exit.
- **Latest verified code state:** `python -m pytest -q` → 131 passed;
  `python -m compileall -q bpm_court_autoscan tools tests` → passed
  (2026-12-16). The suite uses fake browser/page objects and offscreen Qt; it
  does not verify live NYSCEF behavior or physical-screen rendering.
- **Most recently changed files:** `bpm_court_autoscan/gui/collect_tab.py`,
  `tests/test_collect_tab_month_selection.py`, `README.md`,
  `PROJECT_STATUS.md`, `PROJECT_CONTEXT.md`, and `NEXT_CHAT_PROMPT.md`.
- **Current development activity:** no changes in progress. Cached-month row
  selection is implemented and covered by offline GUI tests. Playwright is the
  exclusive browser automation engine; Patchright was fully removed on
  2026-12-18 and no persistent browser profile was introduced.
- **Live-site state:** no live NYSCEF search or hCaptcha recon was performed.
  Saved recon artifacts support only the CaseSearch input/submit controls;
  result, caption, and document selectors remain `UNVERIFIED`.
- **Pending approval:** none recorded. The next development task is supplied by
  the user in the next conversation; do not assume one.
- **Recommended next step:** for a future code task, first verify the requested
  behavior against current source and the authoritative spec. When live-site
  verification is available, follow `docs/LIVE_SITE_VERIFICATION_PROCEDURE.md`
  and record actual evidence without bypassing site security.
