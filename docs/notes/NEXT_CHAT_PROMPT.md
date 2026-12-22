# Next-Chat Development Handoff

Copy the starter prompt below into a new conversation, then provide the new
development task separately.

## Current project facts

- BPM Court AutoScan is a Windows/Python/PySide6 desktop and CLI application for
  collecting NY Appellate Division, Second Department court briefs. It is
  collection-only; document processing/redaction is a separate tool.
- The latest code task fixed cached-month Start Scan selection:
  `_selected_handdowns()` now reconstructs selected `HandDown` objects from
  saved month state when `_documents` is empty or misses a selected filename,
  and `start_scan()` passes them to `make_scan_worker()`. Tests cover single
  and multiple cached rows, cell-origin selections from date/type/document,
  mixed in-memory/cache sources, and the worker handoff.
- Latest validation: `python -m pytest -q` → 131 passed;
  `python -m compileall -q bpm_court_autoscan tools tests` → passed
  (2026-12-16). The targeted month-selection suite had 16 passed. GUI tests are
  offscreen; no live NYSCEF scan or physical-screen check was performed.
- The prior hCaptcha fix removed response-field inspection and automatic
  re-navigation/resubmission; it stops after a recurring/unresolved challenge
  but does not make NYSCEF accept automation or bypass its verification.
- The preceding GUI task corrected responsive CollectTab layout: the document
  table expands above fixed Step 3/scan controls, legacy progress widgets remain
  unparented compatibility attributes, and the separate Scan Progress dashboard
  continues to update. Start Scan requires a month and valid scan input.
- At startup, cached month JSON files populate an unselected month dropdown.
  Connect performs background retrieval; selecting a month reads local state
  only and does not launch a browser or make a network request.
- `PROJECT_CONTEXT.md` and this handoff were created in an earlier continuity
  task and should be kept current after future work.
- The GUI and CLI share `bpm_court_autoscan/collect.py`. NY site automation is
  implemented in `bpm_court_autoscan/ny_ad2.py`; the GUI uses QThread workers in
  `bpm_court_autoscan/gui/worker.py`.
- Configuration and selectors are in `config/ny_ad2.yaml`. State is JSON and
  operational logs/later-check records are CSV; there is no database.
- The earlier Connect lifecycle fix makes Connect open the
  configured NY AD2 handdowns URL visibly, retains a `ConnectBrowserWorker` on
  the MainWindow, and keeps its browser alive until disconnect, manual page
  closure, app exit, or failure. The button displays Connected and its tooltip
  indicates click-to-disconnect.
- Latest full-suite checks: 128 tests passed and
  `python -m compileall -q bpm_court_autoscan tools tests` passed on 2026-12-16.
- These tests use mocks/fakes for Connect. Live NY AD2 navigation, visual
  browser persistence, and manual interaction have not been verified.
- No live NYSCEF hCaptcha recon was performed for the latest task. The reported
  live rejection loop remains unverified. No remote-debugging profile was
  launched, and no existing browser was closed.
- Saved `recon/nyscef_search.html` and its elements JSON support only the
  CaseSearch input/submit controls. Config selectors `caption`, `document_link`,
  and `result_link` remain `UNVERIFIED`; there is no saved results/case page.
  Manual hCaptcha/Cloudflare handling is required; bypass is prohibited.
- Patchright and a persistent profile intended to retain hCaptcha clearance
  were not implemented, and Patchright is now fully removed: Playwright is the
  exclusive browser automation engine (no dependencies, engine selection, or
  fallback for Patchright remain). No persistent browser profile was introduced.
- `README.md` now documents cached local month selection and that at least one
  document row must be selected before Start Scan.

## Before changing code

1. Read `PROJECT_CONTEXT.md` first, then inspect the actual source for the new
   task. Treat the source as truth if documentation is stale or conflicting.
2. Read root `AGENTS.md`, `CLAUDE.md`, the newest entry and Current handoff in
   `PROJECT_STATUS.md`, and relevant parts of
   `BPM_COURT_AUTOSCAN_RECREATION_PROMPT_v3.md`. Read `README.md` if setup or
   user workflow is involved.
3. Identify the requested task's exact modules and current call path. Preserve
   the existing architecture, locked GUI, verified behavior, and user changes.
4. Make the smallest appropriate change. Ask only if a required behavior or
   decision cannot be resolved from the task and project sources.
5. Run targeted tests, then broader checks as warranted. Record exact commands
   and results. Distinguish mocks/unit tests from live-site verification.
6. Update `PROJECT_CONTEXT.md`, `NEXT_CHAT_PROMPT.md`, and
   `PROJECT_STATUS.md` after the task. Do not claim unverified behavior.

## Permanent restrictions

- Never execute Git commands or alter Git history.
- Do not redesign the existing GUI or add unrelated application features.
- Do not guess URLs, selectors, or page structure. Keep unverified selectors
  blocked until recon confirms them.
- Do not bypass CAPTCHA or website security restrictions; no stealth,
  fingerprint manipulation, unsupported flags, or browser switching to evade
  restrictions. Keep manual verification possible in the visible browser.
- No network request or browser launch on app startup or court selection;
  Connect is user-triggered.
- Preserve the collection-only scope, selected-document Start Scan behavior,
  QThread-based browser/file work, no-rename/no-overwrite rules, and later-check
  recording.
- `BPM_COURT_AUTOSCAN_RECREATION_PROMPT_v3.md` is the authoritative behavior
  spec and is intended as the prompt for recreating this application in a
  separate project. Update the NY workflow guide when scraping, matching, URL,
  download behavior, or NY SOPs change.
- Never report a mocked test as live-site verification.

## Reusable new-chat starter prompt

> Continue development of my existing BPM Court AutoScan project.
>
> First, read the project's PROJECT_CONTEXT.md and inspect the actual source code
> relevant to my requested task.
>
> Use the project files as the source of truth. Verify the current implementation
> instead of assuming previous AI descriptions are accurate.
>
> Preserve the existing architecture, GUI, functionality, and permanent
> development restrictions.
>
> Do not duplicate existing features or make unrelated modifications.
>
> My new development task will be provided separately after you understand the
> project context.
>
> Before changing code, identify the relevant files and explain the proposed
> scope of changes.
>
> After completing the approved task, test the changes and update
> PROJECT_CONTEXT.md and NEXT_CHAT_PROMPT.md so I can continue development in
> another new conversation.
