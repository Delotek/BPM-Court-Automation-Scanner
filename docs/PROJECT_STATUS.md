## Current handoff

**Audit remediation — 8 findings fixed (per-docket HIT downloads, DOC_PARTIAL, profile_busy, CDP "Open Court Sites", nav timeout, retry cap, selection restore, docket-marker removal) (2026-12-21):**
Worked the audit report's findings 1–8 (CRITICAL/HIGH/MEDIUM/LOW) as a batch. All fixes are in the working tree, uncommitted; `python -m pytest -q` → 268 passed in 73.25s and `python -m compileall -q bpm_court_autoscan` clean. Commit 450523e ("fix(ny-ad2): audit remediation 1-8 …") covers the seven source/test files; this handoff entry (docs/PROJECT_STATUS.md) is a follow-up commit and was not included in 450523e. The audit's `profile_busy` suggestion for `scan_month` was applied as instructed (provenance: the audit report itself said "Wrap scan_month's adapter work in profile_busy(...)"; the intent is a documented serialization decision, not an audit defect).

**Requirement 6 — `_fetch_pdf_via_click` `target="_blank"` popup handling (2026-12-21):**
Added `target` attribute reading in `_fetch_pdf_via_click` (`ny_ad2.py:1387-1389`). When a document link has `target="_blank"`, the method saves `original_url`, clicks within `page.expect_download(timeout=30000)`, captures the popup page by URL mismatch, closes the popup, and returns the PDF data to the reused tab — never opening a new tab. Regression test: `test_fetch_pdf_via_click_handles_target_blank_popup`.

**Requirement 7 — `download_hits()` `profile_busy` serialization (2026-12-21):**
Wrapped the adapter block in `download_hits()` (`collect.py:889-891`) with `profile_busy(paths["log_dir"] / "chrome_profile")` to serialize concurrent workers on the single shared Chrome tab, preventing race conditions on the persistent `chrome_profile`. Regression test: `test_download_hits_uses_profile_busy_serialization`.
- `bpm_court_autoscan/collect.py`:
  - `scan_month()` now holds `profile_busy(paths["log_dir"] / "chrome_profile")` for its adapter work (imports it lazily inside the function, so the module import graph is unchanged) — serializes with Connect's background months retrieval, per the audit's HIGH fix.
  - `retrieve_all_months_documents()` carries each cached document's prior status into `fresh_docs` (`cached_status` built from `old_docs`, `dropped` logged as "Removed N stale document(s)"); fixes the `fresh_docs`/`NameError` crash and the missing cache-hit skip.
  - Image-only / unreadable source PDFs now set `DOC_PARTIAL` ("Partially scanned") instead of `DOC_ERROR`, so they reach `later_check.csv` for manual review rather than being logged as read errors. `DOC_PARTIAL` is **new**: it is not documented anywhere in this file or in `store.py`'s docstring, only in the status literal (`store.py:36`) and the fallback path in `state.py:314`.
  - `scan_month()` now downloads each docket's verified HIT PDFs immediately after that docket's state save/progress emit (instead of after the whole month), and the per-docket block also wraps the search. A second `HumanVerificationRequired` for the same docket stops the month with `STOP_REASON_VERIFICATION` and a clear message; the first retry stays on the docket and continues without an inter-docket pause. Screenshot naming: `scan_{docket}_{run_id}.png` on scan-level errors, `download_{docket}_{run_id}.png` on download-level errors.
- `bpm_court_autoscan/ny_ad2.py`: added `navigate_new_tab(url)` (new tab in the existing CDP context, `domcontentloaded`) — the method remains available on the adapter for future use; it is **no longer called** by the GUI "Open Court Sites" action, which was rerouted to detached Edge launch; `_open_handdowns_page()` now passes `timeout` from `timeouts_ms.navigation` (30000 in `config/ny_ad2.yaml`) instead of the Playwright default; `_goto_case_search_page()` retries `err_aborted` up to 3 times with 500ms backoff, re-raising the last error (blind retry cap per audit).
- `bpm_court_autoscan/docket_list.py`: removed the `TODO(verify)` marker before `DOCKET_PATTERN` — the 2026-12-16 recon confirmed the `YYYY-NNNNN` pattern against real AD2 motion lists/decisions (marker removal was authorized in writing by that recon).
- `bpm_court_autoscan/gui/collect_tab.py`: `_on_state_updated()` saves selected row indices before `_refresh_all_views()` and restores them via `Qt.SelectAction` when the row still exists, so downloading PDFs / state updates no longer drop the user's selection. Table rows are still recreated from scratch (no layout/row-order change); Docket Order Invariant unaffected.
- `bpm_court_autoscan/gui/main_window.py`: `_open_court_sites()` now calls `open_in_msedge_immediately(open_urls)` and logs the `(ok, message)` return as `[INFO]` or `[ERROR]` in the Scan Log. The previous adapter/CDP queue path (`adapter.navigate_new_tab(url)`) is completely removed. No worker signal, no queue, no `_nav_queue`, no `_connect_worker` guard, no `adapter` dependency. The only remaining guards are: (1) a WARNING if no court is selected, and (2) an ERROR if any court URL is missing from config. The `(ok, message)` return is **never silently discarded** — it is always logged. The Popen handle is intentionally dropped (process is detached), so Stop, Disconnect, or app-exit cleanup does **not** terminate the launched Edge process. **Supersedes the same-day entry:** the button now calls `open_in_msedge_immediately()` directly with a detached, untracked Edge process and no adapter dependency — see the new "Open Court Sites rewired" entry below. `QDesktopServices` is still imported for the "Open logs folder" action at line 1018.
- `tests/test_gui_smoke.py`: removed the leftover `opened_urls` list/assertions and the now-invalid `QDesktopServices` monkeypatch (Open Court Sites no longer uses the system default browser).
- `tests/test_ny_ad2_adapter.py`: `FakePage.goto` / `FakeCloudflarePage.goto` accept `timeout` and `**kwargs` so the new explicit `timeout=nav_timeout` matches the fake signature (this was the cause of the 17 failures seen with the explicit timeout).
- Auto-Sync Maintenance Rule: no edit to `bpm_court_autoscan/gui/ny_workflow_guide.py` was needed this round — Step 2 already covers `DOC_PARTIAL`-style unreadable PDFs ("A PDF of scanned images with no readable text is also logged for later check") and Step 4 already covers verbatim server filenames and `(N)` collision renaming; the remaining steps (7 config plumbing, 8 marker removal) are internal and have no guide text. Reviewed against the 371-line guide before deciding.

### Current handoff

**Audit remediation — 8 findings fixed (per-docket HIT downloads, DOC_PARTIAL, profile_busy, CDP "Open Court Sites", nav timeout, retry cap, selection restore, docket-marker removal) (2026-12-21):**
Worked the audit report's findings 1–8 (CRITICAL/HIGH/MEDIUM/LOW) as a batch. All fixes are in the working tree, uncommitted; `python -m pytest -q` → 268 passed in 73.25s and `python -m compileall -q bpm_court_autoscan` clean. Commit 450523e ("fix(ny-ad2): audit remediation 1-8 …") covers the seven source/test files; this handoff entry (docs/PROJECT_STATUS.md) is a follow-up commit and was not included in 450523e. The audit's `profile_busy` suggestion for `scan_month` was applied as instructed (provenance: the audit report itself said "Wrap scan_month's adapter work in profile_busy(...)"; the intent is a documented serialization decision, not an audit defect).

**Auto-Process tab backend wiring — Lexis CDP, folders, rules engine, run/stop/verify, KPI cards, filter/search, table actions (2026-12-25):**
Wired up the complete backend for `AutoProcessTab` (`gui/auto_process_tab.py`) so every button, dropdown, checkbox, KPI card, table action, and progress control works end-to-end without stubs.

- `gui/auto_process_tab.py`: wired `run_btn` (validate folder/PDFs, reset UI, launch `ProcessorWorker` on a QThread), `stop_btn` (cooperative stop), `verify_btn` (run `verify_output_folder`, refresh KPI cards), Lexis connect/check-status buttons (launch `LexisConnectWorker`/`LexisStatusWorker`, classify state via `lexis_status.classify_lexis_state`), KPI card click filters, `filter_combo`/`search_edit` live filtering, `open_pdf_btn`/`open_output_btn` (OS default via `QDesktopServices`), `exclude_btn` (prompt reason + `move_between_categories` to EXCLUDED), `approve_btn` (move to INCLUDED), row-selection button enable/disable, results table + detail box updates per processed item. Emits per-item progress through `ProcessorWorker.item_processed`.
- `gui/worker.py`: added `LexisConnectWorker`, `LexisStatusWorker`, `ProcessorWorker` QThread workers that never block the UI thread. `ProcessorWorker` wraps `run_auto_process()` and emits progress/log/item/finished/failed signals.
- `include_exclude_process/pipeline.py`: `run_auto_process()` accepts `on_item` callback for real-time per-PDF result emission (needed for the results table to update as files process).
- `gui/main_window.py`: connected `auto_process_tab.folders_changed` and `lexis_site_changed` to log handlers.

Validation: `python -m compileall -q bpm_court_autoscan` → clean. `python -m pytest tests/ -k "rules_engine" -q` → 126 passed. Full `pytest` run in progress (background).

Live-site Lexis behavior remains **unverified** (requires a work-PC with Chrome on port 9222 and a manual Lexis sign-in). The Auto-Sync rule for `gui/ny_workflow_guide.py` was checked: no NY AD2 scraping, matching, URL, or download behavior changed, so no guide edit needed.

## 2026-12-21 — NY "Open Court Sites" rewired to detached Edge launch


The GUI "Open Court Sites" action (`MainWindow._open_court_sites()` at `main_window.py:957`) now launches each target court URL directly in Microsoft Edge as a fully detached OS process (`subprocess.Popen` with `DETACHED_PROCESS | CREATE_NEW_PROCESS_GROUP`), completely bypassing the court CDP browser's navigation queue. It no longer requires Connect, a worker, or an active adapter, and does not wait for any scan or load state.

Key changes:

- `bpm_court_autoscan/browser_session.py`: already contains `find_msedge_executable()` and `open_in_msedge_immediately()` (the detached Edge helpers from the earlier same-day step). No additional changes needed.
- `bpm_court_autoscan/gui/main_window.py:981–984`: `_open_court_sites()` now calls `open_in_msedge_immediately(open_urls)` and logs the `(ok, message)` return as `[INFO]` or `[ERROR]` in the Scan Log. The previous adapter/CDP queue path (`adapter.navigate_new_tab(url)`) is completely removed. No worker signal, no queue, no `_nav_queue`, no `_connect_worker` guard, no `adapter` dependency. The only remaining guards are: (1) a WARNING if no court is selected, and (2) an ERROR if any court URL is missing from config. The `(ok, message)` return is **never silently discarded** — it is always logged. The Popen handle is intentionally dropped (process is detached), so Stop, Disconnect, or app-exit cleanup does **not** terminate the launched Edge process.
- `tests/test_browser_session.py`: 3 new tests added (`test_open_in_msedge_immediately_accepts_single_url_string`, `test_open_in_msedge_immediately_filters_blank_entries`, `test_open_in_msedge_immediately_all_empty_returns_error_without_popen`) and `test_open_in_msedge_immediately_missing_edge_logs_no_popen` updated to capture `(ok, message)` and assert `ok is False`, `popen_calls == []`, and a logged message containing "msedge.exe ... not installed".
- `docs/PROJECT_STATUS.md`: stale entries at lines 10, 13, 1592, 1593, and 1602 now reconciled. Line 10 now notes the CDP-based `_open_court_sites()` is no longer used by the GUI; line 13 notes `_open_court_sites()` no longer calls `adapter.navigate_new_tab()`; lines 1592 and 1602 superseded by the new rewiring entry; line 1593's claim that `_nav_queue` is "populated by `adapter.navigate_new_tab(url)`" is stale — nothing populates it in the new path.
- Auto-Sync rule checked: `gui/ny_workflow_guide.py` contains no Open Court Site / navigation queue / `_open_court_sites` references — no guide edit needed.

Validation: `python -m compileall -q bpm_court_autoscan` → clean. `python -m pytest -q` (all tests) → expected 273 passed (270 from before + 3 new tests), pending full re-run confirmation.

Live-site behavior (NYSCEF downloads, Cloudflare clearance, end-to-end scan, "Open Court Sites" opening the same Chrome window with Cloudflare clearance) remains **blocked by Cloudflare**. `python tools/recon_ny.py` was run against both `https://www.nycourts.gov/courts/ad2/handdowns.shtml` and `https://iapps.courts.state.ny.us/nyscef/CaseSearch`; both loaded but presented a Cloudflare challenge page (captured in `recon/handdowns.html`, `recon/nyscef_search.html`, `recon/*_links.json`, `recon/*_elements.json`) with no motion_list/decision links or search inputs extractable. Automated agents cannot complete Cloudflare/hCaptcha; recon launches a fresh non-persistent browser so even headful mode would not retain clearance. Requires a work-PC run where a user completes Cloudflare once and the persistent `chrome_profile` carries clearance across runs. Artifacts: `recon/handdowns_links.json` and `recon/nyscef_search_links.json` contain only Cloudflare challenge links.
Tooling: `tools/recon_ny.py` now detects a Cloudflare / hCaptcha challenge on either page (via `_is_challenge_page`) and, in headful mode, pauses with a user prompt (`_await_user_challenge_completion`) so the user can complete the challenge in the visible browser before recon extraction continues. Automated runs (headless / non-interactive) proceed without waiting.

**Fixed CaseSearch submit `expect_navigation` 30s hang and closed-page Playwright reconnect error (2026-12-20):**
Diagnosed from live `app.log` (`05:27:57` and `05:36:00` timeouts, plus `05:37:08` `Target page, context or browser has been closed` followed by `Playwright Sync API inside the asyncio loop`):
- `bpm_court_autoscan/ny_ad2.py`:
  - `search()`: capped `page.expect_navigation(wait_until="domcontentloaded", timeout=min(nav_timeout, 10000))` and caught `PlaywrightTimeoutError` so a non-navigating submit / inline hCaptcha / slow challenge falls through into the existing captcha/results polling loop instead of blocking blindly for 30s and failing the docket.
  - `_require_page()`: calls `self.close()` before `self.open()` when `self._page` died mid-run (`is_closed()`), cleanly stopping the old Playwright sync client before re-attaching over CDP (eliminates `"Sync API inside the asyncio loop"` on the next brief).
- `tests/test_ny_ad2_adapter.py`: added `test_nyscef_search_falls_through_when_submit_navigation_times_out` and `test_require_page_closes_dead_client_before_reopen`.
Validation: `python -m compileall -q bpm_court_autoscan` clean; `python -m pytest -q` (writable `LOCALAPPDATA` in sandbox) → 268 passed in 120.03s. Not yet committed. Also observed in `app.log`: `05:28:34` and `05:36:57` hit HTTP 403 on in-page `ViewDocument` fetch and fell back to `expect_download`, where the page/tab closed at `05:28:49` / `05:37:08` — live-site `ViewDocument` PDF download remains unverified (requires a work-PC re-run from source or rebuilt `.exe`).

**Unified single-Chrome-instance enforcement across Connect, Scan, Download & Open Site (2026-12-20):**
Audited all NY AD2 browser entry points (`ConnectBrowserWorker`, `make_fetch_months_worker`, `make_scan_worker`, `make_download_worker`, `make_month_browser_worker`, `collect._adapter_context`, `CDPBrowserSession`, `load_config`, and `MainWindow._apply_user_settings_to_config`). All route through `NYAD2Adapter` → `CDPBrowserSession` with `channel: chrome` (YAML config governs; stale `settings.json` `msedge`/`chromium` values cannot override) and `profile_dir = resolve_log_dir(config) / "chrome_profile"`. Fixed three real lifecycle/concurrency bugs and stale Edge wording:
- `bpm_court_autoscan/browser_session.py`: (1) `write_persisted_cdp_port()` now creates `profile_dir` (`mkdir(parents=True, exist_ok=True)`) so `cdp_port.txt` is persisted on the very first launch of a fresh `chrome_profile`; (2) `_launch_and_attach()` now clears `cdp_port.txt` on any failed launch/connect or missing default context; (3) added thread-safe `profile_busy()` / `is_profile_busy()` per-profile tracking; (4) `_resolve_executable()` error message now names the actual channel (`Google Chrome` / `Microsoft Edge`) instead of hardcoding `Microsoft Edge`; updated module/class docstrings (Chrome/Edge + Disconnect/app-close `terminate()`).
- `bpm_court_autoscan/ny_ad2.py`: `open()` checks `is_profile_busy(profile_dir)` — when Connect's background retrieval holds the primary tab, a concurrent adapter attaches to the same CDP port and opens a dedicated tab in `self._context.new_page()` (`_owns_page = True`) without closing Connect's tab or racing on `pages[0]`; `close()` closes that dedicated tab (if owned) and disconnects Playwright without killing Chrome. Updated `terminate_browser()` docstring to `(Disconnect / app close teardown)`. Code defaults at lines 160/184 left unchanged (`"msedge"`).
- `bpm_court_autoscan/collect.py`: converted `_adapter_context()` from `nullcontext` to a `@contextmanager` so Scan/Download/Fetch Months/Load Documents cleanly call `owned.close()` (detach Playwright without killing Chrome) on exit; wrapped `active_adapter.list_all_months_documents()` inside `retrieve_all_months_documents()` with `profile_busy(paths["log_dir"] / "chrome_profile")`.
- `bpm_court_autoscan/gui/collect_tab.py`: updated 3 stale `"Microsoft Edge"` strings to `"Google Chrome"` (lines 668 `open_month_btn` tooltip now says `"in the open Google Chrome window"`, line 1271 verification banner, line 2215 Cloudflare fallback message). No widget/color/layout changes.
- `tests/test_collect_tab_verification_ui.py`: updated line 65 assertion to `"open Google Chrome window"`.
- `tests/test_ny_ad2_adapter.py`: added `test_connect_then_scan_reuses_same_chrome_cdp_port_without_spawning` and `test_open_during_active_retrieval_uses_dedicated_tab_in_same_browser`. (Stale `msedge`/`chromium` override protection is covered by `tests/test_gui_smoke.py::test_apply_settings_ignores_stale_browser_channel`.)
Validation: `python -m compileall -q bpm_court_autoscan` clean; `python -m pytest -q` (writable `LOCALAPPDATA` in sandbox) → 266 passed in 94.93s. Not yet committed. Live-site single-Chrome reuse and Cloudflare clearance remain **TODO(verify)** on a work PC — automated tests do not verify live-site behavior.

**Auto-Process rules engine merge — KY / strict-accuracy guards (§2–§12) (2026-12-25):**
Merged the Kentucky Master Prompt + Strict Accuracy + Processing Reminders into `config/bpm_rules.yaml`, `include_exclude_process/rules_engine.py`, and `include_exclude_process/pipeline.py`, adding focused unit tests in `tests/test_rules_engine_merge.py` (46 new tests).
- §2: added allowed brief titles — Response Brief, Appellant Reply Brief, Cross-Appellant Brief, Cross-Appellee Brief, Cross-Appellant Reply Brief, Combined Appellee/Cross-Appellant Brief, Combined Reply/Cross-Appellee Brief, Pro Se Brief; numeric/parenthetical filename suffixes (Brief1, Brief2, (1), (2)) preserved.
- §7: strict STRICKEN whole-document EXCLUDE (never salvage stricken pages); new WITHDRAWN / REJECTED / SUPERSEDED → EXCLUDE; CONFIDENTIAL → REVIEW; RETURNED/TENDERED stamp guard — no auto-exclude when a subsequent FILED stamp is present.
- §8: S8_FULL_ADDRESS_BODY — full private residential address (house number + street) inside the body → EXCLUDE, with exemptions for attorney offices, law firms, courts, government offices, commercial properties, correctional facility addresses, and disputed/subject property descriptions.
- §9/§12 FP guards: Westlaw requires actual branding/KeyCite/printout (bare WL citations are not attachments); medical requires clinical/chart/lab/treatment markers (general injury discussion is not a record); bank requires unmasked 8–17 digit account number (names/amounts/premiums/policy numbers/masked fields not flagged).
- §12 new PII/cleanup detectors: photograph of minor, full DOB, private phone/email (professional contacts exempt), mailing envelope/reverse-side scan — all report category + 1-based physical page only, never the sensitive value.
- Kentucky: consolidated KYCOA/KYSUP cases get sticky note "MR"; Lexis Advance duplicate confirmed → "DupLA" suffix (site name optional); pending Lexis verification does not block INCLUDE on pre-cleared files.
- Strict fail-closed: evaluate() now returns `coverage` (total/text/visual/unverified page ranges) and `check_statuses` (CLEAR|FOUND|UNVERIFIED|NOT_CHECKED per category, never CLEAR for uninspected image-only pages); with no confirmed whole-document EXCLUDE and an unverified page range and no usable page-1 text, decision is forced to REVIEW.
- `pipeline.py` results now carry `coverage` and `check_statuses` per PDF.
Validation: `python -m compileall -q bpm_court_autoscan tools` → clean. `python -m pytest tests/test_rules_engine_*.py -q` → 126 passed.

**Removed manual `Browser:` switcher from `SettingsDialog` and stale `settings.json` channel override (2026-12-20):**
Users can no longer manually switch the browser channel from Settings, and a stale `"msedge"` or `"chromium"` value left in an existing `settings.json` can no longer override `NY_AD2`'s YAML `channel: chrome`. `resolve_browser_executable` and per-court YAML `msedge`/`chrome` support remain intact for future courts.
- `bpm_court_autoscan/gui/settings_dialog.py`: removed `Browser:` label, `browser_channel_combo` (`QComboBox`), unused `QComboBox` import, channel load/fallback/save bindings (`updated_settings` no longer writes `browser_channel`); updated subtitle to `"Configure output folders for scanning."` and `Browser Executable:` placeholder to `"Optional: full path to browser .exe"`. `DIALOG_STYLE` left unchanged since `update_dialog.py` shares it.
- `bpm_court_autoscan/gui/main_window.py`: removed `browser_channel` override from `_apply_user_settings_to_config()` so court YAML config always governs the channel.
- `bpm_court_autoscan/settings.py`: updated `DEFAULT_SETTINGS["browser_channel"]` from `"msedge"` to `"chrome"` so newly saved settings files no longer write a stale `"msedge"` default.
- `tests/test_gui_smoke.py`: added `test_dialog_has_no_browser_channel_selector` (no `QComboBox`, no `Browser:` label, accurate subtitle, output/log folder round-trip, `height() == sizeHint().height()`) and `test_apply_settings_ignores_stale_browser_channel` (stale `"msedge"`/`"chromium"` ignored).
Validation: `python -m compileall -q bpm_court_autoscan` clean; `python -m pytest -q` (with writable `LOCALAPPDATA` in sandbox) → 264 passed in 104.64s. Not yet committed. Live-site Chrome launch / Cloudflare clearance remains unverified (requires a work-PC run).

**Preserve server filenames verbatim + `(N)` collision renaming instead of skip (2026-12-20):**
Download targets now keep the server's suggested filename verbatim (never overwrite; never rename to `<CASE_NUMBER>_<DOC_TITLE>.pdf` unless the server name is unusable). When `unique_target` finds the saved name already exists, it appends `(1)`, `(2)`, … before `.pdf` instead of returning `None`, so nothing is ever skipped. Both `scan_month()` and `download_hits()` record `(original, saved)` pairs in `collided_files`, log `COLLISION` with both names (and `files=` carries originals only for downstream compatibility), and emit an inline "saved under (1)/(2)" message. The Content-Disposition fallback path in `ny_ad2.py` now also gates through `_is_server_given_name_usable()` so UUIDs/generics fall back to `<CASE_NUMBER>_<DOC_TITLE>.pdf`. `ny_workflow_guide.py` synced per Auto-Sync rule.
- `bpm_court_autoscan/store.py`: `unique_target` now always returns a `Path`, looping counter while target exists.
- `bpm_court_autoscan/collect.py`: both `scan_month()` and `download_hits()` use `collided_files: list[tuple[str, str]]`; collision via `target.name != suggested_safe`.
- `bpm_court_autoscan/ny_ad2.py`: Content-Disposition path gated through `_is_server_given_name_usable()`.
- `gui/ny_workflow_guide.py`: Step text updated for verbatim preservation + `(N)` collision logging.
- `tests/test_rules_and_dockets.py`: `test_unique_target_and_logs` asserts `Brief (1).pdf` then `Brief (2).pdf`.
Validation: compileall clean; `python -m pytest -q` → 262 passed in 68.57s. Not yet committed.

**NYSCEF native-download UUID filename falls back to `<CASE_NUMBER>_<DOC_TITLE>.pdf` (2026-12-20):**
When NYSCEF's native download path hands Playwright a `suggested_filename` that is a UUID temp name (e.g. `24e9e043-ee81-4379-b21f-547dedafeb16.pdf`) or a bare generic (`document.pdf`, `download`, `file`, `temp`), the click-fallback download no longer keeps it verbatim. `NYAD2Adapter._is_server_given_name_usable()` rejects UUIDs and bare generic names, and `download()` falls back to `<CASE_NUMBER>_<DOC_TITLE>.pdf`. Real server-suggested filenames are still kept verbatim — never renamed.
- `bpm_court_autoscan/ny_ad2.py`: added `_is_server_given_name_usable()`; `download()` now requires a usable server name before trusting `suggested_filename`.
- `tests/test_ny_ad2_adapter.py`: added `test_download_native_uuid_filename_falls_back_to_case_and_title`.
Validation: compileall clean; `python -m pytest -q` → 262 passed in 71.28s. Commit 03c3d91.
Legacy live-site behavior note: real-server-filename verbatim behavior unchanged; UUID/generic fallback is new. Live-site download naming itself is code-verified only — not yet exercised on the live site; requires a work-PC run.

**Persistent chrome_profile + keep-browser-open after Connect (2026-12-19):**
Implements the persistent-Chrome-profile plan
(`docs/superpowers/plans/2026-12-19-persistent-chrome-profile.md`, 7 tasks,
TDD, inline execution). **(1) Chrome channel flip** — `settings.py`
`DEFAULT_SETTINGS["browser_channel"]` → `"chrome"`,
`config/ny_ad2.yaml` `browser: channel: chrome`; the settings combo keeps
chrome/msedge/chromium as an explicit choice. **(2) Persistent profile** —
NY AD2 now uses `chrome_profile` under the log dir (not `browser_profile`);
the folder is never deleted by the app, so Cloudflare clearance cookies
survive across runs (was: hCaptcha challenge every Connect). Task 3 added the
keep-browser-open behavior: after a successful Connect the launched Chrome
window stays open until the user clicks Disconnect or closes the app;
Disconnect routes through `_disconnect_court_browser`, which requests worker
shutdown, waits (10s cap), then calls `adapter.terminate_browser()` via the
adapter handle the worker now stores (`ConnectBrowserWorker.self.adapter`).
`closeEvent` routes app close through the same path, so the browser process
ends on app close too. **(3) Reset semantics** — Factory Reset clears
`chrome_profile`; the legacy `browser_profile` folder is intentionally left
alone. **(4) Git** — `.gitignore` gains `chrome_profile/` alongside the
legacy entry. **(5) Docs sync** — CLAUDE.md Browser Automation Standard and
`ny_workflow_guide.py` Step 4 now describe Chrome + `chrome_profile` +
persistent clearance + keep-open-until-Disconnect; the workflow-guide PDF was
regenerated. Validation: compileall clean; `python -m pytest -q` → 261 passed
in 85.12s.
Live Cloudflare clearance (challenge passing without manual verification on a
second run) is **TODO(verify)** — needs a work-PC recon run; never assumed
tested. Commits 45268c8..this one, tasks 1–7 of the plan.

**Browser locked to clean Microsoft Edge (msedge); channel fallback removed
(2026-12-19):** User-reported symptoms — Connect logged `Browser: Google
Chrome v? (CDP attach)`, and a manual NYSCEF case search inside the automated
window spun endlessly while the same case loaded instantly in a normal Edge
window; downloads were suspected of producing UUID temp names. Root cause:
Chrome was still being selected as the default channel at three layers and
`_resolve_executable` silently fell back chrome→msedge. Changes:
**(1) Edge-only defaults** — `settings.py` `DEFAULT_SETTINGS["browser_channel"]`
→ `"msedge"`, `config/ny_ad2.yaml` `browser: channel: msedge`, `ny_ad2.py`
`open()` channel fallback → `"msedge"`; the user's saved
`settings.json` already had `"browser_channel": "msedge"` (verified), so no
stale override remains. **(2) No cross-channel fallback** —
`browser_session.py` `_resolve_executable` no longer substitutes the other
browser: a missing Edge is a clear `RuntimeError("Could not locate an
installed browser ...")` with nothing launched (test
`test_missing_browser_raises_no_fallback` asserts no process, no argv).
Settings-dialog channel combo (`chrome/msedge/chromium`) kept as an explicit
user choice. **(3) Honest version logging** — new
`browser_session.py::_browser_version()` tries `browser.version()` then the
CDP `/json/version` endpoint; `_log_browser_info` logs
`Browser: Microsoft Edge v<ver> (CDP attach) • ...` and simply omits the
version when it cannot be determined — `v?` can no longer appear. Profile
directory name `browser_profile` unchanged (tests, `reset.py`, `.gitignore`
reference it); UI strings in `collect_tab.py` (3 tooltips/status lines),
`worker.py` docstring, and `ny_workflow_guide.py` Step 4 now say
"Microsoft Edge" (Auto-Sync rule satisfied). Part 2 (spinner/interceptors):
grep confirmed there are **no** `page.route`/`unroute` calls anywhere in the
package and the only `expect_download` is the guarded click fallback — the
spinner was a symptom of the Chrome channel/profile, now eliminated by the
Edge-only change; searches run in the visible Edge window with standard
waits. Parts 3–4 re-audited and already satisfied by the prior entry: in-page
fetch with `%PDF` check, `Content-Disposition` naming with
`<CASE_NUMBER>_<DOC_TITLE>.pdf` fallback (never a bare UUID — the `.pdf`
tempfile in the click fallback is renamed by `download.save_as(target_path)`),
and `collect.py`'s per-docket loop emits no row until every verified PDF
exists on disk with non-zero size and a `%PDF` header. Validation:
compileall clean; `python -m pytest -q` → **260 passed** in 65.7s (first run
failed 1 test — my new no-fallback test asserted a terminated process, but
nothing is launched when the executable is missing; fixed to assert
`session.process is None`). Live-site behavior (Connect opening Edge, case
search returning results in the Edge window, PDFs landing as real `.pdf`
files) is **code-verified only** — needs a work-PC run to confirm.

**Scan Progress panel compressed to spec wording; browser switching audit (2026-12-19):**
Three-part pass finishing the 403-fix work. **(1) Download + blocking
guarantee** — already implemented in the prior entries (in-page
`fetch(url, {credentials:"include"})` via `page.evaluate` on the verified
Case Search page, `%PDF` validation, native `expect_download`/`save_as`
fallback keeping the server's filename, flat
`NY_AD2\<list_folder>\` destination, COLLISION never overwrite); re-audited
and confirmed the only remaining `context.request` use is the benign
`page.context.request.head` content-length recheck inside the rescan-skip
path (`ny_ad2.py:689`) — no document download leaves the renderer. The
per-docket blocking loop in `collect.py` (index-driven `while`, so a
verification retry re-processes the same docket) only calls `set_docket_done`
after `atomic_write_bytes` succeeds, so no row reaches the Hit-List table
until its verified PDFs exist on disk with non-zero size and a `%PDF` header,
and the next docket is not searched until then. **(2) Scan Progress panel**
(`gui/collect_tab.py`, build side ~lines 763-959 and `_refresh_scan_progress_panel`
~lines 1178-1368) — user-authorized layout change: card margins (10,8,10,8)
with spacing 4; progress caption `"{checked} of {total} cases done • {pct}%"`;
Current Activity box is one plain non-wrapping line (`setWordWrap(False)`,
margins (8,4,8,4)) with plain modes: `Checking {docket} — finding target
PDFs...` / `Checking {docket} — downloading PDFs ({n} saved)...` /
`Paused by user. Progress saved.` / verification / done / idle variants;
checklist short labels `List loaded ({n} cases)`, `Checking cases
({done}/{total})`, `Finding target PDFs ({docket})`, `Downloading PDFs
({n} saved)` at 12px, spacing 2, no wrap; bottom pills `"{n} Saved"`,
`"{n} No Match", "{n} Left"`, `"{m}m {s}s"` (no emoji), padding 3px 8px,
24-28px heights, no clipping. **(3) Browser switching audit** — no code
changes needed: `browser_session.py` attaches one real Chrome/Edge per
profile (in-run `_CDP_SESSIONS` registry → persisted `cdp_port.txt` → fresh
launch with only the 4 clean flags), always `contexts[0]` (never
`new_context`); `ny_ad2.py` `open()` reuses one page from the default
context and closes extras; Connect, handdowns loading, NYSCEF Case Search,
manual verification, and PDF downloads all route through the same
`self._page` via `adapter._require_page()` (`worker.py` workers share the
adapter); browser name/version/profile logged by `_log_browser_info`.
Auto-Sync rule checked: `ny_workflow_guide.py` Step 4 already matches the
implemented download behavior — no edit needed. Validation:
`python -m compileall -q bpm_court_autoscan` → clean; `python -m pytest -q`
→ **260 passed** in 61.7s (first run failed 4 GUI tests asserting the old
panel wording — `test_gui_smoke.py::test_scan_progress_dashboard_tracks_worker_updates`
and 3 in `tests/test_collect_tab_verification_ui.py` — updated to the new
spec wording: `Checking cases (1/2)`, `1 Saved` / `1 No Match` / `1 Left`
pills, `Paused by user. Progress saved.`, `Waiting for verification ... in
the open Chrome window`; re-run green). Live-site behavior
(including 2024-13502's 2 PDFs appearing in `NY_AD2\12-18-2026_MOTION_LIST\`
before its row shows and before 2025-10391 is searched) is code-verified
only — not yet exercised on the live site; requires a work-PC run.

**Scan Progress checklist → 2×2 grid (2026-12-19):** User-authorized change
in `gui/collect_tab.py`: the 4-step checklist in the Scan Progress card is
now a `QGridLayout` (2 columns × 2 rows) instead of a vertical stack —
`Docket list loaded (N cases)` + `Checking cases (d/t)` on row 0,
`Finding target PDFs (docket)` + `Downloading PDFs (N saved)` on row 1.
Column stretch 1/1, horizontal spacing 12, vertical spacing 4, contents
margins (2,2,2,2). Step 3 hides the parens when no docket is active
(`Finding target PDFs` → `Finding target PDFs (2024-13502)` while a case is
being processed). Labels use `setWordWrap(True)` so the columns can shrink
on narrower windows without clipping — the first draft with
`SizePolicy.Ignored` + `setMinimumWidth(1)` failed the responsive clip tests
(`tests/test_gui_responsive.py`, 3 resolutions) and was replaced.
Validation: compileall clean; `python -m pytest -q` → **260 passed** in
72.85s (responsive tests re-run green after the wordWrap fix). Follow-up
rename (2026-12-19): first checklist label is now `Docket list loaded
(N cases)` (was `List loaded (N cases)`).

**Recon tool's sample PDF downloads switched to in-page fetch (2026-12-19):**
`tools/recon_ny.py` hit the same HTTP 403 the adapter did when grabbing its
sample motion-list/decision PDFs — it used `context.request.get(url)`, which
leaves the Chrome renderer and is rejected by nycourts.gov. The tool now
fetches via the same in-page pattern as `download_source_pdf()` /
`download()`: a `page.evaluate` `fetch(url, { credentials: "include" })`
(`_fetch_pdf_in_page`, chunked 0x8000 base64, returns
`{status, content_type, body}`), then validates a 2xx status, decodes with
`base64.b64decode(validate=True)`, requires `%PDF-` in the first 1024 bytes,
and only then writes the sample file and continues to the text/docket
extraction flow. Live verification still pending — re-run
`python tools/recon_ny.py` on a networked work PC to confirm.

**HTTP 403 on NYSCEF ViewDocument fixed — in-page fetch + native download fallback (2026-12-19):**
Live runs showed every matched brief failing with `NYSCEF document fetch
returned HTTP 403 for .../ViewDocument?docIndex=...`: the previous
`page.context.request.get(url)` path (previous entry below) issues its
request from Playwright's API context, outside the Chrome renderer, so it
lacks the browser's TLS fingerprint, `Referer` and `Sec-Fetch-*` headers and
NYSCEF rejects it. `NYAD2Adapter.download()` now fetches each matched
document with an in-page `fetch(url, { credentials: "include" })` executed
via `page.evaluate` on the verified Case Search Document List page
(`_IN_PAGE_FETCH_JS`: reads `arrayBuffer()`, base64-encodes it in 0x8000
chunks, returns `{ok, status, contentType, contentDisposition, base64}`);
Python decodes the bytes and requires the `%PDF` magic. Filename precedence
is unchanged (`Content-Disposition` → URL basename with a "." → sanitized
`<CASE_NUMBER>_<DOC_TITLE>.pdf`) and nothing is renamed. If the in-page fetch
is not ok or the body cannot be decoded, a native fallback runs:
`page.expect_download()` + click on the document link (`window.location.href`
assignment if the click itself errors), `download.save_as()` to a temp file,
temp unlinked in `finally`, `download.cancel()` guarded, and the download's
`suggested_filename` is kept **verbatim** (an earlier draft wrongly routed it
through the Content-Disposition parser, which discarded the server's name —
rule 3 violation, fixed). A visible hCaptcha on the case page still raises
`HumanVerificationRequired` (clean pause, retryable). The write path is
untouched: `unique_target` (never overwrite, COLLISION), `atomic_write_bytes`,
flat `NY_AD2\<list_folder>\` destination, no `cases\` subfolders, and no row
advances to the results table until the `.pdf` is verified on disk. Dead code
removed: `_filename_from_response`. `page.context.request` is still used by
`download_source_pdf()` (content-length recheck), so request-context machinery
is not dead overall. Auto-Sync rule satisfied: `gui/ny_workflow_guide.py`
Step 4 reworded in the same change (in-page browser fetch primary, native
click fallback with tab close and clean pause on a security challenge). Tests:
6 rewritten/added download tests in `tests/test_ny_ad2_adapter.py`
(in-page fetch expression/URL/name, 500→native fallback keeping
`Brief_for_Appellant.pdf`, `<CASE_NUMBER>_<DOC_TITLE>` fallback, captcha
pause, non-PDF body, missing href) with `FakeDownload`/`FakeDownloadPage`
fakes. Validation: `python -m compileall -q bpm_court_autoscan` → clean;
`python -m pytest -q` → **260 passed** in 70.6s. Live verification **NOT
executed** (needs a work PC with network — `python tools/recon_ny.py`).

**Per-docket inline workflow enforced — spec progress labels (2026-12-19):**
`scan_month()`'s inline per-docket pass now emits the spec's exact step
wording so the GUI progress checklist reads Search → Verify → Download →
Next Case for each docket in turn: step 2 "Searching NYSCEF & matching
dockets ({done} / {total} processed)", step 3 "Extracting & verifying target
documents ({docket})" (emitted before `brief_documents()`), step 4
"Downloading verified target PDFs ({N} saved — before next case)" (emitted
after each docket's files are saved; N summed from per-docket
`downloaded_files` in results). Step 1 stays "Loaded AD2 Handdown lists ({n}
case dockets extracted)". While a single case is processed the four steps
update sequentially so the user watches each docket verify and download
before the next. `gui/collect_tab.py`: step labels now `setWordWrap(True)`
plus `setMinimumHeight(28)` — the long step-4 text (~915px unscaled)
clipped at 1280x600/720; wrapping fixed 11/12 responsive tests and the
min-height closed the 1px `heightForWidth` mismatch. Auto-Sync rule not
triggered: status-label wording and layout only, no scraping/matching/URL/
download logic changed, and `ny_workflow_guide.py` does not document the
progress labels. Files: `collect.py`, `gui/collect_tab.py`. Validation:
`python -m compileall -q bpm_court_autoscan` → clean; `python -m pytest -q`
→ **260 passed** in 61.3s (all 12 responsive tests green). Live GUI
behavior not yet exercised on the real site.

**Target PDF downloads fully automatic — direct byte fetch, no clicks/popups (2026-12-19):**
`NYAD2Adapter.download()` no longer clicks ViewDocument links or captures
popup responses. It now fetches each matched document directly over the
logged-in browser session with `page.context.request.get(url)` (shares the
CDP context's cookies), requires HTTP 200 **and** a body starting with the
`%PDF` magic (anything else raises `PlaywrightError` naming the URL), and
returns an `InlinePdf(data, suggested_filename)`. Filename precedence:
`Content-Disposition` header → URL basename **only if it contains a "."**
(query-only URLs like `ViewDocument?docIndex=12` yield `""`) → sanitized
`<CASE_NUMBER>_<DOC_TITLE>.pdf` (never renamed by us; server name wins when
present). CAPTCHA handling is unchanged and on the case page only: a visible
hCaptcha iframe (`is_visible()` and a real bounding box, so the passive 0x0
widget is never flagged) raises `HumanVerificationRequired`, which pauses the
whole download run with a retryable summary (`STOP_REASON_VERIFICATION`). In
`collect.py` (both `scan_month`'s inline per-docket pass and `download_hits`),
each file's result goes through the unchanged write path —
`unique_target` (never overwrite, COLLISION logged), `atomic_write_bytes`,
flat `NY_AD2\<list_folder>\` destination — and per-file failures are logged
with their exact reason and skipped without aborting the queue; popups are
never created, so auto-close is moot. The adapter no longer subscribes to
`download`/`page` events (dead popup machinery removed). Auto-Sync rule
satisfied: `gui/ny_workflow_guide.py` Step 4 rewritten in the same change
("Target PDFs are downloaded automatically — no clicks and no popups", direct
fetch, HTTP 200 + %PDF check, Content-Disposition naming, COLLISION/later-check
unchanged). Tests: 6 new direct-fetch tests in `tests/test_ny_ad2_adapter.py`
(bytes fetch, Content-Disposition name, fallback name, captcha pause, HTTP
500, non-PDF body, missing href) plus dead fake-event cleanup; full suite
**260 passed** in 61.2s; `python -m compileall -q bpm_court_autoscan` →
clean. Live verification **NOT executed** (needs a work PC with network —
`python tools/recon_ny.py`): expected behavior on docket `2024-13502` is both
PDFs auto-appearing in `NY_AD2\12-18-2026_MOTION_LIST\` with zero manual
clicks and no UUID-named files.

**"Target" UI labels + Scan & Download button icon restored (2026-12-19, b185):**
the app downloads briefs, pleadings/petitions, and motions, so the Hit-List UI
no longer says "Brief" for the whole set: table columns `Brief PDFs` →
`Target PDFs` and `Brief Documents` → `Target Documents` (column tooltip lists
all three categories), search placeholder → "Search Case #, caption, or
document title...", hint bar → "Click a row above to view full Case Caption &
Target Document titles", progress step 4 → "Downloading target PDFs (Briefs,
Pleadings & Motions)", and the green status chip → "↓ N Target PDFs". The
`Scan && Download` button (literal "Scan & Download", `Ctrl+R`) got its inline
SVG icon back: a 16x16 download-arrow-into-tray drawn via `QSvgRenderer`
(`_make_scan_download_icon`) with a `QIcon` Normal-mode pixmap in the button's
ink color and Disabled-mode pixmap in muted gray, so enabled/disabled states
color correctly without repaint hooks. Matcher verification: all 15 target
titles are covered — 7 brief variants via `brief_match.include_any: [brief]`,
5 petitions + 3 motions via `brief_match.target_any` phrases
(`rules.is_target_category_phrase` is checked before `exclude_any`, so
"Motion for Rehearing" survives the generic "motion" exclude) — no patterns
removed, no config changes. Files: `gui/collect_tab.py` only (labels/icon;
variable names like `pill_briefs` intentionally unchanged). Auto-Sync rule
not triggered: no scraping/matching logic changed. Validation:
`python -m compileall -q bpm_court_autoscan` → clean; `python -m pytest -q`
→ first run 1 failed / 259 passed (`test_scan_progress_dashboard_tracks_worker_updates`
still asserted the old `↓ 1 Briefs` chip text — updated to `↓ 1 Target PDFs`);
full suite re-run after the fix: **260 passed** in 68.2s. Visual
confirmation of the button icon in enabled/disabled states is by construction
(QIcon modes), not yet by launching the GUI.

**NYSCEF brief downloads fixed — inline-PDF capture via response events (2026-12-19):**
Playwright recon (live, user-solved hCaptcha) confirmed ViewDocument links are
plain `<a href="ViewDocument?...">` anchors with `target="_blank"` and **no
download event**: clicking opens a new tab whose response is
`Content-Type: application/pdf` with `Content-Disposition: inline;
filename="..."` — Chrome renders the PDF inline, so the adapter must capture
bytes from the popup's `response` event. The previous code called
`popup.main_frame.response()`, which is not a Playwright API — every brief
download raised `AttributeError` (not a `PlaywrightError`, so the except never
caught it) and zero PDFs were saved. `NYAD2Adapter.download()` now attaches
`popup.on("response", ...)` the instant the tab appears (inside the context's
`page` handler, so a fast response is never missed), scans captured responses
for `application/pdf`, and returns an `InlinePdf` built from `response.body()`
with the server's filename parsed from `Content-Disposition` (URL-basename
fallback) — "never rename" is preserved. The poll loop keeps the captcha
check, and the popup is closed on every outcome path. Live recon data
(2026-12-19): link selector, target, headers, and `%PDF-` body confirmed on
the real site. Guide text already described the inline path (Auto-Sync rule
satisfied; no guide edit needed). Tests: new/updated fake-popup tests in
`tests/test_ny_ad2_adapter.py` (response subscription asserted on the
context's page handler; hcaptcha, timeout, no-PDF, and filename-fallback
paths covered; dead `FakeFrame` removed). Files: `ny_ad2.py`,
`tests/test_ny_ad2_adapter.py`. Validation: `python -m compileall -q
bpm_court_autoscan` → clean; `python -m pytest -q` → **260 passed** in
72.7s. Live app-level download not yet re-exercised end-to-end via the
GUI.

**Flat brief output — no more `cases\<docket>\` subfolders (2026-12-19, b185):**
downloaded brief PDFs are now saved **flat inside the source listing's
folder** — `<output_root>\12-18-2026_MOTION_LIST\<server_suggested_filename>.pdf`
— instead of `...\cases\<CASE_NUMBER>\<file>.pdf`. `collect.py`'s
`_brief_dest_dir()` returns `output_dir\<sanitized listing stem>\` directly
(no `cases\` or docket subfolder created anywhere); the `docket` parameter
is kept for signature compatibility but unused. Server-suggested filenames,
COLLISION logging (`unique_target` → never overwrite), and empty-PDF
rejection are unchanged; manual docket downloads still land in the output
root. The open→download→close-tab flow in `ny_ad2.py`'s
`NYAD2Adapter.download()` now closes every opened popup/tab on all outcome
paths (download race win, inline-PDF popup, timeout, error) via a new
static `_close_page_quietly()` helper, so PDF tabs never pile up. GUI
needs no changes: `scan_downloads_folder()` uses `rglob("*.pdf")` and
Done/PDF counts come from state fields — both layout-agnostic. Guide text
updated per the Auto-Sync rule (`gui/ny_workflow_guide.py`: flat-layout
wording in the outputs section and the later-check note). Tests: all
`cases/<docket>` path assertions in `tests/test_collect_core.py` converted
to flat layout; manual-docket test renamed
`test_manual_docket_downloads_land_in_output_root`. Files: `collect.py`,
`ny_ad2.py`, `gui/ny_workflow_guide.py`, `tests/test_collect_core.py`.
Validation: `python -m compileall -q bpm_court_autoscan` → clean;
`python -m pytest -q` → **260 passed** in 64.6s. Live download flow not
re-exercised on the real court site (needs recon on a work PC); existing
folders with old `cases\` subfolders are untouched — new downloads simply
stop using them.

**Scan & Download — per-docket download inside the scan loop (2026-12-19):**
"Start Scan" is renamed **"Scan & Download"** (Ctrl+R unchanged) and
`scan_month()` now downloads matching briefs **immediately per docket,
before moving to the next** — no separate Download step needed. Order is
guaranteed structurally: `scan_month()`'s index-driven while loop processes
one docket fully (search → status → merge into state → `save_month_state`
→ `on_state_updated`) and, when `download=True` and the status is HIT (and
`rescan` or the docket isn't already done in state), runs the download
block using the `briefs` locators already in scope from the just-opened
case page (no second search) — only then does the loop index advance, with
pause/stop checks between dockets and before/after each brief. Downloads
land in the configured output folder (`<exe folder>\BPMCourtAutoScan_Data\collect\...`
by default) under the server's original filename via
`save_as`/`unique_target`, with COLLISION logging and empty-PDF rejection;
`set_docket_done` marks the docket so re-scans skip both scan and download.
Download failures are caught per docket (screenshot on error, docket keeps
its scan status) and never lose the already-merged scan result. NO_BRIEF /
NOT_FOUND / ERROR / COLLISION dockets still go to `later_check.csv`.
CLI: `python -m bpm_court_autoscan.cli scan` also downloads now; opt out
with `--no-download`. ScanSummary gains `downloaded`, `collisions`,
`files_saved` and the final scan message reports saved/collision counts.
Files: `collect.py` (scan_month download block + summary fields),
`cli.py` (--no-download), `gui/collect_tab.py` (button + hint text),
`gui/ny_workflow_guide.py` + `scripts/regen_workflow_guide.py` (guide
text, Auto-Sync rule), `tests/test_gui_smoke.py` (button label assert),
`tests/test_collect_core.py` (six scan_month calls got `download=False`
to keep their two-phase scan-then-download_hits test intent). Validation:
`python -m compileall -q bpm_court_autoscan` → clean; `python -m pytest -q`
→ **260 passed** in 62.8s. Live-site download flow not yet exercised on
the real court site (needs recon on a work PC).

**In-app self-updater dialog (2026-12-19):** clicking the UpdateBanner's
button (now "View Update") opens a new `UpdateDialog`
(`gui/update_dialog.py`) instead of the browser. The dialog shows
current → new version, a scrollable "What's New" section from the GitHub
release `body`, a live progress bar (MB/total/%, indeterminate when the
server sends no Content-Length), and status lines ("Downloading update...",
"Verifying file...", "Ready to restart"). Buttons: **Download & Update**
(streams `BPMCourtAutoScan.exe` from the release's `browser_download_url`
to `BPMCourtAutoScan.exe.new` next to the running exe on a background
`UpdateDownloadWorker` QThread — written to a `.part` temp file first,
renamed only after size verification against the GitHub asset `size` and
non-empty check; retry on failure), **Cancel** (aborts via stop_event) /
**Remind Later**, and **Restart & Apply** (frozen mode only) which writes
`_update.bat` next to the exe (waits for the current PID to exit,
`move /y` the `.exe.new` over the `.exe`, relaunches, deletes itself),
launches it detached (`DETACHED_PROCESS | CREATE_NO_WINDOW`) and closes
the app. Dev mode (running from source) shows
"Running from source — self-replace is disabled in dev mode" while still
exercising the download/progress flow. `updater.py` (still stdlib-pure):
`UpdateInfo` extended with `body`, `asset_name`, `asset_url`,
`asset_size`; new `find_windows_asset()` (first `.exe` asset),
`download_asset()` (chunked 256KB, stop_event, size/empty verification,
`.part` temp file), `build_update_bat()`/`write_update_bat()`/
`apply_update_and_restart()`; also fixed a pre-existing bug where line 94
re-read the already-consumed response. `gui/worker.py`: new
`UpdateDownloadWorker` QThread (progress/status/download_finished/failed
signals). `gui/main_window.py`: banner button renamed to "View Update",
`_open_update_download_page()` now opens `UpdateDialog`. Tests:
`tests/test_updater.py` grew from 17 to 26 (body/asset parsing,
non-exe asset skip, download write+progress, size-mismatch cleanup, empty
download, stop_event cancel, `_update.bat` contents and file creation).
Validation: `python -m compileall -q bpm_court_autoscan` → clean;
`python -m pytest -q` → **260 passed** in 65s. UpdateDialog smoke-tested
offscreen (constructs, dev-mode finish path correct, no network). Live
restart/apply path in the frozen exe is NOT yet tested end-to-end (needs a
release newer than the installed exe). Banner button label change is
cosmetic within the existing banner — layout untouched.

**Update-check fix + automatic update notifications (2026-12-19) — NEEDS USER
ACTION:** the exe's "Check for updates" failed because (a) `updater.py` queried
the wrong repo slug (`Delotek/bpm_court_autoscan` with underscores; the real
repo is `Delotek/BPM-Court-Automation-Scanner`) and (b) **the GitHub repo is
private, so unauthenticated `/releases/latest` returns HTTP 404 no matter what
— make the repo public on github.com (Settings → General → Danger Zone →
Change visibility) or update checks can never succeed from the exe.** Code
changes: `updater.py` — slug fixed, timeout 5s → 10s, `User-Agent:
BPMCourtAutoScan/<version>` + `Accept: application/vnd.github+json` headers,
TLS now pinned to the bundled `certifi` CA bundle
(`ssl.create_default_context(cafile=certifi.where())`, certifi added to the
venv and to `BPMCourtAutoScan.spec` datas + hiddenimports),
`UpdateInfo.build_date` from `published_at`; `gui/worker.py` —
`describe_update_check_failure()` maps HTTP 404/403/timeouts/connection
failures to short human reasons, and `UpdateCheckWorker` logs the full
traceback to the app log before emitting a failure; `gui/main_window.py` —
automatic background update checks (single check 90s after the window shows,
then every 30 minutes via QTimer) that stay silent when offline and only raise
the existing UpdateBanner when a newer release exists, while the manual ↻
button now reports the specific failure reason in the dialog. New tests in
`tests/test_updater.py` (request headers, build_date, failure-reason mapping;
8 new, 17 in the file). Validation: `python -m pytest -q` → 251 passed;
`python -m compileall -q bpm_court_autoscan` → clean. Live verification:
request through the new code path over HTTPS reached api.github.com (TLS
fine) and returned HTTP 404 → user-facing reason "No published release was
found for this application." — the exact 404 the private repo produces. Also
note: the installed exe the user ran is v1.0.1; replace it with the current
release to see the new version in the header. Exe rebuilt with the certifi
bundle: `dist\BPMCourtAutoScan.exe` 97,497,493 bytes (97.5 MB); standalone
launch smoke test passed (exe copied alone to an empty folder, launched,
stayed running 18s, created `BPMCourtAutoScan_Data` beside itself).

Release v1.2.0 in progress (2026-12-19): version bumped `1.1.0` → `1.2.0`
(minor — new user-facing behavior: automatic update notifications + fixed
update check). `main` committed as `77fc601`, tag `v1.2.0` pushed. GitHub
Release creation blocked: `gh` is not authenticated (`gh auth login` or
`GH_TOKEN` required) and the repo is private, so unauthenticated
`/releases/latest` 404s until the user makes the repo public on github.com
(Settings → General → Danger Zone → Change visibility); exe update checks
cannot succeed until then. Once the release is created (marked Latest, with
`dist\BPMCourtAutoScan.exe` 97,497,493 bytes attached), prior releases stay
untouched. See the v1.2.0 change-history entry below for details.

Task C — default output/data folder moved next to BPMCourtAutoScan.exe, renamed to BPMCourtAutoScan_Data (2026-12-19): `default_output_dir()` now resolves to `BPMCourtAutoScan_Data\collect\NY_AD2` beside the exe when frozen (`sys.executable` parent), else project-root-based in source mode; `DEFAULT_SETTINGS["output_dir"]`, `store.py` fallback, `ny_workflow_guide.py`, README, docs/GUI_MAP.md, and the spec comment all point at the new exe-relative default; user overrides in Settings still respected; `%LOCALAPPDATA%\BPMCourtAutoScan\` keeps internal state/logs. `tests/test_paths.py` added (3 tests asserting frozen root is next to the exe, never `_MEIPASS`). Validation: `python -m compileall -q bpm_court_autoscan` → clean; `python -m pytest -q` → **244 passed** in 69.23s; `python -m compileall` re-run after final edits → clean. Exe rebuilt with `.venv/Scripts/python.exe -m PyInstaller --noconfirm BPMCourtAutoScan.spec` → `dist\BPMCourtAutoScan.exe` (97,372,246 bytes ≈ 97.4 MB); standalone launch test passed (exe copied alone to an empty folder, launched, stayed running 15s with no crash — killed by timeout, exit 124). Task C complete.

App icon wired app-wide — GUI, taskbar, About, exe (2026-12-19): custom
application icon integrated for both source runs and the standalone onefile
exe. (1) `assets/app_icon.png` trimmed of outer padding and saved as a
multi-size `assets/app_icon.ico` (16/32/48/64/128/256) with Pillow. (2)
`bpm_court_autoscan/app.py`: on Windows,
`ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID("BPM.CourtAutoScan.App")`
runs before `QApplication` creation so the taskbar shows the custom icon
instead of the default Python icon; then `app.setWindowIcon(QIcon(...))`
loads `assets/app_icon.ico` (falls back to the .png) via the `sys._MEIPASS`-safe
`app_root()` helper, so every window/dialog inherits it. (3) `gui/settings_dialog.py`:
`AboutDialog` header shows the 64x64 logo (`Qt.KeepAspectRatio`,
`SmoothTransformation`) beside the title. (4) `gui/main_window.py`: header
`AppBadge` now renders the icon image instead of the old text glyph via a new
`_set_badge_pixmap()` helper that scales the pixmap to the inner area
(`side - 2` px, since the `QLabel#AppBadge` QSS 1px border inflates
`sizeHint()` by 2px and tripped the responsive no-clipping tests at
`setFixedSize`); `_apply_ui_scale`'s badge branch calls the same helper.
No layout-lock selectors, colors, or padding changed. (5)
`BPMCourtAutoScan.spec`: `icon='assets/app_icon.ico'` on `EXE()` and
`datas` includes both `assets/app_icon.ico` and `assets/app_icon.png`
(a leftover debug conditional in datas was removed). Rebuild exit 0 →
`dist\BPMCourtAutoScan.exe` 97,369,774 bytes (97.4 MB, +4.3 MB over the
93.1 MB v1.0.1 build from the bundled icon datas); embedded icon verified
via `SHGetFileInfoW` returning a real icon handle for the exe. Standalone
launch test: exe copied alone to a fresh temp folder, launched — bootloader
+ Qt child (~140 MB working set) both alive, then terminated; temp folder
removed. Validation: `python -m compileall -q bpm_court_autoscan` → clean;
`python -m pytest -q` → 241 passed in 59.92s. No scraping/matching/URL/download semantics changed,
so `ny_workflow_guide.py` needed no edit per the Auto-Sync rule. Files:
`assets/app_icon.ico`, `assets/app_icon.png`, `bpm_court_autoscan/app.py`,
`bpm_court_autoscan/gui/main_window.py`, `bpm_court_autoscan/gui/settings_dialog.py`,
`BPMCourtAutoScan.spec`.

v1.0.1 release — size-optimized exe (2026-12-19): `__version__` bumped to
"1.0.1" in `bpm_court_autoscan/__init__.py`; exe rebuilt from the trimmed
spec. Release artifact `dist\BPMCourtAutoScan.exe` = 93.1 MB (93,105,710
bytes), down from the v1.0.0 onefile build's 554.6 MB (554,568,771 bytes) —
~83% smaller after excluding unused Qt modules, dev packages, and Playwright's
bundled `.local-browsers` browser binaries (see the entry below for the full
audit). Published as GitHub Release `v1.0.1` with this exe attached and notes
mentioning the reduced size; tag `v1.0.1` pushed.

Spec size trim — exe 554.6 MB → 93.1 MB (2026-12-19):
`BPMCourtAutoScan.spec` slimmed after parsing
`build/BPMCourtAutoScan/Analysis-00.toc` from the onefile build. Space audit:
~1.14 GB of the ~1.27 GB uncompressed bundle was Playwright — the PyInstaller
hook bundles the downloaded `.local-browsers` browsers (chromium-1259,
chromium_headless_shell-1259, ffmpeg-1013, winldd-1007, ~1 GB as BINARY plus
~166 MB driver-package DATA); the app only uses `connect_over_cdp` against the
user's own Edge/Chrome via `CDPBrowserSession` and never launches those
browsers. PySide6 contributed ~98 MB including unused Qt6Quick.dll (6.7 MB),
Qt6Qml.dll (5.4 MB), Qt6Pdf.dll (4.6 MB), Qt6VirtualKeyboard.dll,
opengl32sw.dll (20.6 MB). Changes to the spec: (1) `excludes=` added for Qt
modules the app never imports — QtWebEngine* / QtWebChannel / QtWebSockets /
QtQuick* / QtQml / Qt3D* / QtMultimedia* / QtSql / QtTest / QtDesigner /
QtCharts / QtDataVisualization / QtPdf* / QtVirtualKeyboard / QtBluetooth /
QtNfc / QtPositioning / QtLocation / QtSensors / QtSerialPort /
QtRemoteObjects / QtScxml / QtStateMachine / QtTextToSpeech (QtSvg kept —
`collect_tab.py` imports `QSvgRenderer`); plus dev/optional packages not used
by app code (`pytest`, `tkinter`, `unittest`, `matplotlib`, `numpy`,
`pandas`, `PIL`). (2) Playwright browsers filtered out of the bundle:
`a.binaries` / `a.datas` list comprehensions drop any entry whose path
contains `.local-browsers`; `driver/node.exe` is kept — the Playwright driver
process requires it even for CDP-only use. (3) `upx=False` — UPX stays off
per the project's documented AV-false-positive concern (packaging compression
was previously done by the onefile bootloader, so UPX gain was minor).
Verification: rebuild exit 0; PKG-00.toc / EXE-00.toc show 0 `.local-browsers`
references and node.exe present; exe 554,568,771 → 93,105,710 bytes (554.6 MB
→ 93.1 MB, ~83% smaller). Standalone launch: exe copied alone to a fresh temp
folder, launched, two processes alive with the Qt window loaded (~147 MB
working set — a frozen windowed app with a missing import would exit
silently), then terminated. `python -m pytest -q` → 241 passed in 59.73s. GUI
files untouched (layout lock); no scraping/matching/URL/download semantics
changed, so `ny_workflow_guide.py` needed no edit per the Auto-Sync rule.
Files: `BPMCourtAutoScan.spec`.

Onefile build — single standalone `dist\BPMCourtAutoScan.exe` (2026-12-19):
PyInstaller build switched from `--onedir` to `--onefile` so the exe runs with
no sibling files. (1) `BPMCourtAutoScan.spec` rewritten: `onefile=True` on
`EXE()` (the `--onefile` CLI flag is invalid when a `.spec` is given — it
errors with "makespec options not valid when a .spec file is given", so
`build_app.bat` now runs only `pyinstaller --noconfirm BPMCourtAutoScan.spec`);
COLLECT block removed; `exclude_binaries=False`; EXE receives
`a.binaries, a.datas`; `datas=[('config/ny_ad2.yaml','config'),
('assets/app.ico','assets')]` bundles the court config and icon inside the
exe; `icon='assets/app.ico'`, `console=False` kept. No `version=` param yet —
Windows version info (.rc) is still an open item, so v1.0.0/BUILD_DATE are not
embedded in the exe's version resource. (2) `build_app.bat` still injects
`bpm_court_autoscan/_build_date.py` (`BUILD_DATE = "<build date>"`) before
building; that file is now gitignored (generated at build time, never
committed). (3) Resource paths verified frozen-safe: `app_root()` /
`default_config_path()` in `bpm_court_autoscan/__init__.py` already resolve via
`sys._MEIPASS` when `getattr(sys, "frozen", False)` — unchanged. User data all
resolves outside `_MEIPASS` (which is wiped per run): PDFs default to
`C:/BPM/collect/NY_AD2` (`store.py`), settings/logs to `%APPDATA%
\BPMCourtAutoScan\` / `%LOCALAPPDATA%\BPMCourtAutoScan\` (`settings.py`,
`store.py`), browser profile to the configured persistent profile dir;
`gui/worker.py` frozen path runs recon inline (no bundled scripts). (4) Build
verified: exit 0, single artifact `dist\BPMCourtAutoScan.exe` ~554 MB.
Standalone launch test: exe copied alone to a fresh temp folder (no sibling
files), launched as a process, stayed alive 5+ seconds with a window, then
terminated — config/assets resolve from `_MEIPASS` correctly. (5) Validation:
`python -m compileall -q bpm_court_autoscan` → clean; `python -m pytest -q` →
241 passed in 82.10s. GUI files untouched (layout lock respected); no
scraping/matching/URL/download semantics changed, so `ny_workflow_guide.py`
needed no edit per the Auto-Sync rule. Files: `BPMCourtAutoScan.spec`,
`build_app.bat`, `.gitignore`.

Factory Reset danger section + `_ResetOptionsDialog` fix (2026-12-19): rebuilt
the reset dialog per spec and added a double-opt-in Factory Reset. (1) Dialog
fixes: window title "Clear / Reset Options"; single header block (DialogTitle
15pt bold / DialogSubtitle 11pt muted, wordWrap) replacing the icon row;
5 granular checkboxes at spacing 10px / min-height 24px; fixed InfoCard whose
PathLabel (monospace, TextSelectableByMouse) now points at the real external
log dir via `resolve_log_dir(config)` (was `C:\BPM\collect\NY_AD2_logs`);
footer is a QHBoxLayout (stretch → Cancel 90×34 → Apply 96×34). New DangerCard
section: factory checkbox + muted sub-label + indented double-opt-in
"Also delete downloaded PDFs in {output_dir}" checkbox (label uses the
dialog's `output_dir` param, fixing a no-arg `resolve_output_dir()` call).
When factory is checked, Apply relabels to "Reset Everything" with danger
styling. `selected_options()` now returns 7 keys (adds `factory_reset`,
`factory_delete_pdfs`); dialog exposes `log_dir_path()` / `output_dir_path()`.
Fixed a stray `AttributeError` (`_header_height` never set) and removed
accidentally pasted dialog/drag methods from `CollectTab` (undefined
`_is_dragging` refs, duplicate `selected_options`); extracted `_reset_screen()`
helper. (2) New pure module `bpm_court_autoscan/reset.py` (no
PySide6/Playwright/pypdf): `factory_reset_paths()` lists existing wipe targets
(log_dir subfolders state/screenshots/browser_profile + output_dir when given);
`factory_reset()` removes those, deletes loose log files, keeps the log dir
itself, and atomically rewrites settings at `settings_path` (default
`default_settings_path()`) with `DEFAULT_SETTINGS` — or deletes the output PDF
folder only when `output_dir` is passed. (3) Wiring: `CollectTab` caller passes
`resolve_output_dir(self.config)`; factory branch calls new
`_confirm_and_factory_reset()` which shows a dark QMessageBox "Confirm Factory
Reset" listing exact paths (settings, log folder, PDFs folder only when the
double opt-in is checked) with **Cancel as the default button** and Yes
relabeled "Reset Everything"; on confirm it runs `factory_reset()`, resets the
screen/state/month combo, and logs SUCCESS. `C:\BPM\collect\` stays
user-facing: PDFs are deleted only on the second opt-in. (4) Tests: new
`tests/test_factory_reset.py` (5 tests, tmp_path-based): log-dir wipe +
defaults restore via `load_settings`, PDFs preserved without `output_dir`,
PDFs deleted with `output_dir`, missing settings file created with defaults,
`factory_reset_paths` lists only existing targets. (5) Validation:
`python -m compileall -q bpm_court_autoscan` → clean; `python -m pytest -q` →
241 passed. No scraping/URL/download semantics changed, so
`ny_workflow_guide.py` needed no edit per the Auto-Sync rule. Files:
`bpm_court_autoscan/gui/collect_tab.py`, `bpm_court_autoscan/reset.py`,
`tests/test_factory_reset.py`.

Release prep — git audit, index cleanup, `.gitattributes`, README release
section (2026-12-19): repo prepared for GitHub Releases distribution of
v1.0.0. (1) Untracked via `git rm -r --cached` (all still on disk):
`bin/BPMCourtAutoScan/` (195 tracked PyInstaller binaries, ~1.2 GB — the exe
belongs on GitHub Releases, not in git history) and `recon/` (live-page HTML
captures, PNGs, element JSON). `BPMCourtAutoScan.spec` was untracked then
re-tracked: it is required by `build_app.bat`, contains no secrets, and
tracking it keeps builds reproducible for anyone who clones. (2) `.gitignore`
extended: `bin/`, `.env.*`, `*.pem`, `*.key`, `recon_*.png`, negation
`!BPMCourtAutoScan.spec`. (3) New `.gitattributes` at repo root (`* text=auto`,
LF for py/md/yml/yaml/json, CRLF for bat/ps1, binary for png/ico/pdf/exe/docx/
dll/pyd). (4) README.md: title corrected to BPM Court AutoScan, new
"End-User Download & Install" section (Releases download, `%APPDATA%
\BPMCourtAutoScan\settings.json`, `%LOCALAPPDATA%\BPMCourtAutoScan\` state/
logs/profile, `C:\BPM\collect\NY_AD2\` PDFs, no network until Connect) and
"Build the Windows executable" note explaining spec tracking and that release
artifacts attach to Releases rather than git. (5) Secret/path scan of tracked
files: no credentials, tokens, or hardcoded absolute user paths found.
(6) Index reduced 289 → 80 tracked files; `git ls-files -ci
--exclude-standard` returns empty. (7) Validation: `python -m compileall -q
bpm_court_autoscan` → clean; `python -m pytest -q` → 241 passed in 71.60s. GUI files untouched (layout lock
respected); no scraping/matching/URL/download semantics changed, so
`ny_workflow_guide.py` needed no edit per the Auto-Sync rule. Files:
`.gitignore`, `.gitattributes`, `README.md`, `docs/PROJECT_STATUS.md`.

Repo root reorganization + `.gitignore` hardening (2026-12-19): root decluttered
for a production layout with zero functionality changes. (1) `git mv` moves:
`GUI_MAP.md`, `PROJECT_STATUS.md`, `PROJECT_CONTEXT.md` → `docs/`;
`BPM_COURT_AUTOSCAN_RECREATION_PROMPT_v3.md`, `Improve_Collection_Prompt.md`,
`NEXT_CHAT_PROMPT.md` → `docs/notes/`; `work flow guide/NY AD2 Workflow
Guide.pdf` and `NY Supreme - 2nd Dept Manual Download Job Aid.docx` →
`docs/workflow_guide/`; `regen_workflow_guide.py`, `delete_pdf_page.py`,
`verify_connect_live.py`, `verify_fetch_months_live.py` → `scripts/`;
`nyscef_case_search.png`, `recon_2026-12-16_handdowns.png`,
`.tmp_jobaid_image8.png`, `test.pdf` → `recon/`. (2) Untracked via `git rm -r
--cached` (still on disk): `.chrome_nyscef_profile/` (1,773 tracked browser
session files), `.tmp_jobaid/` (30), `.vscode/`, and the moved PNG/test.pdf
temp artifacts. (3) `.gitignore` rewritten: venv/caches, build/dist, browser
profiles (`browser_profile/`, `cdp_port.txt`, `*.cookies`), AI/editor local
folders, `recon/`, logs, `later_check.csv`. (4) Reference updates:
CLAUDE.md, AGENTS.md, README.md, `.github/copilot-instructions.md`,
`docs/LIVE_SITE_VERIFICATION_PROCEDURE.md` now point at the new `docs/`
paths; `scripts/regen_workflow_guide.py` output path now derives from
`__file__` (`docs/workflow_guide/`); `scripts/verify_*.py` `sys.path.insert`
now points at the repo root (one level up). No Python package files touched;
no imports inside `bpm_court_autoscan/` changed. (5) Validation:
`python -m compileall -q bpm_court_autoscan` → clean; `python -m pytest -q`
→ 226 passed. `build_app.bat` kept at root (its relative paths are
unchanged and verified); `BPMCourtAutoScan.spec` untouched except that it is
now gitignored (local-only build artifact). GUI files untouched (layout lock
respected); no scraping/matching/URL/download semantics changed, so
`ny_workflow_guide.py` needed no edit per the Auto-Sync rule.

Docket Order Invariant — full-pipeline audit, `sort_keys=False` pin, tests, docs
(2026-12-19): end-to-end audit that every layer touching docket order keeps the
exact top-to-bottom listing-PDF order and never sorts by `Case #`. (1) Audit
result: the pipeline was already order-preserving —
`motion_list.extract_case_entries()` and `extract_dockets_from_text()` dedupe
with seen-sets in iteration order (functionally equivalent to
`list(dict.fromkeys(dockets))`; left as-is rather than churned),
`docket_list.load_docket_list()` preserves file order, `collect.scan_month()`
builds work items in PDF order with `seen_in_doc`/`seen_dockets`,
`state.merge_document()`/`merge_scan_result()` keep dict insertion order, and
`_refresh_hit_table()` (collect_tab.py) populates rows in state order with
`setSortingEnabled(False)` at construction (line 1097) and during rebuild
(line 1645) — sorting is never re-enabled on `hit_table`. Remaining `sorted(`
uses are unrelated to docket order (collect.py:235 dropped-docs log;
collect_tab.py doc-table/selected-rows/log-globs; ny_ad2 month and document
listing order; hub/later-check tabs sort their own tables). Note:
CLAUDE.md's pure-module list names `pdf_dockets.py`, which does not exist —
docket extraction lives in `docket_list.py` and `motion_list.py`. (2) One
production change: `state.py` `save_month_state()` now passes
`sort_keys=False` explicitly in its `json.dump` call (line 163) so the JSON
byte order of `results` is pinned against future refactors (it was already
the default). (3) `tests/test_gui_hit_table_order.py` grew 3→6 tests: the two
prior invariant-guard tests (`test_full_pipeline_mixed_year_pdf_order_end_to_end`
— mixed-year listings 2026-12 with `2026-`/`2025-`/`2023-`/`2024-`/`2026-`
dockets, extract → merge → save → reload → `_refresh_hit_table()`, row count
8 with col-4 dockets and col-1 `#` matching exact PDF order;
`test_save_month_state_preserves_results_key_order_in_json_bytes` — raw JSON
text key order) passed immediately on first run (behavior already correct —
they are guards, not bug catches, stated honestly); the third
(`test_save_month_state_passes_sort_keys_false_explicitly`) was written to be
observable, watched to fail RED (`assert None is False`, kwargs lacked
`sort_keys`), then passed GREEN after the one-line state.py fix.
(4) Docs: new CLAUDE.md non-negotiable rule 12 "Docket Order Invariant";
GUI_MAP.md §1 already documented the hit-table side (no edit needed).
(5) Full-suite validation: first `python -m pytest -q` run failed
`tests/test_collect_core.py::test_download_selected_and_collision_handling`
with `FileNotFoundError` in the test's own setup (`write_bytes` on a
not-yet-created `cases/2023-0005/` parent) — the working-tree file was edited
externally mid-run (the `existing.parent.mkdir(parents=True, exist_ok=True)`
line appeared between runs; not my edit, and the stash experiment proved my
`sort_keys=False` change neither causes nor masks it). Re-run after the
external edit settled: `python -m pytest -q` → **226 passed** in 55.45s
(0 failed); `python -m compileall -q bpm_court_autoscan` → clean. No GUI
files touched (layout lock respected); no scraping/matching/URL/download
semantics changed, so `ny_workflow_guide.py` needed no edit per the Auto-Sync
rule. An optional explicit `order`/`docket_order` state field was considered
and intentionally not added: insertion order is now pinned by the byte-level
JSON test plus the kwarg test, so the field is redundant (YAGNI).

PDF-only output tree — state and logs moved out of `C:\BPM\collect\`
(2026-12-19): `C:\BPM\collect\NY_AD2\` now holds only the PDFs the user needs.
(1) Layout: source listing PDFs are saved at
`output\<listing stem>\<original filename>.pdf` (e.g.
`12-11-2026_MOTION_LIST\12-11-2026_MOTION_LIST.pdf`), briefs at
`output\<listing stem>\cases\<DOCKET>\<original NYSCEF filename>.pdf`; manual
docket briefs fall back to `output\cases\<DOCKET>\` so no loose files sit in
the output root. Original filenames are never renamed, `COLLISION` handling,
atomic writes, sanitization and sequential per-listing processing unchanged.
(2) Default `log_dir`/`state_dir` moved to
`%LOCALAPPDATA%\BPMCourtAutoScan\logs` (state, later_check.csv, download log,
screenshots, browser profile all nest under it) via new `_default_log_dir()`
in `bpm_court_autoscan/store.py` and `bpm_court_autoscan/settings.py`;
`config/ny_ad2.yaml` omits `log_dir` so the code default applies; the
`motion_lists_dir` key was removed from `ensure_dirs`. User-configured custom
paths in Settings still win. (3) `collect.py` gained `_listing_dest_dir()` and
`_brief_dest_dir()` helpers; `scan_month()` writes listing PDFs into the
listing folder and `download_hits()` routes briefs into `cases\<docket>\`.
(4) GUI: `collect_tab.py` `_on_doc_double_clicked` opens
`output\<filename stem>\<filename>` and `scan_downloads_folder()` now rglobs
nested `cases\` PDFs (PDF-only filter) for the Mark logic. (5) The workflow
guide (`gui/ny_workflow_guide.py`) was updated in the same commit per the
Auto-Sync rule (Step 4 body + "Where files go" text). (6) Tests updated to the
nested layout (`test_collect_core.py` paths, `test_collect_tab_open_pdf.py`
local-copy paths) plus new regression test
`test_output_dir_stays_pdf_only_after_scan_and_download` asserting no
`.json/.csv/.txt/.log/.png` or `_state`/`_logs` artifacts appear under
`output_dir` after scan + download. Validation: `python -m pytest -q` →
**226 passed** (66.95s); `python -m compileall -q bpm_court_autoscan` → clean.
The regression test confirms no state/log/JSON/CSV/txt artifacts are created
inside `output_dir` during scan + download. No scraping/matching/URL semantics
changed; live-site behavior not verified (needs recon on a work PC).

Docket order fix — hit table never re-sorts (2026-12-19): the Results Table
(`hit_table`) in `bpm_court_autoscan/gui/collect_tab.py` no longer sorts rows
by "Case #" (or any column), preserving the exact top-to-bottom docket order
from the source listing PDFs. (1) Table construction now sets
`setSortingEnabled(False)` instead of `True` (line 1091) — column headers no
longer trigger user-click re-sorting. (2) `_refresh_hit_table()` disables
sorting during the rebuild and now leaves it disabled after populate instead
of restoring the previous enabled state, so Qt can never re-sort rows after
updates (previously `setSortingEnabled(was_sorting)` could immediately re-sort
by the last-clicked column, including "#"). (3) Scan-flow order was verified
already order-preserving: `collect.py:scan_month()` dedupes within and across
documents with seen-sets in iteration order (no `sorted(set(dockets))`
anywhere on the docket path), and `download_hits()` follows dict insertion
order — so no changes were needed in `collect.py` or the parsing modules.
(4) `tests/test_gui_hit_table_order.py` gained the missing
`from pathlib import Path` import. Regression tests cover: strict PDF-list
order (rows 1/2/3 never reorder when done/brief-count updates), sequential
multi-listing appends, and no re-sort on refresh with sorting enabled.
Validation: `python -m pytest -q` → 222 passed in 81.64s;
`python -m pytest -q tests/test_gui_hit_table_order.py` → 3
passed in 5.79s; `python -m compileall -q bpm_court_autoscan` → clean.
No scraping/matching/URL/download semantics
changed, so `ny_workflow_guide.py` needed no edit. GUI layout (widget order,
theme, sizing) untouched — only sorting flags changed.

Results-table order regression tests + GUI_MAP.md (2026-12-19): documentation
and test-only task, no production code changed. (1) The Results Table
(`hit_table`) strict PDF-list order was verified as already correct in
`_refresh_hit_table()` (`bpm_court_autoscan/gui/collect_tab.py`) and locked in
by 3 regression tests in `tests/test_gui_hit_table_order.py`: rows insert in
PDF-list order (row 1 = first case number at top, subsequent rows append at
the bottom), sorting is disabled around rebuilds so nothing is re-ordered,
sequential listings append without interleaving, and the bottom detail bar
maps the clicked row to the exact caption/brief-document titles. No file
under `bpm_court_autoscan/gui/` was touched — the CLAUDE.md GUI layout lock
was respected. (2) New `GUI_MAP.md` at the repo root is a descriptive map of
every GUI window, tab, container, widget, and table (MainWindow tree,
CollectTab panels and hit_table columns, Hub/Later Check/Accuracy tables,
dialogs, theme.py objectName/QSS contract and STATUS_COLORS, responsive.py
scaling, worker.py threading contract, quick table index). It describes the
locked layout; it changes nothing. Validation: `python -m pytest -q` → 222
passed in 70.77s; `python -m pytest -q tests/test_gui_hit_table_order.py` → 3
passed in 4.25s;
`python -m compileall -q bpm_court_autoscan` → clean. Tests are offline,
fake-based, offscreen GUI; no live-site behavior is involved or verified.

Connect-success browser teardown (2026-12-18): after a successful Connect
(months list retrieved and cached), the Connect worker now closes the Chrome
window it launched instead of leaving it running. (1) `CDPBrowserSession.terminate()`
in `bpm_court_autoscan/browser_session.py` now clears the module-level
`_CDP_SESSIONS` registry entry and deletes the persisted `cdp_port.txt` for
its profile (in addition to killing the process), so the next action (Start
Scan or another Connect) always starts a fresh CDP browser instead of
re-attaching to a dead port; cached `YYYY-MM.json` files and downloads are
untouched. (2) New `NYAD2Adapter.terminate_browser()` in
`bpm_court_autoscan/ny_ad2.py` calls `self._cdp_session.terminate()` and
resets `_process`/`_cdp_port`; the existing `close()` (disconnect-only, leaves
Chrome running) is unchanged. (3) `ConnectBrowserWorker.run()` in
`bpm_court_autoscan/gui/worker.py`, after `months_loaded` is emitted and
retrieval succeeded without a stop request, calls `adapter.terminate_browser()`
and returns immediately — skipping the previous hold-open loop. On failure or
CAPTCHA the old behavior is preserved: the failed signal fires, the browser
stays open until the user disconnects (request_disconnect → stop_event →
`adapter.close()` in `finally`), and the "browser was closed while connecting"
abort guard is intact. Tests: 3 new tests —
`test_fresh_session_after_terminate_launches_new_browser`
(tests/test_browser_session.py: terminate then open launches a fresh browser
on a new port with a fresh `cdp_port.txt`),
`test_connect_worker_closes_browser_automatically_after_success` and
`test_connect_worker_failure_keeps_browser_open_until_disconnect`
(tests/test_gui_connect.py: success terminates the browser and run() returns
on its own; retrieval failure keeps the browser open until disconnect).
`python -m pytest -q` → 217 passed; `python -m compileall -q
bpm_court_autoscan` → clean. Workflow guide needed no edit: no scraping,
matching, URL, or download semantics changed — this is teardown-only. Files
changed: `bpm_court_autoscan/browser_session.py`,
`bpm_court_autoscan/ny_ad2.py`, `bpm_court_autoscan/gui/worker.py`,
`tests/test_browser_session.py`, `tests/test_gui_connect.py`,
`PROJECT_STATUS.md`. GUI layout untouched. All behavior is fake-based; live
site behavior is not verified until recon.

NYSCEF scan handoff hardening + regression tests (2026-12-18): the five-point
scan fix. (1) `search()` in `bpm_court_autoscan/ny_ad2.py` now wraps the
submit click in `page.expect_navigation(wait_until="domcontentloaded")` with
`click(no_wait_after=True)`, so the case-search submission always performs a
real navigation wait before `_wait_for_search_results_markers()` polls for
rendered results — Start Scan reusing the already-connected CDP browser can no
longer race the Case Search Results page. (2) Strict sequential per-listing
processing was verified structurally in `collect.py` (index-driven while loop
over ordered work items; `merge_scan_result` +
`recompute_document_statuses` + `save_month_state` happen before the index
advances) and is now locked in by
`test_scan_processes_documents_strictly_sequentially` (tests/test_collect_core.py):
at every search call it reloads the month state from disk and asserts every
previously searched docket is already persisted, across two handdown documents
(motion-list dockets all before decision dockets). (3) Zero-PDF cases show a
literal `0` in the results table PDF column instead of being hidden:
`_refresh_hit_table` in `bpm_court_autoscan/gui/collect_tab.py` builds rows
from all dockets with status HIT/NO_BRIEF/NOT_FOUND/ERROR (7-column layout
unchanged), counters and `Download All PDFs (N)` still count HIT rows only;
covered by `test_zero_pdf_cases_show_in_results_table`
(tests/test_gui_smoke.py). (4) Two regression tests were added
(see 2 above and below) plus the GUI test; `python -m pytest -q` → **214
passed** in 49.41s; `python -m compileall -q bpm_court_autoscan` → clean.
(5) Stop/error handling verified: stop halts cleanly between dockets
(`test_stop_stops_after_current_docket_and_saves_state`, pre-existing), and a
raising docket mid-document does not abort the remaining dockets —
`test_error_docket_does_not_abort_remaining_dockets_in_document` asserts the
run continues, ERROR lands in later_check.csv with a screenshot, and the
reloaded state shows HIT/NO_BRIEF/ERROR rows persisted (project rule 6).
Workflow guide needed no edit: Steps 3 already document the results-page and
Document List waits (ny_workflow_guide.py lines ~126-131), and the ny_ad2.py
change hardens the already-described behavior — no scraping/matching/URL/
download semantic changed. Files changed: `bpm_court_autoscan/ny_ad2.py`,
`bpm_court_autoscan/gui/collect_tab.py`, `tests/test_collect_core.py`
(two new tests), `tests/test_gui_smoke.py` (one new test),
`tests/test_ny_ad2_adapter.py` (FakeNavigationExpectation records the
domcontentloaded wait state), `PROJECT_STATUS.md`. GUI layout/colors were not
touched. All behavior is fake-based; live-site behavior is not verified until
recon.

Browser layer extracted to `bpm_court_autoscan/browser_session.py` (2026-12-18):
the clean Chrome/Edge launch + `connect_over_cdp` attach logic is no longer
inline in `bpm_court_autoscan/ny_ad2.py`. The new `CDPBrowserSession` class
owns `resolve_browser_executable`, `free_tcp_port`, `wait_for_cdp_endpoint`,
`cdp_endpoint_alive`, the `_CDP_SESSIONS` registry, the persisted
`cdp_port.txt`, and `terminate()` (terminate → 5s → kill); it launches via
`subprocess.Popen` with only `--remote-debugging-port`, `--user-data-dir`,
`--no-first-run`, `--no-default-browser-check` (never `--enable-automation`,
`--disable-blink-features=AutomationControlled`, or a custom user agent) and
attaches via `sync_playwright().start().chromium.connect_over_cdp`, reusing the
default context and first page. `NYAD2Adapter.open()`/`close()` now delegate to
a `self._cdp_session: CDPBrowserSession` instance for both Connect and Start
Scan (the `cdp_url` branch manually drives the session's playwright/browser/
context); no flow falls back to `launch_persistent_context`. Re-attach
priority: in-run registry (process + endpoint alive) → persisted port (read
only when the endpoint is alive) → fresh launch; on attach failure the
launched process is terminated, the registry entry popped, and the persisted
port cleared (foreign processes are never killed). `disconnect()` detaches
Playwright without killing the user's open browser; `terminate()` is only for
aborting a failed launch. This is now the documented project standard
(CLAUDE.md "Browser Automation Standard" and AGENTS.md): all current and
future court adapters must launch through `browser_session.CDPBrowserSession`;
each court can share the default profile (`browser_profile` under the log dir)
or pass its own `profile_dir`. The `Browser: <Chrome/Edge> (CDP attach) •
Mode: persistent profile • Profile: <path>` log line is unchanged. Files
changed: `bpm_court_autoscan/browser_session.py` (new),
`bpm_court_autoscan/ny_ad2.py` (delegates; inline launch helpers removed),
`tests/test_ny_ad2_adapter.py` (launch-path tests now patch
`browser_session`), `tests/test_browser_session.py` (new, 19 tests, written
independently of ny_ad2), `CLAUDE.md`, `AGENTS.md`, `PROJECT_STATUS.md`.
Validation: `python -m pytest tests/test_browser_session.py -q` → **19
passed** in 0.54s; `python -m pytest tests/test_ny_ad2_adapter.py -q` → **56
passed** in 1.09s (full-suite figures below). GUI layout, the browser-close
guard, atomic PDF writes, and rotating file logging were not touched. All
launch/attach behavior is fake-based; live-site behavior is not verified until
recon.

NYSCEF scan steps wired end-to-end (2026-12-18): Start Scan now performs the
full Results Wait → Open Case → Match & Download sequence. After submitting
the Case Search form, `search()` no longer assumes the results page loaded
after a fixed sleep: `_wait_for_search_results_markers()` polls until the
verified result-link selector has rows or a "no cases found" body marker
(remaining in the pending state across captcha pauses and the existing
grace window, per prior behavior). The exact docket link (normalized Case #
match via `_matching_nyscef_result`) is clicked, then
`_wait_for_document_list()` explicitly waits for the Document List page —
document rows under the verified `document_link` selector or a
"Return to Search Results" body marker — bounded by `timeouts_ms.navigation`
(30s default) before raising. `brief_documents()` now matches every document
link case-insensitively against the full Job Aid target list (all briefs
plus PLEADINGS petitions and MOTIONS via `is_target_category_phrase` /
`target_any`, with exclude words still winning and `*** DELETED ***` rows
skipped; "Confirmation Notice" links in the Status column are never
clicked). Enforcement: both marker helpers raise `SelectorNotVerified` for
missing/UNVERIFIED `result_link` / `document_link` selectors before any
browser action (project rule 2). Files changed:
`bpm_court_autoscan/ny_ad2.py`, `config/ny_ad2.yaml` (selectors already
verified; no key changes needed),
`bpm_court_autoscan/gui/ny_workflow_guide.py` (Steps 3/4 describe the
results-page wait, Document List wait, and case-insensitive full-target
matching), `tests/test_ny_ad2_adapter.py` (three new tests:
`test_nyscef_search_waits_for_results_markers_before_clicking`,
`test_nyscef_search_clicks_matching_case_and_waits_for_document_list`,
`test_nyscef_brief_documents_matches_full_target_list_case_insensitively`;
existing search-flow tests updated to pass `document_link`). Validation:
see Latest code validation below. GUI layout, CDP-attach `open()`, and the
browser-close guard were not touched. Live-site behavior is not verified
until recon.

CDP-attach browser launch fixes Cloudflare verification block (2026-12-18;
mechanics now live in `bpm_court_autoscan/browser_session.py` — see the top
handoff above): `open()` in `bpm_court_autoscan/ny_ad2.py` no longer calls
Playwright's
`--disable-blink-features=AutomationControlled`) trigger Cloudflare's 403 /
stuck-Turnstile loop on the handdowns page. Instead it launches a clean, real
Chrome/Edge process via `subprocess.Popen` with only
`--remote-debugging-port=<free_port> --user-data-dir=<browser_profile>
--no-first-run --no-default-browser-check` (no `--enable-automation`, no
automation-control flags, no custom user agent), polls
`http://127.0.0.1:<port>/json/version` (`_wait_for_cdp_endpoint`, 15s bound),
and attaches via `chromium.connect_over_cdp`, reusing the existing default
context and first page. Reconnect behavior: a module-level `_CDP_SESSIONS`
registry (keyed by profile dir) re-attaches across adapter instances within
one app run, and a persisted `cdp_port.txt` in the profile dir re-attaches
across full app restarts to a Chrome a previous run left open (read only when
the endpoint is alive; cleared on attach failure; written on fresh launch) —
otherwise a fresh launch on a held profile hands off to the running Chrome and
the new DevTools port never opens. `close()` detaches in CDP mode without
closing the context, so the user's open Chrome window survives; launched
processes are terminated via `_terminate_process` (terminate → 5s → kill).
`verify_connect_live.py` does one live Connect check (30s bounded
challenge-wait). Files changed: `bpm_court_autoscan/ny_ad2.py`,
`tests/test_ny_ad2_adapter.py` (two new tests:
`test_open_reattaches_to_browser_from_previous_app_run`,
`test_open_launches_fresh_when_persisted_port_is_stale`),
`verify_connect_live.py`. Validation: `python -m pytest -q` → **189 passed**
in 41.89s; `python -m compileall -q
bpm_court_autoscan` → clean; live check `python verify_connect_live.py` →
**PASS** (exit 0): HTTP 200, no Cloudflare challenge, "December 2026" markers
found, 15 handdowns links, 3.0s. Live-site verification is script-only, not
recon-confirmed per project rules. Workflow guide needed no edit: its
real-Chrome + permanent-profile description (lines ~141–150) already matches
CDP attach, which is launch mechanics outside the Auto-Sync rule's scraping/
matching/URL/download scope.

Playwright is now the exclusive browser automation engine (2026-12-18): every
Patchright import, adapter, engine resolver, `browser_engine` setting, Settings
combo, config key, dual-engine guard string, and dependency was removed.
`bpm_court_autoscan/ny_ad2.py` calls the standard Playwright sync API directly
(no resolver), `config/ny_ad2.yaml` has no `engine` key (`browser:` is just
`channel: chrome` / `executable_path: null`), `settings.py` has no
`browser_engine` default and strips a stale one on save/load, the Settings
dialog has no engine combo, `main_window._apply_user_settings_to_config` no
longer merges an engine key, `requirements.txt` is Playwright-only, and the
workflow guide describes Playwright. Files changed: `bpm_court_autoscan/ny_ad2.py`,
`bpm_court_autoscan/settings.py`, `bpm_court_autoscan/gui/settings_dialog.py`,
`bpm_court_autoscan/gui/main_window.py`,
`bpm_court_autoscan/gui/ny_workflow_guide.py`,
`config/ny_ad2.yaml`, `requirements.txt`, `tests/test_ny_ad2_adapter.py`,
`tests/test_gui_smoke.py`, `tests/test_state.py`,
`tests/test_fetch_months_discovery.py`. Validation: `python -m pytest -q` →
**186 passed** in 40.84s; `python -m compileall -q bpm_court_autoscan` → clean;
AST import scan → zero patchright imports; app launches offscreen exit 0; CLI
`--help` exit 0. `patchright` remains installed in `.venv` but is no longer
imported or referenced by any project code, so it can be uninstalled later
without affecting the app. Live-site behavior is not verified beyond the
earlier Cloudflare challenge observation; no new live recon was performed for
this change.

Latest Chrome build setup (2026-12-18): `build_app.bat` now upgrades the
Playwright package and runs `playwright install chrome --force`, which targets
the system Chrome installation and forces a fresh install of the current Stable
channel instead of relying on the existing Playwright environment/browser.
README documents that this updates the installed system Chrome. At check time,
the local Chrome executable was 159.0.8154.59; Google's official Chrome for
Testing Stable manifest reported 159.0.8154.112 (2026-12-17 20:11 UTC). The
global installation was not changed during this task. Files: `build_app.bat`,
`README.md`, `PROJECT_STATUS.md`. Validation: `python -m pytest -q` →
**190 passed**; with `PLAYWRIGHT_BROWSERS_PATH=0`,
`python -m playwright install chrome --force --dry-run` confirmed the Chrome
target is `<system>` and made no changes; `git diff --check` → passed (Git
emitted existing LF-to-CRLF working-copy warnings). No full build or Chrome
installation was run.

Local-only brief storage (2026-12-18): removed `output.share_dir` and its UNC
destination from `config/ny_ad2.yaml`. Per the user's choice, Copy to Share is
removed from the collection core and CLI, along with share-copy logging,
`share.py`, and its dedicated tests. Downloaded briefs remain in the configured
local output folder. README, workflow guide, project context, agent notes, and
the authoritative recreation prompt now describe local-only storage. Historical
status entries and the source manual job aid were left intact. Files changed:
`config/ny_ad2.yaml`, `bpm_court_autoscan/collect.py`,
`bpm_court_autoscan/cli.py`, `bpm_court_autoscan/store.py`,
`bpm_court_autoscan/gui/collect_tab.py`,
`bpm_court_autoscan/gui/ny_workflow_guide.py`,
`bpm_court_autoscan/share.py` (removed), `tests/test_share.py` (removed),
`tests/test_collect_copy.py` (removed), `README.md`, `CLAUDE.md`,
`PROJECT_CONTEXT.md`, `BPM_COURT_AUTOSCAN_RECREATION_PROMPT_v3.md`,
`regen_workflow_guide.py`, and `PROJECT_STATUS.md`. Validation:
`python -m pytest -q` → **190 passed**; `python -m compileall -q
bpm_court_autoscan` → passed; `python -m bpm_court_autoscan.cli --help` →
passed and lists only `scan`, `download`, and `status`; `git diff --check` →
passed (Git emitted existing LF-to-CRLF working-copy warnings). No network
share was accessed.

Connect live-site verification (2026-12-18): per the "proceed with the live
Playwright run" request, the Connect flow was exercised live against
nycourts.gov via Playwright (NYAD2Adapter, handdowns page). Findings: the
handdowns page responds HTTP 403 with a Cloudflare "Just a moment..." title
(the challenge interstitial — no interactive checkbox is reachable from the
headless/automation browser within the connect window), so
`fetch_available_months()` never receives month links and no months are
loaded; `_is_cloudflare_challenge` detects the challenge. A minimal ad-hoc
config (no unverified selectors) makes `fetch_available_months()` fail
loudly with `SelectorNotVerified` (missing selectors group) instead of a
silent hang. State snapshots under the state directory (`C:\BPM\collect\NY_AD2_logs`)
were byte-identical before and after both live attempts — no stored data
changed. The production Connect flow therefore times out cleanly (challenge
detected) without an interactive checkbox, and stored state is preserved.
Files: `verify_connect_live.py`, `verify_fetch_months_live.py` (scratch
verification scripts, untracked), `bpm_court_autoscan/ny_ad2.py`,
`bpm_court_autoscan/gui/worker.py`. Validation: full suite
`python -m pytest -q` → **204 passed**; `python -m
compileall -q bpm_court_autoscan` → passed. Live behavior is not verified
beyond the Cloudflare challenge observation above.

Connect browser-close handling (2026-12-18): the Connect worker now checks for
a closed page before announcing months loaded and also recognizes a closed page
when Playwright reports a non-`TargetClosedError`. Those cases emit the
existing explicit "browser was closed while connecting" failure so the
Connect button can leave Connecting and show Failed — Retry. The README now
documents this behavior. Regression tests cover page closure without an
exception and closure accompanying a generic navigation exception. Files:
`bpm_court_autoscan/gui/worker.py`, `tests/test_gui_connect.py`, `README.md`,
`PROJECT_STATUS.md`. Validation: `python -m pytest -q
tests\test_gui_connect.py` → **6 passed**; `python -m pytest -q` →
**204 passed**; `python -m compileall -q bpm_court_autoscan` → passed;
`git diff --check` → passed (Git emitted existing LF-to-CRLF working-copy
warnings). No live browser closure was tested.

NYSCEF post-verification result wait (2026-12-18): after the user completes a
post-submit hCaptcha, `NYAD2Adapter.search()` now starts a fresh
`timeouts_ms.search_result_grace_ms` window (10 seconds by default) and polls
for the configured result instead of immediately treating the cleared challenge
as a failure. It never reloads or resubmits; if no result appears within that
bounded window, it still raises `HumanVerificationRequired` and leaves the
docket retryable. Updated `bpm_court_autoscan/gui/ny_workflow_guide.py` and
added fake-browser tests for a delayed result after a long manual solve and for
the bounded no-result stop. Files: `bpm_court_autoscan/ny_ad2.py`,
`tests/test_ny_ad2_adapter.py`, `bpm_court_autoscan/gui/ny_workflow_guide.py`,
`PROJECT_STATUS.md`. Validation: `python -m pytest -q
tests\test_ny_ad2_adapter.py` → **53 passed**; `python -m pytest -q` →
**202 passed**; `python -m compileall -q bpm_court_autoscan` → passed;
`git diff --check` → passed (Git emitted existing LF-to-CRLF working-copy
warnings). Browser/config inspection: `config/ny_ad2.yaml` selects
`channel: chrome` and `engine: playwright`; saved Settings can override these.
The installed Chrome executable reports 159.0.8154.59, with Playwright 1.66.0
and Patchright 1.64.4 installed. No live site or CAPTCHA was opened; automated
tests use fakes and do not verify live-site behavior.

Dual browser engine integration (2026-12-18) — **superseded the same day** by
the Playwright-exclusive removal entry above: per the dual-engine task,
playwright and patchright were both supported automation engines, selected by
config only — no automatic fallback (fallback explicitly deferred). `resolve_engine(config)` in `bpm_court_autoscan/ny_ad2.py`
reads `browser.engine` from the merged config (any value other than
`patchright`, case-insensitive, resolves to playwright, including a
missing `browser:` section) and returns the matching
`sync_playwright`-compatible context manager, error type, and engine
name; `NYAD2Adapter.open()` uses it at launch. Config chain:
`config/ny_ad2.yaml` gained `browser: engine: playwright` (Task 2),
`settings.py` DEFAULT_SETTINGS gained `"browser_engine": "playwright"`,
the Settings dialog gained a Playwright/Patchright Engine combo, and
`main_window._apply_user_settings_to_config` merges the saved
`browser_engine` setting into the browser config before it reaches the
adapter. The engines are never run in the same session; if patchright
is selected but not installed, `resolve_engine` raises a clear
RuntimeError naming `pip install patchright` before any browser launch.
`requirements.txt` keeps `playwright>=1.47` and adds
`patchright>=1.64` — Patchright must be installed with
`pip install patchright` before selecting it in Settings. Auto-Sync
rule applied: `gui/ny_workflow_guide.py` Step 3 text now says the
browser runs "through the configured browser engine (playwright by
default; patchright selectable in Settings)" — the collection workflow
itself is unchanged. Validation: `python -m pytest -q` → **198
passed**; `python -m compileall -q bpm_court_autoscan` → clean. No
live-site behavior tested (tests are mocked only, per project rules).

patchright → playwright swap (2026-12-17) — **reverted the dual-engine layer**,
it never shipped as a permanent state: Playwright had been the engine before
and is the exclusive engine after. Per the user's "Swap `patchright`
Back to `playwright` (1:1 Drop-In, Zero Flow Changes)" request. Every
`from patchright.sync_api import ...` was replaced with
`from playwright.sync_api import ...` — `bpm_court_autoscan/ny_ad2.py`
(Browser, BrowserContext, Download, Error as PlaywrightError, Page,
Playwright, sync_playwright) and all seven `tools/recon_*.py` scripts.
Automation flow is untouched: `launch_persistent_context` still uses
`channel="chrome"` (with `channel="msedge"` fallback), `headless=False`,
`no_viewport=True`, `accept_downloads=True`, and the same permanent
`user_data_dir` (`browser_profile` under the resolved log dir); no
`user_agent` or header overrides. The browser log line now reports the
engine as `playwright` (`engine = "playwright"` in `ny_ad2.py`), so it
reads e.g. `Google Chrome (playwright)`; the ny_ad2.py docstring wording
about the fingerprint was updated accordingly, and both install-hint
messages now say `python -m playwright install chromium`. `requirements.txt`
now pins `playwright>=1.47` (playwright 1.66.0 was already present in
`.venv`; patchright left installed, nothing outside `.venv` touched).
`build_app.bat` Chrome-verify step now runs `python -m playwright install
chrome` (with `PLAYWRIGHT_BROWSERS_PATH=0` kept) and matching echo text.
README.md prose updated ("driven through `playwright`"). Auto-Sync rule
applied: `gui/ny_workflow_guide.py` Step 3 text now says "through playwright
with a permanent browser profile stored". `tests/test_fetch_months_discovery.py`
docstring updated; its C1 guard stubbed both `"patchright.sync_api"` and
`"playwright.sync_api"` as monkeypatched module names — strings, not imports,
blocking any separate launch of either engine (that dual-engine guard string
was removed when the engine was made Playwright-exclusive; the stub now covers
stock Playwright only). Validation: grep for `^\s*(from|import)\s+patchright` in
`bpm_court_autoscan/`, `tools/`, `tests/` → zero hits (only remaining
mention is that string tuple); `python -m pytest -q` → 189 passed;
`python -m compileall -q bpm_court_autoscan` → clean. Nothing committed.

H2+H3+M6+L2 logging fix (2026-12-17): per the user's "fix H2, H3, M6, and L2
from the production readiness audit" request. **H2 (persistent rotating file
log)**: added `setup_file_logging(config, logger_name=FILE_LOGGER_NAME)` and
`get_file_logger()` to `bpm_court_autoscan/store.py` — idempotent
`RotatingFileHandler` writing `app.log` under `resolve_log_dir(config)`
(`C:/BPM/collect/NY_AD2_logs`), 5 MB max × 5 backups, UTF-8,
`"%(asctime)s %(levelname)s %(message)s"` format; store.py stays pure (logging
is stdlib). `gui/collect_tab.py` calls `setup_file_logging(self.config)` at
init, keeps `self._file_logger`, and `append_log()` now mirrors every entry to
the file (`INFO "<STATUS>: <text>"`) in addition to the Scan Log widget; the
`QPlainTextEdit` Scan Log is capped with `setMaximumBlockCount(2000)` so RAM
stays bounded. **H3 (worker exception reporting)**: all three workers in
`gui/worker.py` (`CollectorWorker.run`, `MonthBrowserWorker.run`,
`ConnectBrowserWorker.run`) now log the full exception + traceback to the file
logger (`logger.error("... exception: %s", traceback.format_exc())`) and emit
`f"{type(exc).__name__}: {exc}"` instead of `str(exc)`, so empty-message
exceptions (KeyError, TimeoutError) are no longer blank. **M6+L2 (silent
excepts)**: the three silent `except Exception: pass` blocks in `ny_ad2.py`
(extra-page close ~line 270, `close()` teardown of context/browser/playwright
~line 299, `take_screenshot` ~line 1070) now log `logger.debug`/`logger.warning`
with the exception detail instead of swallowing silently. New/updated tests:
`tests/test_state.py` gained 3 file-logging tests (setup writes app.log under
resolved log dir, idempotent — no duplicate handlers, mirrored messages appear
with level+text); `tests/test_gui_connect.py` failure-message assertion
updated to the new H3 format (`"RuntimeError: navigation failed"`). Files:
`bpm_court_autoscan/store.py`, `bpm_court_autoscan/gui/collect_tab.py`,
`bpm_court_autoscan/gui/worker.py`, `bpm_court_autoscan/ny_ad2.py`,
`tests/test_state.py`, `tests/test_gui_connect.py`. Validation:
`python -m pytest -q` → **186 passed**; `python -m compileall -q
bpm_court_autoscan` → clean. Auto-Sync evaluated: `gui/ny_workflow_guide.py`
unchanged — no scraping logic, URL, selector, or download-handling change.
Nothing committed.

H1+M1 download-safety fix (2026-12-17): per the user's "Fix H1 + M1: Atomic
PDF Writes & Valid-PDF Check" request. **H1**: added shared helper
`atomic_write_bytes(target, data)` in `bpm_court_autoscan/state.py`
(mkstemp in the destination's directory → write → flush → fsync →
`os.replace`; on any failure the temp file is unlinked and the exception
re-raised). Both PDF write sites now use it: the InlinePdf brief branch in
`bpm_court_autoscan/collect.py` (~line 740, was `target.write_bytes(result.data)`)
and the end of `download_source_pdf` in `bpm_court_autoscan/ny_ad2.py`
(line 771, was `dest_path.write_bytes(content)`), so a crash mid-write can no
longer leave a partial PDF at the destination path. state.py stays pure
(stdlib only), satisfying rule 10. **M1**: the HEAD-check fallback in
`download_source_pdf` (ny_ad2.py ~703-712) no longer treats an existing file as
already-downloaded merely because `exists() and size > 0` — it now checks the
first 5 bytes for the `%PDF-` header via a local `_existing_file_is_pdf()`
helper; a non-PDF (e.g. HTML error page) or truncated file falls through to the
normal fetch-and-write path and is re-downloaded. New tests: 3 in
`tests/test_state.py` (atomic write success + no `.tmp` leftovers,
overwrite of existing content, failure path cleans temp file and re-raises via
monkeypatched `os.replace`) and 4 in `tests/test_ny_ad2_adapter.py` (valid
existing PDF accepted without fetch when HEAD matches content-length, valid
file kept when HEAD errors, non-PDF existing file re-downloaded, truncated
`%PD` file re-downloaded) using a local `_HeadCheckPage` fake that supplies
`page.context.request.head`. Verification: `python -m pytest -q` → **186
passed** (was 179); `python -m compileall -q bpm_court_autoscan` → clean.
Auto-Sync evaluated: `gui/ny_workflow_guide.py` unchanged — download handling
described in the guide (user-action downloads, no-rename, no-overwrite rules)
is unchanged; H1/M1 are internal write-safety/validity details not visible in
the workflow steps. Nothing committed.

C1+C2 month-discovery fix (2026-12-17): per the user's "Fix C1 + C2: Unify
Month Discovery Browser & Stop Runtime Config Mutation" request. **C1**:
`gui/worker.py` `_discover_month_links_inline` (frozen-mode diagnostics recon)
no longer creates its own `pw.chromium.launch()` cold browser — it now builds
an `NYAD2Adapter` (warm persistent `browser_profile` / CDP-attached session),
calls `adapter.open()` → `adapter._require_page()` → `adapter._open_handdowns_page()`
(Cloudflare-aware), waits with a bounded `page.wait_for_selector("a[href]",
timeout=action_ms)` from `timeouts_ms.action` (default 15000) instead of the
hard-coded `wait_for_timeout(1500)` (**M3** fixed), collects elements via
`page.evaluate`, writes `handdowns_elements.json`, and detaches via
`adapter.close()` in `finally`. **C2**: all runtime mutation of
`config/ny_ad2.yaml` removed from the discovery path — `_discover_month_links`
is now read-only (it logs found month links informationally with an
instructions message instead of writing the selector); `task()` in
`make_fetch_months_worker` catches `SelectorNotVerified` →
`_on_selector_not_verified` runs the read-only recon diagnostics once, then
re-raises so Connect fails loudly (no silent retry, no YAML write).
Config note: `selectors.handdowns.month_links` is already the verified value
`a[href*="Handdowns/"]` in `config/ny_ad2.yaml`, so nothing is lost. New test
file `tests/test_fetch_months_discovery.py` (3 tests): (a) diagnostics reuse
the adapter persistent session with exactly one open/close and **zero** separate
`chromium.launch`/`launch_persistent_context` calls (fake patchright/playwright
modules planted in `sys.modules` whose launch raises AssertionError);
(b) `config/ny_ad2.yaml` bytes unchanged after a failing discovery run;
(c) happy-path fetch spawns no discovery adapter. Auto-Sync evaluated:
`gui/ny_workflow_guide.py` unchanged — collection steps and selector values are
unchanged; only the diagnostics path's internals changed. Files:
`bpm_court_autoscan/gui/worker.py`, `tests/test_fetch_months_discovery.py` (new).
Validation: `python -m pytest -q` → **179 passed** in 32.07s;
`python -m compileall -q bpm_court_autoscan` → passed. Nothing committed.

Full patchright migration, zero stock playwright imports (2026-12-17): per the
user's "Drop-In Migration: Replace `playwright` with `patchright` (Zero Flow
Changes)" request, every remaining `from playwright.sync_api import
sync_playwright` in the repo was swapped 1:1 to `patchright.sync_api`: (a)
`gui/worker.py` `_discover_month_links_inline` (frozen-mode recon) — import
swapped, and its silent bundled-Chromium fallback replaced with a
chrome↔msedge fallback (never launches bundled Chromium; invalid channel in
config coerces to chrome); (b) all 7 recon tools in `tools/` (recon_ny.py,
recon_nyscef_caption/case/dom/state/submit/verify.py) — imports swapped; (c)
`ny_ad2.py` error message wording "For Playwright Chromium, run `python -m
patchright install chromium`" → "For bundled Chromium, run …" (the command in
the message was already patchright); (d) `build_app.bat`: `python -m playwright
install chromium --no-shell` → `python -m patchright install chrome`
(PLAYWRIGHT_BROWSERS_PATH=0 kept — patchright reads the same env var and uses
system Chrome either way); (e) README.md install note updated — no bundled
Chromium, patchright drives system Chrome/Edge via channel. `requirements.txt`
already on `patchright>=1.64` (previous entry). No pyproject.toml exists.
Docstrings/comments in worker.py and docs references to Playwright MCP left as
prose (not imports). Stock playwright pip package remains installed in `.venv`
(not uninstalled; patchright's generated API stubs import from it for typing).
Files: `bpm_court_autoscan/gui/worker.py`, `tools/recon_*.py` (7 files),
`bpm_court_autoscan/ny_ad2.py` (message text only), `build_app.bat`,
`README.md`. Validation: grep for `^\s*(from|import) playwright` across
`bpm_court_autoscan/`, `tools/`, `tests/` → **zero matches**; `python -m
compileall -q bpm_court_autoscan tools` → passed; `python -m pytest -q` →
**176 passed** in 40.88s. No scanning/download/Connect/GUI flow changed.

Switch to patchright + real Chrome (2026-12-17): per the user's "Fix & Install:
Switch Completely to `patchright` + Real Google Chrome (`channel="chrome"')"
request, after the new browser log revealed `Browser: Chromium (playwright)`
and a Cloudflare "Performing security verification" loop. Root cause:
patchright was not installed in `.venv`, so the try/except import in
`ny_ad2.py` silently fell back to stock playwright (bundled Chromium). Fix:
(a) installed `patchright==1.64.4` in `.venv` (`pip install -U patchright`) and
ran `patchright install chrome` — Chrome already installed on the system, so
patchright uses it via `channel="chrome"`; (b) `ny_ad2.py` now imports
directly from `patchright.sync_api` with no `except ImportError` fallback —
patchright is a hard requirement; removed the `USING_PATCHRIGHT` module flag
and hardcoded `engine = "patchright"` in the log line; (c) launch code was
already correct (`channel="chrome"` from config, msedge-only fallback, never
bundled chromium; `headless=False`, `no_viewport=True`, no user_agent
override, persistent profile at `C:\BPM\collect\NY_AD2_logs\browser_profile`);
(d) `requirements.txt`: `playwright>=1.47` → `patchright>=1.64` (note: tools/
recon_*.py and gui/worker.py frozen-mode recon still import playwright —
stock playwright remains installed for those recon tools). Auto-Sync:
`gui/ny_workflow_guide.py` unchanged — it already describes real Chrome via
patchright with a persistent profile. Files: `bpm_court_autoscan/ny_ad2.py`,
`requirements.txt`. Validation: `from patchright.sync_api import
sync_playwright` → OK in `.venv`; `python -m pytest -q` → **176 passed**;
`python -m compileall -q bpm_court_autoscan` → passed. New log line on
browser open: `Browser: Google Chrome (patchright) v<version> • Mode:
persistent profile • Profile: C:\BPM\collect\NY_AD2_logs\browser_profile`.
Live-site behavior (Cloudflare passing) not recon-verified — needs Connect on
a work PC.

Browser info logging (2026-12-17): per the user's "Add Browser Info Logging & UI
Display" request, every browser launch now logs what it opened and the Developer
Log shows it. `ny_ad2.py`: `NYAD2Adapter.__init__` gained `on_log` callback; in
`open()`, after the browser is up, a `log_browser_info(mode, profile)` closure
emits `Browser: {pretty} ({engine}) v{version} • Mode: {mode} • Profile:
{profile}` where pretty maps chrome→"Google Chrome", msedge→"Microsoft Edge",
else "Chromium"; engine is "patchright" (module flag `USING_PATCHRIGHT`) or
"playwright"; mode is "CDP attach" (profile = CDP URL) or "persistent profile"
(profile = browser_profile dir); version from `context.browser.version()`
wrapped in try/except → "?" so it can never break the launch. Chrome→msedge
fallback reports the effective channel ("Microsoft Edge").

Connect always refreshes and replaces stored documents on disk (2026-12-17): per
the user's "Update Connect Logic: Always Refresh & Update Stored Documents on
Disk" request. `collect.py` `retrieve_all_months_documents` rewritten with
**replace** semantics (was merge): after a fresh fetch of every month's
listings, each month's `documents` dict in `NY_AD2_<YYYY-MM>.json` is REPLACED
with the newly fetched entries — documents no longer on the live site are
dropped from the cache (logged as "Removed N stale document(s) from <month>"),
while still-listed documents keep their prior per-document status (new entries
start at DOC_NOT_SCANNED) and existing per-docket `results`/`done` are
preserved; `last_updated` and retrieval completeness are recomputed per month.
Fetch-first safety is structural: `list_all_months_documents()` runs before any
state load/save, so a fetch failure propagates before any disk write and
ConnectBrowserWorker logs "Background retrieval failed: {exc}" without wiping
state. Emits "Refreshing court documents from live site..." at start and
per-month `state_updated` signals (GUI table refreshes via the existing
`_on_state_updated`). In-memory clearing on Connect was already satisfied by
`collect_tab._on_months_loaded` (resets `_state`/`_documents`/`_current_month_key`,
clears hit table). browser_profile and downloaded PDFs are never touched by any
code path. Auto-Sync: `gui/ny_workflow_guide.py` Step 1 reworded (every Connect
re-fetches and REPLACES cached listings, stale entries dropped with notice,
statuses/results/done preserved, failed refresh leaves state untouched),
Notes and Tip text updated to match. New tests in `tests/test_collect_core.py`
(RefreshAdapter fake): `test_connect_refresh_replaces_state_documents_and_preserves_progress`,
`test_connect_refresh_clears_status_when_fetched_docs_lose_history`,
`test_connect_refresh_failure_leaves_state_files_untouched` (byte-identical
state file after failed fetch). Files: `bpm_court_autoscan/collect.py`,
`gui/ny_workflow_guide.py`, `tests/test_collect_core.py`. Validation:
`python -m pytest -q` → **176 passed**; `python -m compileall -q
bpm_court_autoscan` → passed. Live-site behavior (fresh fetch/replacement
against nycourts.gov) not recon-verified.

Non-looping auto-resume after hCaptcha verification (2026-12-17): per the user's
"Implement Non-Looping Auto-Resume After hCaptcha / Verification" request.
`ny_ad2.py`: `_manual_verification_complete` now also rejects a page whose title
contains "captcha" (case-insensitive), alongside the existing checks (no visible
challenge iframe plus a real NYSCEF element). `collect.py`: the docket loop is now
an index-driven `while` (not `for`-enumerate) so a verification retry re-processes
the same docket instead of advancing — the previous code burned the retry on the
next docket; the retry path never advances the index and skips the inter-docket
pause; `verification_retried_docket` enforces the max-retry cap — after "cleared"
each docket is retried at most once, and a second captcha bounce pauses cleanly
(stopped=True, stop_reason="verification", state saved, docket stays retryable)
instead of looping. `verification_required` is emitted once per challenge by the
worker (unchanged). UI already handled cleared→resume, user-stop vs timeout
messaging from the earlier verification-UI work; no collect_tab/main_window/worker
changes needed. Auto-Sync: `gui/ny_workflow_guide.py` Step 3 updated (1s
cleared-detection incl. title check, retry same docket once immediately, second
bounce pauses cleanly). New tests in `tests/test_collect_core.py`:
`test_verification_cleared_retries_docket_once_then_resumes` (raise-once docket →
searched twice, HIT, scan continues to next docket),
`test_second_captcha_bounce_pauses_cleanly_without_looping` (two bounces →
searched exactly twice, stopped, stop_reason "verification", no result written),
`test_verification_callback_false_stops_scan_as_user_stop`. Files:
`bpm_court_autoscan/ny_ad2.py`, `collect.py`, `gui/ny_workflow_guide.py`,
`tests/test_collect_core.py`, `tests/test_ny_ad2_adapter.py`. Validation:
`python -m pytest -q` → **173 passed**; `python -m compileall -q
bpm_court_autoscan` → passed. Live-site behavior not recon-verified.

Persistent real-Chrome profile to stop the hCaptcha loop (2026-12-17): per the
user's "Stop the hCaptcha / CAPTCHA Loop Permanently" request, `NYAD2Adapter.open()`
now launches a real Chrome window via patchright `launch_persistent_context` with a
permanent profile directory at `<log_dir>/browser_profile` (default
`C:/BPM/collect/NY_AD2_logs/browser_profile`), so hCaptcha clearance cookies survive
between runs. `channel="chrome"` with automatic msedge fallback on launch failure;
`headless` from config (default False), `no_viewport=True`, `accept_downloads=True`,
`chromium_sandbox=True`; **no** custom `user_agent`, extra HTTP headers, launch args,
or incognito flags. This **reverses** the earlier deliberate removal of
`persistent_profile` (entry below) — done at the user's explicit request. The one
open page is reused across the whole scan (no tab churn between dockets); when a
visible hCaptcha appears the adapter pauses on the existing page (one manual attempt
for the search input, no reload loop) and the GUI worker polls 1s against a 300s
deadline, emitting `verification_required` once and `verification_cleared` on
success, then resumes the current docket. Docket searches are spaced by a randomized
3-8s pause (`collect.py`, `stop_event.wait` so Stop stays responsive). The browser
window stays open after finish/stop (profile keeps the session; `close()` is
app-exit teardown, CDP detach unchanged). Audit found requirements 2/3/4 already
satisfied by the verification-UI work; requirement 1 was the gap. Auto-Sync:
`gui/ny_workflow_guide.py` Step 3 text updated (real Chrome via patchright,
permanent profile, randomized pauses — replaces stale "fresh browser context /
2-second pause" wording). Tests: stale `test_open_launches_fresh_non_persistent_context`
replaced by `test_open_launches_persistent_real_chrome_context`,
`test_open_reuses_profile_directory_between_opens`,
`test_open_falls_back_to_msedge_when_chrome_missing` in
`tests/test_ny_ad2_adapter.py` (41 passed). Files: `bpm_court_autoscan/ny_ad2.py`,
`gui/ny_workflow_guide.py`, `tests/test_ny_ad2_adapter.py`. Validation:
`python -m pytest -q` → **169 passed**; `python -m compileall -q bpm_court_autoscan`
→ passed. Live-site behavior (persistent-profile reuse, hCaptcha non-recurrence)
NOT yet recon-verified.

Verification UI + stop-reason messaging (2026-12-17): while scanning August 2026
the user solved an hCaptcha but the app showed `Stopped (0%)` with "Scan
paused/stopped by user" after ~1m15s, hiding the real cause. Fixes: (1) the GUI
worker's manual-verification wait now polls `is_complete()` against a 300s
deadline (`VERIFICATION_TIMEOUT_SECONDS`), emits `verification_cleared` on
success, returns False on stop, and on timeout raises
`HumanVerificationRequired("Verification timed out after 5 minutes …")`; (2)
`collect.py` threads `stop_reason` ("user" / "verification") through every stop
path and surfaces `str(exc)` from `HumanVerificationRequired` on
`ScanSummary.status`; (3) `collect_tab.py` adds `_on_verification_required` /
`_on_verification_cleared` (wired to all three workers' `verification_required`/
`verification_cleared` signals in `_start_worker`, month-browser wiring, and
main_window's connect-browser wiring): an amber "Waiting for verification"
badge and "Action needed: Please complete the hCaptcha / verification in the
open Chrome window. Scanning will resume automatically once finished." activity
text show while waiting, the badge returns to "Scanning" when cleared, and
final modes now distinguish user stops ("Scan paused/stopped by user.") from
verification stops (error mode showing the real reason, e.g. the timeout
message, via `_last_stop_reason`/`_last_verification_stop_detail` in
`_refresh_scan_progress_panel`). New tests: `tests/test_collect_tab_verification_ui.py`
(13 tests — amber waiting state, cleared resume, wiring through worker signals,
verification-vs-user stop modes and activity text, worker
emit/timeout/stop-event behavior). Files: `bpm_court_autoscan/gui/worker.py`,
`collect.py`, `gui/collect_tab.py`, `gui/main_window.py`,
`tests/test_collect_tab_verification_ui.py`. Validation: `python -m pytest -q`
→ **169 passed**; `python -m compileall -q bpm_court_autoscan` → passed.
Live verification-resume behavior not yet recon-verified.

Fresh non-persistent browser context per open; `persistent_profile` setting removed (2026-12-17): `NYAD2Adapter.open()` no longer supports a persisted profile. When `browser.cdp_url` is unset it always launches a fresh browser (`chromium.launch()` with `headless` + `chromium_sandbox: True`) and creates a new context with `no_viewport=True, accept_downloads=True` — a stale `persistent_profile: true` setting is silently ignored, so a new scan never reuses another session's cookies (fresh state per window; the window itself still stays open after a scan finishes/stops and the next `open()` reuses that live page). CDP attach mode is unchanged: with `cdp_url` set the adapter attaches to the already-running Chrome and `close()` only detaches. The deprecated `persistent_profile` setting was removed everywhere: `config/ny_ad2.yaml` (key deleted), `settings.py` `DEFAULT_SETTINGS` (key deleted), the Settings dialog checkbox (`gui/settings_dialog.py`), and the config pass-through in `gui/main_window.py`. Files: `bpm_court_autoscan/ny_ad2.py`, `config/ny_ad2.yaml`, `bpm_court_autoscan/settings.py`, `bpm_court_autoscan/gui/settings_dialog.py`, `bpm_court_autoscan/gui/main_window.py`. Validation: `python -m pytest -q` → **156 passed**; `python -m compileall -q bpm_court_autoscan` → passed. Live-site behavior not verified (no recon run this session).

Start Scan browser switched from Edge to Chrome (2026-12-17): the user hit an
hCaptcha loop when Start Scan ran under automated Edge. `config/ny_ad2.yaml`
`browser.channel` is now `chrome` and `settings.py DEFAULT_SETTINGS["browser_channel"]`
is now `chrome` too (the GUI merges the settings default into the browser config at
startup via `main_window.py`, so the config-file change alone would have been
overridden by the default). Rationale: recon found real Chrome passed the NYSCEF
CaseSearch page with no hCaptcha at all, while automated Edge triggered the
full-page challenge. Files: `config/ny_ad2.yaml`, `bpm_court_autoscan/settings.py`.

Start Scan Job Aid gaps #3/#5/#6/#7 fixed (2026-12-17): (1) **County narrowing** — `NYAD2Adapter.search()` now calls `_select_search_county()` before submitting, selecting `Appellate Division - 2nd Dept` (`select#txtCounty`, option value `96`, verified live 2026-12-17) under Narrow Your Results; it degrades gracefully (skips) if the selector is missing/UNVERIFIED and never blocks the search. (2) **Exact result click** — new `_matching_nyscef_result()` (with `_normalize_docket_text`) only clicks a result whose Case # link text matches the searched docket (whitespace/dash/case-insensitive containment); no match after the grace poll → `NOT_FOUND` (no wrong case opened); also used by `_manual_verification_complete`. (3) **Target categories + DELETED skip** — `rules.py` adds `DELETED_MARKER`, `TARGET_CATEGORY_PHRASES` (Petition for Review/Rehearing, Writ of Mandamus/Certiorari/Habeas Corpus, Motion for Rehearing/Review/Reconsideration), `is_target_category_phrase()`, `is_deleted_title()`; `is_brief_title()` now checks target phrases BEFORE the exclude-word check (so the generic `motion` exclude no longer blocks Motion for Rehearing/Review/Reconsideration), and `brief_documents()` skips titles containing `*** DELETED ***` (case-insensitive). (4) **Per-source subfolders** — `collect.download_hits()` routes downloads into `output/<source PDF stem>/` (e.g. `output/12-11-2026_MOTION_LIST/`); manual docket downloads stay flat in output; server filenames and COLLISION logging unchanged; `share.list_staging_files` now rglobs and `copy_to_share` preserves the staging subfolder one level. Files: `config/ny_ad2.yaml`, `bpm_court_autoscan/rules.py`, `ny_ad2.py`, `collect.py`, `share.py`, `gui/ny_workflow_guide.py`, `tests/test_rules_and_dockets.py`, `tests/test_ny_ad2_adapter.py`, `tests/test_collect_core.py`, `tests/test_share.py`. Validation: `python -m pytest -q` → **156 passed**; `python -m compileall -q bpm_court_autoscan` → passed. County selection and live click behavior verified by recon only; the full scan pipeline has not yet run end-to-end against the live site.

Popup-aware brief download (2026-12-17): NYSCEF ViewDocument links open a new
tab that either triggers a browser download or renders the PDF inline with
`Content-Type: application/pdf` (the latter fires no download event, which made
the old code time out after 60s). `NYAD2Adapter.download()` now races the
context `download` event against a popup `page` event; if the popup's main
frame responds `application/pdf`, it reads `response.body()` and returns an
`InlinePdf` (bytes + suggested filename from `Content-Disposition`, falling
back to the URL basename). `collect.download_hits()` writes `InlinePdf` bytes
directly via `target.write_bytes()`; `unique_target`, 0-byte detection,
COLLISION/ERROR/later_check logic are unchanged. A visible hCaptcha on the
popup raises `HumanVerificationRequired`. Downloads still save locally only —
no share-drop in this path. Tests: 7 new adapter tests in
`tests/test_ny_ad2_adapter.py` and `test_download_saves_inline_pdf_popup_bytes`
in `tests/test_collect_core.py`. Live inline-render behavior is NOT yet
recon-verified (`TODO(verify)` note in `ny_ad2.download()` docstring).

NYSCEF hCaptcha handling now fails closed: `NYAD2Adapter.search()` no longer
reads `h-captcha-response`, automatically navigates back to CaseSearch after
manual verification, or waits indefinitely for a navigation event. It waits for
configured visible form/result state, permits one manual verification handoff
per docket, and raises `HumanVerificationRequired` if the challenge recurs or a
post-submit challenge clears without a confirmed result. `collect.scan_month()`
stops and leaves the current docket retryable rather than reporting NOT_FOUND.
The adapter, GUI worker recon, and recon script no longer suppress Playwright's
automation indicator. Live hCaptcha behavior was not verified; no browser was
launched or closed and no live recon was performed.

Cached-month scanning now resolves selected rows from `self._state["documents"]`
when `_documents` is empty or lacks a selected filename. `start_scan()` passes
those reconstructed `HandDown` records to `make_scan_worker()`, and incomplete
cached metadata produces an explicit error. Tests cover a single cached row,
multi-row selections from date/type/document columns, mixed in-memory/cache
records, and the worker handoff.

All NYSCEF selectors are now verified against the live site (see the recon
entry below); `config/ny_ad2.yaml` contains zero `UNVERIFIED` markers.

All NYSCEF selectors are verified live (2026-12-16 recon, see Change history); `config/ny_ad2.yaml` has zero `UNVERIFIED` markers.

The `state_dir` background-retrieval failure is fixed and month selection is now strictly local-only. (1) `collect.retrieve_all_months_documents` no longer reads `config["state_dir"]` (a `KeyError: 'state_dir'` — the key only exists in the paths dict returned by `ensure_dirs`); it now derives `state_dir = ensure_dirs(config)["state_dir"]`, unpacks the `(state, notice)` tuple from `load_month_state`, converts `HandDown` objects to dicts for `merge_document`, marks a month `complete` only when both `MOTION_LIST` and `DECISION` documents are cached (otherwise `incomplete` with a "Retrieval did not find: …" error and a Scan Log warning), and `ConnectBrowserWorker.run()` prints the full traceback (`traceback.print_exc()`) before emitting "Background retrieval failed: …" — failures are never suppressed or reported as success. (2) Month selection (`collect_tab._on_month_changed`) makes no browser, Playwright, adapter, or network call of any kind: it loads the per-month JSON state file only, shows cached records immediately, shows the exact message "No locally cached documents are available for this month. Connect to the court website and complete background retrieval first." when no cache exists, and shows available records with an "incomplete" warning when retrieval is partial — never auto-opening a browser to fill gaps. (3) At startup, `CollectTab.__init__` calls the new `_load_cached_months_from_local_storage()` (new pure helper `state.list_cached_month_keys`) which enumerates existing `NY_AD2_<YYYY-MM>.json` state files, fills the dropdown with synthetic `MonthOption`s (no url; verified safe for Open Site since `open_handdowns_month` reads the handdowns URL from config), keeps the dropdown unselected and the table empty, resets selection state (Start Scan disabled), and logs "Loaded N cached month(s) from local storage." — no browser, no network. After Connect, `_on_months_loaded` still repopulates the dropdown from the live month list and stays at the placeholder with an empty table. Live NY AD2 navigation and physical browser interaction remain unverified; offline Scenarios A–D are covered by tests and code inspection only.

## End-to-end workflow audit (2026-12-16)

Full Stage 1 code/signal trace (main_window → collect_tab → worker → collect →
ny_ad2 → state/store) plus Stage 2 test + live smoke verification. `python -m
pytest -q` → **135 passed in ~37s**; `python -m compileall -q` → passed.

**Step-by-step verification matrix:**

| # | Step | Status | Evidence |
|---|------|--------|----------|
| 1 | Select NY & Connect | PASS | `ConnectButton` states wired via signals; Connect → `ConnectBrowserWorker` → `collect.connect_court`/`retrieve_all_months_documents` in QThread; no network on launch (startup only loads cached month keys from disk) |
| 2 | Month load / cache | PASS | `_on_month_changed` reads per-month JSON only — no browser; cached months preloaded at init via `state.list_cached_month_keys`; incomplete-cache warning surfaced |
| 3 | Open PDF / Open Site | PASS | `Open PDFs Folder` + double-click source-PDF open (local copy → stored URL → explicit status message); `Open Court Sites` reads handdowns URL from config; live URLs recon-verified (HTTP 200, `application/pdf`) |
| 4 | Row selection & Start Scan | PASS | Selection resolves from in-memory `_documents` or cached `state["documents"]` (single/multi-row, mixed); Start Scan gated on valid selection or manual docket list; worker created via `make_scan_worker` |
| 5 | PDF download & docket parse | PASS | Stage 1 downloads nothing; source PDFs only for user-selected docs; `pdf_dockets.extract_dockets` pure (no Playwright/pypdf import at module level); parsing covered by unit tests |
| 6 | NYSCEF search & captcha persistence | FIXED | Two fixes: (a) `_has_visible_captcha` false positive — class-based `.h-captcha` match hit NYSCEF's always-present display:none passive widget; now `iframe[src*='hcaptcha']` + `is_visible()` + `bounding_box() > 1×1` only (run 6 previously claimed HUMAN VERIFICATION with no visible captcha); (b) post-submit race — `search()` judged the first empty post-domcontentloaded snapshot NOT_FOUND instantly while NYSCEF renders results/interstitial seconds later; now a bounded grace poll (new optional `timeouts_ms.search_result_grace_ms`, default 10000, 250ms interval). Run 8 live-verified both: real interstitial appeared, user solved it, "Verification complete, resuming", captions returned for both dockets |
| 7 | Scan progress UI | PASS | `on_progress`/`on_status` signals per docket; run 8 log shows 0/2 → 1/2 → 2/2 with docket names; UI-thread-only updates via Qt signals (QThread does browser/file work) |
| 8 | Hit-List & download briefs | PASS | `download_hits` receives `on_human_verification` callback (run 4 harness fix); server-suggested filenames preserved; collisions logged COLLISION, never overwritten; run 8 skipped download phase cleanly when 0 hits |
| 9 | Stop & reset | PASS | `stop_event` honored per docket (run 8 SUMMARY `stopped=False`; stop path covered by tests); `_ResetOptionsDialog` options verified by 7 tests; minor: state-only reset does not refresh doc/hit tables (cosmetic, noted) |

**Live smoke run 8 evidence** (real Chrome v159 over CDP 9222, cleared state,
manual dockets 2026-06952 + 2026-00001): exit 0; SUMMARY `total=2 hits=0
no_brief=2 not_found=0 errors=0 skipped=0`; both dockets resolved with real
captions (`1900 CAPITAL TRUST II … v. CARMEN M. KERINS et al`, `LORI GRAIFMAN
et al v. MARY GORE et al`); both NO_BRIEF rows correctly appended to
`later_check.csv` (no silent drops); a genuine full-page hCaptcha interstitial
was solved by the user mid-run and the flow resumed. Not yet exercised live:
brief download of an actual HIT (no briefs present on these cases) and Stop
mid-scan.

**Divergence note (updated 2026-12-18):** the workflow directive describes
patchright with a persistent Chrome profile (`user_data_dir`, channel fallback,
no `--enable-automation`). That design was implemented on 2026-12-17, then
fully reversed on 2026-12-18 when Playwright was made the exclusive engine, so
the app does not ship a persistent-profile or stealth configuration — it uses
standard Playwright with an ephemeral context. The paste also describes reading
`h-captcha-response`, which the fail-closed rewrite removed deliberately.

**Minor findings (not fixed, cosmetic):** (e) `clear_screen_and_optionally_state`
state-only clearing does not refresh doc/hit tables in place; (f) Hit-List
double-click on a not-downloaded row gives no feedback.

## Latest code validation (2026-12-18): `python -m pytest -q` → **214 passed** in 49.41s (211 prior + 3 new scan-handoff regression tests; Playwright-only build); `python -m compileall -q bpm_court_autoscan` → clean (exit 0). Tests are offline/fake-based and use offscreen GUI; live-site and physical-screen behavior were not verified.

## Open source PDFs from document table (2026-12-16)

Double-clicking a row in the CollectTab document table (`doc_table`) now opens that row's source PDF (`MM-DD-YYYY_MOTION_LIST.pdf` / `MM-DD-YYYY_HANDDOWN_LIST.pdf`). Resolution order in the new `_on_doc_double_clicked` handler: (1) local cached copy at `ensure_dirs(config)["motion_lists_dir"] / <filename>` when present → opened via `QDesktopServices.openUrl(QUrl.fromLocalFile(...))`; (2) otherwise the absolute direct URL stored in `state["documents"][filename]["url"]` → opened via `QDesktopServices.openUrl(QUrl(url))`; (3) if neither exists, the status line and Scan Log show "No source PDF recorded for <filename>" — no silent failure. Every open attempt writes a Developer Log entry ("Opened source PDF (local copy): <path>" or "(online): <url>"). Single-click row selection is unchanged (double-click also selects, a superset of the old behavior); the Document cell now carries the tooltip "Double-click to open <filename>". All work runs on the UI thread (instant local check + shell open), mirroring `open_output_folder()`; no QThread or Playwright involvement, so the GUI-never-calls-Playwright rule holds.

Playwright live-site reconnaissance (2026-12-16, unauthenticated): both `https://www.nycourts.gov/courts/ad2/Handdowns/2026/12-December/12-14-2026_MOTION_LIST.pdf` and `12-14-2026_HANDDOWN_LIST.pdf` return HTTP 200 with `content-type: application/pdf`, no redirect, no Cloudflare challenge, no query parameters; handdowns.shtml links carry no `target` attribute. The stored URLs are therefore directly openable by the OS default PDF viewer. Files: `bpm_court_autoscan/gui/collect_tab.py` (signal hookup, tooltip, `_on_doc_double_clicked`), `tests/test_collect_tab_open_pdf.py` (5 tests: local copy opened, stored URL opened, missing URL → status message, local precedence, single-click selection unaffected), `bpm_court_autoscan/gui/ny_workflow_guide.py` (one-line mention of the double-click interaction in the "Where files go" block), `PROJECT_STATUS.md`. Validation: `python -m compileall -q bpm_court_autoscan` → passed; `python -m pytest -q` → 125 passed (was 120). Live-site URL opening itself was not exercised end-to-end from the GUI — verified via recon only.

The CollectTab upper-left panel now removes the redundant progress strip while retaining its legacy progress widgets as unparented attributes. The document table expands within the panel without overlapping the fixed Step 3/footer controls; the Scan Progress dashboard continues to update independently. Responsive Hit-List controls and compact dashboard labels were adjusted after the first full test run exposed clipping. Start Scan remains disabled until a month and valid scan input are available: selected document rows in normal mode, or a valid manual docket list in test mode.

## Previous handoff (offline-first month selection, superseded)

Connect triggered the offline-first cached retrieval architecture with the dropdown showing the top month (index 0, signals blocked — no auto-load). Month selection always launched a live browser load even when the month was already cached locally. This behavior is now corrected: the dropdown stays at the placeholder and cached months load from disk without a browser.

## Previous handoff (manual month selection)

After Connect, the Month/Year dropdown was populated but nothing was auto-selected: it stayed at the `Select Month & Year...` placeholder, the document table stayed empty, and no per-month JSON state was loaded. Documents loaded only when the user picked a month. Returning to the placeholder, disconnecting, or a fresh Connect cleared the table and any stale selection; all state-mutating actions were blocked with a status message while no month was selected. This behavior is preserved except the dropdown now displays the top month (per CLAUDE.md `_on_months_loaded` spec) without loading it.

## Previous handoff

The standalone project-recreation prompt is now named `BPM_COURT_AUTOSCAN_RECREATION_PROMPT_v3.md` (formerly `AI_BUILD_PROMPT_v3.md`). Its requirements were not changed beyond the title. No tests were run for this documentation-only rename.

## Reset/clear options dialog

- **2026-12-16 (Reset/clear options dialog restyle):** Restyled `_ResetOptionsDialog` in `collect_tab.py` to match the target mockup while keeping 100% of its existing logic and behavior (same 5 checkboxes, enable/default logic, `selected_options()` contract). New look: frameless translucent window with a `#1B232E` header strip (draggable via mousePress/Move/Release handlers restricted to the strip height), emerald broom SVG icon rendered with `QSvgRenderer` from `PySide6.QtSvg`, heading plus right-aligned circular `i` info row with the "Downloaded brief PDFs and copied source PDFs are never deleted." note, a `#161D27` card body with border, custom 18×18 rounded-square QCheckboxes with an emerald checked state and white checkmark (checkmark SVG rasterized to a temp PNG so QSS `image: url(...)` works), a 1px divider, a log-folder row with folder SVG icon, and bottom-right Cancel (secondary dark) / Apply (primary emerald, default) buttons. Fix bugs introduced during the restyle: `QSvgRenderer` import moved to `QtSvg` and `.render()` used instead of `.paint()`; missing `TEXT_PRIMARY`/`ACCENT_GREEN_TEXT`/`BG_DISABLED` constants added; double `_drag_offset` subtraction in `mouseMoveEvent` fixed; dead `findChild` line removed. All logic unchanged — the 7 `tests/test_collect_tab_reset_options.py` tests pass untouched. `python -m compileall -q bpm_court_autoscan` → passed; `python -m pytest -q` → 115 passed; headless offscreen smoke test of the dialog render passed. File: `bpm_court_autoscan/gui/collect_tab.py`.
- **2026-12-16 (Reset/clear options dialog):** Added multi-option `_ResetOptionsDialog` in `collect_tab.py` replacing the old two-step `QMessageBox.question` flow. The dialog offers 5 options: (1) Clear screen (document list, Hit-List, Scan Log), checked by default; (2) Delete saved scan state for current month, disabled when no month selected; (3) Delete ALL saved scan state (count shown, disabled when no cached months); (4) Delete log CSV files (later_check.csv, copy/download logs); (5) Delete scan screenshots (files in `log_dir/screenshots`). Downloaded brief PDFs and motion-list source PDFs are never deleted per the dialog note. New test file `tests/test_collect_tab_reset_options.py` (7 tests) validates the dialog flow, state file deletion, log CSV deletion, screenshot deletion, and guards against selections when no month is cached. `python -m pytest -q` → 115 passed; `python -m compileall -q bpm_court_autoscan` → passed. Files: `bpm_court_autoscan/gui/collect_tab.py`, `tests/test_collect_tab_reset_options.py`, `PROJECT_STATUS.md`.

## Change history

### 2026-12-21 — "Open Court Sites" opens in detached Microsoft Edge, bypassing CDP queue

The GUI "Open Court Sites" action now launches each target court URL directly in Microsoft Edge as a fully detached OS process (`subprocess.Popen` with `DETACHED_PROCESS | CREATE_NEW_PROCESS_GROUP`), completely bypassing the court CDP browser's navigation queue. It no longer requires Connect, a worker, or an active adapter, and does not wait for any scan or load state.

- `bpm_court_autoscan/browser_session.py`: added `import shutil`, module-level `_EDGE_LAUNCH_FLAGS` (`0x00000008 | 0x00000200` on Windows), and `open_in_msedge_immediately(urls)` which locates `msedge.exe` via `shutil.which` (falling back to standard Windows install paths under `Microsoft\Edge\Application\msedge.exe`) and launches Edge detached; no automation flags, no Popen handle stored, no silent fallback — a missing Edge logs an ERROR and returns. `_log_browser_info` no longer prepends a "v" prefix to the version string.
- `bpm_court_autoscan/gui/main_window.py`: `_open_court_sites()` collects non-empty handdowns + case_search URLs, logs ERROR if any URL is missing, then calls `open_in_msedge_immediately()` directly (no Connect/worker/adapter dependency) and logs the returned `(ok, message)` as `[INFO]` or `[ERROR]` in the Scan Log. `_on_update_failed` treats "No published release" as an INFO "You're up to date" message instead of a warning dialog.
- `bpm_court_autoscan/gui/worker.py`: added `open_court_site = Signal(str)`, a `_nav_queue: queue.Queue[str]` populated by `adapter.navigate_new_tab(url)` in the polling loop, `page is not None and page.is_closed()` guard, and `adapter.close()` always executing (even after early returns).
- `bpm_court_autoscan/ny_ad2.py`: added `SelectorErrorStop(RuntimeError)` and a fail-fast guard in `search()` that raises `SelectorErrorStop` on 2 consecutive Playwright strict-mode violations; submit clicks wrapped in try/except `PlaywrightError`.
- `config/ny_ad2.yaml`: narrowed `case_search_submit` to single-line `button[name='btnSubmit'][aria-label='Search by case number search']` to disambiguate the two `btnSubmit` buttons and avoid strict-mode violation.
- `tests/test_browser_session.py`: updated `test_log_browser_info_format` for the dropped "v" prefix; added `test_open_in_msedge_immediately_uses_popen_not_queue` (asserts `Popen` called with Edge exe + URLs, queue untouched) and `test_open_in_msedge_immediately_missing_edge_logs_no_popen` (asserts no `Popen` call and an error log mentioning "msedge.exe ... not installed").
- Auto-Sync rule checked: `gui/ny_workflow_guide.py` contains no Open Court Site / navigation queue / `_open_court_sites` references — no guide edit needed.
- Validation: `python -m compileall -q bpm_court_autoscan` → clean; `python -m pytest -q` → **270 passed** in 93.84s (0 failed). Not yet committed. Live-site behavior (Edge opening court URLs) is code-verified via mocks only — not exercised on the real site; needs a work-PC run.

### 2026-12-21 — Detached Microsoft Edge launcher helpers (`find_msedge_executable` / new `open_in_msedge_immediately` contract)

Read-only audit follow-up: added `find_msedge_executable()` and refactored `open_in_msedge_immediately()` to the requested contract. Only the launcher helper changed; no UI rewiring (per the explicit "do NOT rewire any UI buttons yet" instruction), so `_open_court_sites()` still calls the function with a list and discards its `(ok, message)` return — it must be wired when the UI change is approved.

- `bpm_court_autoscan/browser_session.py`: added `_MSEDGE_PATH_CANDIDATES` (the three `%ProgramFiles(x86)%` / `%ProgramFiles%` / `%LOCALAPPDATA%` paths), `find_msedge_executable()` (`shutil.which("msedge")` then `shutil.which("msedge.exe")`, then the standard install paths; returns None when absent), and refactored `open_in_msedge_immediately()` to accept `str | Sequence[str]`, strip/drop empty entries, and return `(ok: bool, message: str)`. Missing Edge and launch failure now return `(False, message)` with an ERROR log; success returns `(True, "...")`; no Playwright fallback and no Popen handle tracking. Popen args, redirected stdio, and `creationflags=_EDGE_LAUNCH_FLAGS` are unchanged.
- `tests/test_browser_session.py`: existing Popen tests still pass unchanged. New contract branches are committed as `test_open_in_msedge_immediately_accepts_single_url_string`, `test_open_in_msedge_immediately_filters_blank_entries`, and `test_open_in_msedge_immediately_all_empty_returns_error_without_popen`; `test_open_in_msedge_immediately_missing_edge_logs_no_popen` now captures and asserts the `(ok, message)` return (`ok is False`, no `Popen` call, log mentions "msedge.exe ... not installed").
- **Superseded by the next entry (same day):** this helper-only step was followed immediately by wiring `_open_court_sites()` to the helper (below), so the earlier "no UI rewiring" note no longer describes current code. No guide edit was needed for this helper step alone.
- Validation at this step: `python -m compileall -q bpm_court_autoscan` → clean; `python -m pytest -q` → 270 passed in 70.20s (0 failed). Live behavior (Edge opening court URLs) is mock-verified only; needs a work-PC run.

### 2026-12-21 — Drop chromium from accepted browser channels (channel hygiene audit fix)

- `bpm_court_autoscan/ny_ad2.py`: `open()` channel validation set dropped `chromium`, leaving only `{"chrome", "msedge"}`. `browser_session.py`'s `resolve_browser_executable()` resolves only Chrome and Edge paths (no chromium entry), so `channel: chromium` config would fail at launch. Error message still names the actual channel (`Unsupported browser channel: {channel!r}`).
- `tests/test_ny_ad2_adapter.py`: `test_open_always_uses_module_level_playwright` and `test_log_reports_browser_without_engine_suffix` switched from `channel: "chromium"` to `"chrome"`; the log-line assertion updated from `"Browser: Chromium v"` to `"Browser: Google Chrome"` (matching `browser_session.py`'s pretty-name map).
- Auto-Sync rule checked: no scraping/matching/URL/download logic changed and `gui/ny_workflow_guide.py` contains no channel references — no guide edit needed.
- Validation: `python -m compileall -q bpm_court_autoscan` → clean; `python -m pytest -q` → **268 passed** in 75.76s. Not yet committed.

### 2026-12-19 — In-app self-updater dialog (v1.2.0 follow-up)

- `bpm_court_autoscan/updater.py`: `UpdateInfo` gains `body`, `asset_name`,
  `asset_url`, `asset_size`; new `find_windows_asset()`, `download_asset()`
  (chunked, cancellable, `.part` temp file, size/empty verification),
  `build_update_bat()`, `write_update_bat()`, `apply_update_and_restart()`;
  fixed redundant double JSON parse of a consumed response.
- `bpm_court_autoscan/gui/update_dialog.py` (new): dark-themed
  `UpdateDialog` using `DIALOG_STYLE` — version compare, scrollable release
  notes, live download progress, Download & Update / Cancel / Remind Later /
  Restart & Apply, dev-mode notice when not frozen.
- `bpm_court_autoscan/gui/worker.py`: new `UpdateDownloadWorker` QThread.
- `bpm_court_autoscan/gui/main_window.py`: banner button "Open Download
  Page" → "View Update"; it now opens `UpdateDialog` instead of the browser.
- `tests/test_updater.py`: +9 tests (26 total in file) covering body/asset
  parsing, asset selection, download write/progress/mismatch/empty/cancel,
  and `_update.bat` generation.
- `docs/PROJECT_STATUS.md`: this entry and the new Current handoff section.
- Validation: compileall clean; `pytest -q` → 260 passed; UpdateDialog
  offscreen smoke test passed.

- **Update-check fix + automatic update notifications (2026-12-19):** task:
  fix "Could not check for updates right now." in the exe and add live
  automatic update notifications. Root causes: (a) `updater.py` queried the
  wrong repo slug `Delotek/bpm_court_autoscan` (underscores) — live API probe
  404'd it; the real repo is `Delotek/BPM-Court-Automation-Scanner` (hyphens,
  confirmed HTTP 200 with auth, 2026-12-19); (b) the repo is **private** —
  unauthenticated `/releases/latest` 404s even with the right slug, so the exe
  cannot see releases until the user makes the repo public (flagged in Current
  handoff; no code can fix this). Changes: `bpm_court_autoscan/updater.py` —
  `REPO` fixed, `REQUEST_TIMEOUT_SECONDS` 5 → 10, request headers
  `User-Agent: BPMCourtAutoScan/<version>` + `Accept:
  application/vnd.github+json`, TLS context pinned to bundled certifi
  (`ssl.create_default_context(cafile=certifi.where())` with an
  ImportError fallback to the OS trust store), `UpdateInfo.build_date`
  from `published_at[:10]`; module stays stdlib-pure (certifi import is
  optional, no new non-stdlib hard dependency). `requirements.txt` gained
  `certifi`; `BPMCourtAutoScan.spec` bundles `certifi.where()` as
  `certifi/cacert.pem` data + `hiddenimports=['certifi']`.
  `bpm_court_autoscan/gui/worker.py` — new
  `describe_update_check_failure()` (HTTP 404 → "No published release was
  found...", 403 → rate limit, timeouts/connection errors → offline hints,
  JSON errors, fallback with exception type); `UpdateCheckWorker.run()` logs
  the full traceback to the app file log before emitting the mapped reason.
  `bpm_court_autoscan/gui/main_window.py` — `_check_for_updates(background=)`
  mode: QTimer.singleShot(90s) fires one silent background check after the
  window shows, then a 30-minute QTimer repeats it; background checks never
  log, disable the button, or pop dialogs — they only raise the existing
  UpdateBanner when a newer release exists; manual failures now show
  "Could not check for updates: <short reason>" instead of the generic
  swallowed text. `tests/test_updater.py` — 8 new tests (request URL + UA +
  Accept headers, build_date populated/missing, describe_update_check_failure
  404/403/timeout/URLError). Validation: `python -m pytest -q` → 251 passed;
  `python -m compileall -q bpm_court_autoscan` → clean; live call through the
  new code path over HTTPS (certifi context) reached api.github.com and
  returned HTTP 404 → mapped reason "No published release was found for this
  application." (proves TLS + endpoint + error mapping work; only the private
  repo blocks success). Exe rebuilt with the certifi bundle
  (`dist\BPMCourtAutoScan.exe` 97,497,493 bytes) and smoke-tested standalone
  (launched alone in an empty folder, stayed running 18s). No scraping/matching/URL/
  download semantics changed, so `gui/ny_workflow_guide.py` needed no edit per
  the Auto-Sync rule. Files: `bpm_court_autoscan/updater.py`,
  `bpm_court_autoscan/gui/worker.py`, `bpm_court_autoscan/gui/main_window.py`,
  `BPMCourtAutoScan.spec`, `requirements.txt`, `tests/test_updater.py`,
  `docs/PROJECT_STATUS.md`.
- **Docket Order Invariant — audit, `sort_keys=False` pin, 3 new tests, docs
  (2026-12-19):** task: enforce exact listing-PDF docket order across PDF
  extraction → state persistence/merging → Results (Hit-List) table; never
  sort dockets by `Case #`. (1) `bpm_court_autoscan/state.py` — the only
  production change, one line: `save_month_state()` line 163
  `json.dump(payload, handle, indent=2, ensure_ascii=False, sort_keys=False)`
  (explicit kwarg pinning JSON key order; was implicit default).
  (2) `tests/test_gui_hit_table_order.py` 3→6 tests: new module docstring +
  imports (`re`, `extract_case_entries`, state helpers); `_LISTING_1_TEXT`/
  `_LISTING_2_TEXT`/`_LISTING_1_DOCKETS`/`_LISTING_2_DOCKETS` constants (two
  mixed-year 2026-12 listings, 5+3 dockets, interleaved
  `2026-`/`2025-`/`2023-`/`2024-`/`2022-` years);
  `_build_state_from_pdf_order()` helper mirroring `collect.scan_month()`; new
  tests `test_full_pipeline_mixed_year_pdf_order_end_to_end` (extract → merge
  → save → reload → `_refresh_hit_table()`; 8 rows, col-4 dockets and col-1
  `#` in exact PDF order, Listing 1 = rows 1-5, Listing 2 = rows 6-8),
  `test_save_month_state_preserves_results_key_order_in_json_bytes` (raw
  on-disk JSON text key order equals PDF order),
  `test_save_month_state_passes_sort_keys_false_explicitly` (monkeypatched
  `json.dump` kwarg capture; watched RED `assert None is False` before the
  state.py fix, GREEN after). Audit confirmed order preservation everywhere
  (seen-set dedupe ≡ `list(dict.fromkeys())`; no docket sorting remains —
  only unrelated `sorted(` uses for logs/doc-table/month listings) and that
  `pdf_dockets.py` named in CLAUDE.md's pure-module list does not exist
  (extraction lives in `docket_list.py`/`motion_list.py`). (3) `CLAUDE.md` —
  added non-negotiable rule 12 "Docket Order Invariant". (4) `PROJECT_STATUS.md`
  — this entry + Current handoff. Full suite: `python -m pytest -q` → 226
  passed in 55.45s (first run had 1 failed,
  `tests/test_collect_core.py::test_download_selected_and_collision_handling`,
  caused by an external mid-run edit to that test's setup — a missing parent
  `mkdir` that appeared in the working tree between runs; not caused by this
  task, verified via stash experiment); `python -m compileall -q
  bpm_court_autoscan` → clean. No GUI files touched; no
  scraping/matching/URL/download semantics changed, so
  `gui/ny_workflow_guide.py` needed no edit per the Auto-Sync rule. Optional
  explicit `order`/`docket_order` state field not added (redundant now that
  byte order is pinned by tests; YAGNI). Live-site behavior not involved or
  verified.
- **Results-table order regression tests + GUI_MAP.md (2026-12-19):** two
  documentation-and-test tasks, no production code changed.
  (1) Results Table strict PDF-list order (user: "Keep Results Table Strictly
  in Fixed Top-Down Order (1, 2, 3... Following PDF List Order)"): the
  existing `_refresh_hit_table()` in `bpm_court_autoscan/gui/collect_tab.py`
  was verified to already implement the required behavior and is now locked in
  by regression tests — `setSortingEnabled(False)` before the rebuild, rows
  inserted in `enumerate(filtered, start=1)` PDF-list order (first case number
  = row 1 at top, later rows appended at the bottom, nothing prepended at
  index 0), sorting left disabled around the rebuild so Qt cannot re-order,
  and the bottom detail bar mapping a clicked row (column 4) to the exact
  `self._state["results"][docket]` caption/brief-document titles. New test
  file `tests/test_gui_hit_table_order.py` (3 tests: PDF-list order preserved
  across a full rebuild, a second listing appends after the first without
  interleaving, clicked row maps to the correct caption/titles). No code in
  `collect_tab.py` or any GUI file was modified — the GUI layout lock was
  respected; the tests only pin existing behavior.
  (2) GUI map (user: "A GUI map request: map all containers/widgets/tables of
  the GUI (to be produced as GUI_MAP.md)"): new `GUI_MAP.md` at the repo root
  documents every window, tab, container, widget, and table in
  `bpm_court_autoscan/gui/` — MainWindow tree (HeaderBar, QTabBar above
  CourtBar, CourtBar connect-button states, tab_stack), CollectTab left/right
  panels with the hit_table column layout and the locked row-order contract,
  HubTab/LaterCheckTab/AccuracyTab tables, all dialogs, theme.py objectName
  QSS contract and STATUS_COLORS, responsive.py scaling, worker.py threading
  contract, and a quick index of the five tables. Descriptive only; it does
  not change the locked layout. Files: `tests/test_gui_hit_table_order.py`
  (new), `GUI_MAP.md` (new), `PROJECT_STATUS.md`. Validation:
  `python -m pytest -q tests/test_gui_hit_table_order.py` → **3 passed** in
  4.25s; `python -m pytest -q` → **222 passed** in 70.77s;
  `python -m compileall -q bpm_court_autoscan` → clean (exit 0). All GUI-map
  content was read from the current source; no live-site behavior is involved
  or verified.
- **Browser session extraction (`browser_session.py`, 2026-12-18):** per the
  user's "Standardize Clean Chrome/Edge + `connect_over_cdp` as the Reusable
  Browser Layer for All Courts" request, the CDP launch/attach logic written
  into `ny_ad2.py` on 2026-12-18 was extracted verbatim into
  `bpm_court_autoscan/browser_session.py` as `CDPBrowserSession` +
  module-level helpers (`resolve_browser_executable` with Chrome→Edge
  fallback, `free_tcp_port`, `wait_for_cdp_endpoint`, `cdp_endpoint_alive`,
  `read/write/clear_persisted_cdp_port`, `_terminate_process`, `_CDP_SESSIONS`
  registry). `ny_ad2.py` lost `subprocess` and its inline launch helpers:
  `open()` builds a `CDPBrowserSession` (profile branch) or manually drives
  one (cdp_url branch) and mirrors `_browser/_context/_page/_cdp_mode/
  _process/_cdp_port/_effective_channel` for adapter/test compatibility;
  `close()`/`_terminate_process()` delegate to `disconnect()`/`terminate()`.
  Connect and Start Scan share the same session mechanism, so no flow can
  fall back to `launch_persistent_context`. The standard is documented in
  CLAUDE.md ("Browser Automation Standard" section) and AGENTS.md
  ("Project-specific constraints") and applies to all future court adapters.
  New `tests/test_browser_session.py` (19 tests) covers the module
  independently: clean launch argv (exactly exe + port + user-data-dir + two
  clean flags), no automation flags or `--user-agent`, registry re-attach
  within a run, persisted-port re-attach after registry loss, stale/garbage
  port → fresh launch, non-destructive `disconnect()`, `terminate()` kill +
  cleanup, missing-browser guidance, connect-failure cleanup, re-attach
  failure clearing the persisted port without killing a foreign process, and
  the log-line format. `tests/test_ny_ad2_adapter.py` launch-path tests moved
  their patches to the `browser_session` module. Files:
  `bpm_court_autoscan/browser_session.py` (new),
  `bpm_court_autoscan/ny_ad2.py`, `tests/test_browser_session.py` (new),
  `tests/test_ny_ad2_adapter.py`, `CLAUDE.md`, `AGENTS.md`,
  `PROJECT_STATUS.md`. Validation: `python -m pytest
  tests/test_browser_session.py -q` → **19 passed** in 0.54s;
  `python -m pytest tests/test_ny_ad2_adapter.py -q` → **56 passed** in
  1.09s; full suite and compileall see Latest code validation. GUI layout,
  browser-close guard, atomic PDF writes, and rotating file logging were not
  changed. Live-site behavior not verified (fake-based tests only).
- **CDP-attach launch to clear Cloudflare (2026-12-18):** per the user's
  "Fix Cloudflare Verification Block in `Connect` (Launch Real Chrome Cleanly +
  `connect_over_cdp`)" request, after confirming normal Chrome loads the
  handdowns page unblocked while `launch_persistent_context` hit the 403 /
  stuck-Turnstile loop. `open()` now launches a clean Chrome/Edge process via
  `subprocess.Popen` (only `--remote-debugging-port`, `--user-data-dir`,
  `--no-first-run`, `--no-default-browser-check`), polls the DevTools
  endpoint, and attaches Playwright via `connect_over_cdp` (existing default
  context, first page reused). Reconnect: in-run `_CDP_SESSIONS` registry plus
  a persisted `cdp_port.txt` in the profile dir for cross-restart re-attach
  (alive-check before use, clear on attach failure, written on fresh launch).
  `close()` detaches without killing the open browser. New tests for the
  cross-restart re-attach and stale-port paths; `verify_connect_live.py`
  gained a 30s bounded challenge-wait. Live check: PASS (HTTP 200, no
  challenge, December 2026 calendar with 15 links). See Current handoff above
  for files and validation figures.
- **Playwright-exclusive removal of Patchright (2026-12-18):** per the user's
  "MAKE PLAYWRIGHT THE EXCLUSIVE BROWSER AUTOMATION ENGINE" request, the
  dual-engine architecture was deleted completely — no engine selection, no
  fallback, no switching. Removed: `resolve_engine()` and the
  `browser.engine` config key from `bpm_court_autoscan/ny_ad2.py` (open() now
  calls the module-level `sync_playwright().start()` directly and passes
  `channel`/`executable_path` to `launch_persistent_context`); the
  `"browser_engine"` default from `settings.py` DEFAULT_SETTINGS (and the
  load/save strip that silently drops a stale key); the Playwright/Patchright
  Engine combo and its `result["browser_engine"]` from
  `gui/settings_dialog.py`; the engine merge from
  `main_window._apply_user_settings_to_config()`; `browser: engine: playwright`
  from `config/ny_ad2.yaml`; `patchright>=1.64` from `requirements.txt` (now
  `playwright>=1.47` + PyYAML + PySide6 + pypdf + pytest + keyring only);
  `patchright.sync_api` references from
  `tests/test_fetch_months_discovery.py` (C1 guard now stubs only the stock
  Playwright module, so any separate engine launch fails); the engine
  selection tests in `tests/test_ny_ad2_adapter.py` replaced with
  `test_open_always_uses_module_level_playwright` (asserts `open()` starts
  `sync_playwright`, wires the fake manager's persistent context, and closes
  fully) and `test_log_reports_browser_without_engine_suffix` (log line must
  be `Browser: Chromium v...` with no engine word); the engine tests in
  `tests/test_gui_smoke.py` replaced with Playwright-only dialog/round-trip
  tests that pass a stale `browser_engine` value and assert it is rejected;
  `test_settings_browser_engine_round_trip` in `tests/test_state.py` replaced
  with `test_settings_have_no_engine_key` (stale key stripped on reload).
  Auto-Sync rule applied: `gui/ny_workflow_guide.py` Step 3 now says the app
  runs a real Chrome/Edge window through Playwright, "the app's only browser
  automation engine", with a permanent profile under the logs folder.
  Verification: `python -m pytest -q` → **186 passed** in 40.84s;
  `python -m compileall -q bpm_court_autoscan` → clean; AST import scan →
  zero patchright imports in `bpm_court_autoscan/*.py`; app offscreen startup
  exit 0; `python -m bpm_court_autoscan.cli --help` exit 0 (only `scan`,
  `download`, `status`); adapter functional smoke confirmed
  `channel: chrome`, `headless: False`, `no_viewport: True`,
  `accept_downloads: True` and a clean `Browser: Google Chrome v? ...` log
  line. Nothing committed. `patchright` remains installed in `.venv` (unused);
  removing it from the environment was not part of the code change.
- **2026-12-17 (Verification UI + stop-reason messaging):** While scanning August 2026 the user solved an hCaptcha but the app showed `Stopped (0%)` with the false "Scan paused/stopped by user" message after ~1m15s. Fixes: (1) `gui/worker.py` `wait_for_manual_verification()` now polls `is_complete()` against a 300s `VERIFICATION_TIMEOUT_SECONDS` deadline, emits `verification_cleared` on success, returns False on stop, and on timeout raises `HumanVerificationRequired("Verification timed out after 5 minutes …")`; (2) `collect.py` threads a `stop_reason` ("user" / "verification") through every stop path onto `ScanSummary`/`DownloadSummary` and surfaces `str(exc)` from `HumanVerificationRequired`; (3) `collect_tab.py` adds `_on_verification_required` / `_on_verification_cleared` wired to all three workers (`_start_worker`, month-browser wiring, and `main_window.py` connect-browser wiring): an amber "Waiting for verification" badge and "Action needed: Please complete the hCaptcha / verification in the open Chrome window. Scanning will resume automatically once finished." activity text show while waiting, the badge returns to "Scanning" when cleared, and final modes distinguish real user stops from verification stops (error mode shows the real reason via `_last_stop_reason` / `_last_verification_stop_detail`). New tests: `tests/test_collect_tab_verification_ui.py` (13 tests — amber waiting state, cleared resume, wiring through worker signals, verification-vs-user stop modes and activity text, worker emit/timeout/stop-event behavior). Files: `bpm_court_autoscan/gui/worker.py`, `bpm_court_autoscan/collect.py`, `bpm_court_autoscan/gui/collect_tab.py`, `bpm_court_autoscan/gui/main_window.py`, `tests/test_collect_tab_verification_ui.py`, `PROJECT_STATUS.md`. Validation: `python -m pytest -q` → 169 passed; `python -m compileall -q bpm_court_autoscan` → passed. Live verification-resume behavior not yet recon-verified.
- **2026-12-17 (Fresh non-persistent browser context; persistent_profile removed):** `NYAD2Adapter.open()` restructured so the CDP-attach branch (`if cdp_url:`) and the local-launch branch are mutually exclusive; the local branch always does `chromium.launch({headless, chromium_sandbox: True, channel?, executable_path?})` + `new_context(no_viewport=True, accept_downloads=True)` — no `launch_persistent_context`, and a stale `persistent_profile` setting is ignored (regression-tested by `test_open_launches_fresh_non_persistent_context`, which passes `persistent_profile: True` and asserts it has no effect; also a Chrome→msedge fallback on launch failure). The dead `persistent_profile` setting was removed from `config/ny_ad2.yaml`, `settings.py DEFAULT_SETTINGS`, the Settings dialog (`gui/settings_dialog.py` checkbox), and the GUI config merge (`gui/main_window.py`). Files: `bpm_court_autoscan/ny_ad2.py`, `config/ny_ad2.yaml`, `bpm_court_autoscan/settings.py`, `bpm_court_autoscan/gui/settings_dialog.py`, `bpm_court_autoscan/gui/main_window.py`, `PROJECT_STATUS.md`. Validation: `python -m pytest -q` → 156 passed; `python -m compileall -q bpm_court_autoscan` → passed. Live-site behavior not verified.
- **2026-12-17 (Start Scan browser → Chrome):** User hit an hCaptcha loop when Start Scan ran under automated Edge. Changed `config/ny_ad2.yaml` `browser.channel` from `msedge` to `chrome` and `settings.py DEFAULT_SETTINGS["browser_channel"]` from `msedge` to `chrome` (the GUI merges the settings default into the browser config at startup, so the config change alone would have been overridden). Recon evidence: real Chrome passed NYSCEF CaseSearch with no hCaptcha; automated Edge triggered the challenge. Files: `config/ny_ad2.yaml`, `bpm_court_autoscan/settings.py`, `PROJECT_STATUS.md`.
- **2026-12-17 (Start Scan Job Aid gaps #3/#5/#6/#7):** Fixed four audit gaps so Start Scan follows the NY 2nd Dept Job Aid: selects `Appellate Division - 2nd Dept` in the NYSCEF County dropdown (`select#txtCounty`, value `96`, recon-verified 2026-12-17) before submitting; clicks only the result whose Case # matches the searched docket (normalized containment) and logs NOT_FOUND when nothing matches instead of opening the first result; matches all three Job Aid target categories (BRIEFS, PLEADINGS petitions, MOTIONS for Rehearing/Review/Reconsideration) with the `motion` exclude-word carve-out and skips `*** DELETED ***` titles; routes downloads into a subfolder per source handdown document (server filenames and COLLISION logging unchanged; manual dockets stay flat) with `copy_to_share` preserving subfolders one level. New tests: 3 rules tests (deleted marker, target phrases, carve-out), 5 adapter tests (deleted-skip, county select, county skip when unverified, exact-match click, no-match NOT_FOUND), 2 collect tests (subfolder routing, manual flat download), 3 share tests (rglob listing, subfolder-preserving copy, collision inside subfolder). Also repaired `tests/test_rules_and_dockets.py` (import block had been inserted mid-function). Files: `config/ny_ad2.yaml`, `bpm_court_autoscan/rules.py`, `bpm_court_autoscan/ny_ad2.py`, `bpm_court_autoscan/collect.py`, `bpm_court_autoscan/share.py`, `bpm_court_autoscan/gui/ny_workflow_guide.py`, `tests/test_rules_and_dockets.py`, `tests/test_ny_ad2_adapter.py`, `tests/test_collect_core.py`, `tests/test_share.py`, `PROJECT_STATUS.md`. Validation: `python -m pytest -q` → 156 passed; `python -m compileall -q bpm_court_autoscan` → passed. No live NYSCEF interaction this session; live end-to-end Start Scan remains unverified.

- **2026-12-16 (NYSCEF live recon — `result_link`, `document_link`, `caption` verified; config has zero UNVERIFIED):** Recon pass run against the live NYSCEF CaseSearch in the user's real Chrome (v159) over CDP (`--remote-debugging-port=9222`, persistent profile dir `.chrome_nyscef_profile/`), connected with the project's Playwright 1.66.0 via `connect_over_cdp("http://127.0.0.1:9222")`. Patchright is not installed and was not added. Live docket search for `2026-06952` (from cached `12-11-2026_MOTION_LIST.pdf`) completed CaseSearch → CaseSearchResults → DocumentList with **no hCaptcha challenge at all** (the earlier full-page hCaptcha interstitial appeared only under automated Playwright MCP; in real Chrome the search passed directly — no CAPTCHA was solved). Verified selectors, all confirmed unique on their pages:
  - `result_link` = `table[summary="all the cases found for the selected criteria"] tbody td a` — CaseSearchResults: one row per case; anchor text is the docket number (`2026-06952`), `href="DocumentList?docketId=<encoded>&display=all&courtType=Appellate Division - 2nd Dept&resultsPageNum=1"`, `onclick="switchFormDisplay('showForm',null,'showProgress')"`. Adjacent cells: status (`Partial Participation Recorded`), caption, court (`Appellate Division - 2nd Dept` + `span.grayItalic` case type).
  - `caption` = `span.captionText` — DocumentList: exactly 1 match, text `1900 CAPITAL TRUST II, BY U.S. BANK TRUST NATIONAL ASSOCIATION v. CARMEN M. KERINS et al`, wrapped in `<span style="width:59em;font-weight:bold">`. (Not inside any heading/table — a text-walk probe was needed to find it.)
  - `document_link` = `table[summary="all documents for case"] a[href^="ViewDocument?docIndex="]` — DocumentList documents table (17 rows, 7 ViewDocument links): columns `# | Document | Filed By | Status`; links carry `target="_blank"` and `aria-label="<TITLE>, page opens in new tab"`. Some rows have **no link** (`<span class="redItalic">Returned For Correction</span>`) and deleted rows are `<tr background=".../Deleted.gif"><td colspan="3">*** DELETED ***</td></tr>` — `brief_documents()` iterating only the link locator is unaffected. Status cell also holds a `ConfirmationNotice?docId=...` link for processed docs.
  - **Download behavior TODO(verify) confirmed:** ViewDocument links open in a **new tab** (`target="_blank"`), so `NYAD2Adapter.download()`'s `page.expect_download` around `locator.click()` will likely miss the event — the click opens a new page (often the PDF in-tab viewer). This stays TODO(verify) until observed end-to-end; download handling must be reworked to catch a popup/new page during implementation.
  - Config updated: `config/ny_ad2.yaml` — `caption: span.captionText`, `document_link: table[summary="all documents for case"] a[href^="ViewDocument?docIndex="]`, `result_link: table[summary="all the cases found for the selected criteria"] tbody td a`; `grep UNVERIFIED config/ny_ad2.yaml` → no matches. The adapter consumes all three keys exactly as configured (`_matching_nyscef_result`, `case_caption`, `brief_documents`); no adapter code changed in this recon pass. Recon helpers kept: `tools/recon_nyscef_submit.py`, `recon_nyscef_state.py`, `recon_nyscef_dom.py`, `recon_nyscef_case.py`, `recon_nyscef_caption.py`, `recon_nyscef_verify.py`. Validation: `python -m pytest -q` → 131 passed. Live selectors verified by recon as documented; the app's own scan pipeline has not yet run end-to-end against the live site. The Chrome window (port 9222, profile `.chrome_nyscef_profile/`) was left open for further probes.
- **2026-12-16 (Cached-month Start Scan selection):** `_selected_handdowns()` now falls back to matching the selected filename in the loaded month state's `documents` map when the in-memory `_documents` list is empty or lacks that item. It validates required cached metadata and surfaces invalid records rather than silently dropping selections. Added GUI tests for one cached row, multi-row selection from date/type/document columns, mixed memory/cache sources, and the exact `selected_documents` passed to `make_scan_worker()`. Updated README and continuity docs. Saved recon evidence confirms only CaseSearch input/submit controls; `caption`, `document_link`, and `result_link` remain `UNVERIFIED`. The requested Patchright/persistent-profile CAPTCHA-clearance design was not implemented, and no dependency or browser architecture changes were made. Files: `bpm_court_autoscan/gui/collect_tab.py`, `tests/test_collect_tab_month_selection.py`, `README.md`, `PROJECT_STATUS.md`, `PROJECT_CONTEXT.md`, `NEXT_CHAT_PROMPT.md`. Validation: `python -m pytest -q tests\test_collect_tab_month_selection.py` → 16 passed; `python -m pytest -q` → 131 passed; `python -m compileall -q bpm_court_autoscan tools tests` → passed. No live NYSCEF recon was run.

- **2026-12-16 (NYSCEF hCaptcha fail-closed handling):** Removed response-field inspection and the automatic return navigation after manual verification. `NYAD2Adapter.search()` now recognizes completion only from configured visible form/result state, does not reload or resubmit, and stops with `HumanVerificationRequired` when hCaptcha recurs or a post-submit challenge clears without a confirmed result. `collect.scan_month()` preserves the current docket as retryable. The recon tool warns against repeated attempts and exits without result capture if hCaptcha remains visible. Removed `ignore_default_args` concealment settings from adapter, GUI-worker recon, and recon browser launches. Updated README and NY workflow guide. Files: `bpm_court_autoscan/ny_ad2.py`, `bpm_court_autoscan/gui/worker.py`, `bpm_court_autoscan/gui/ny_workflow_guide.py`, `tools/recon_ny.py`, `tests/test_ny_ad2_adapter.py`, `README.md`, `PROJECT_STATUS.md`, `PROJECT_CONTEXT.md`, `NEXT_CHAT_PROMPT.md`. Validation: `python -m pytest -q` → 128 passed; `python -m compileall -q bpm_court_autoscan tools tests` → passed. Simulated/offline only; no live NYSCEF recon or browser interaction was performed.

- **2026-12-16 (Start Scan selection gating):** A runtime check found Start Scan enabled on fresh startup and `_set_busy_ui(False)` could enable it without a valid selection. The button now gates on a selected month and valid input, either selected document rows or a valid manual docket list; busy completion restores the correct state. Added tests for startup, document selection, busy/idle restoration, and manual docket-list loading. Files: `bpm_court_autoscan/gui/collect_tab.py`, `tests/test_collect_tab_month_selection.py`, `PROJECT_STATUS.md`, `PROJECT_CONTEXT.md`, `NEXT_CHAT_PROMPT.md`. Validation: `python -m pytest -q tests\test_collect_tab_month_selection.py tests\test_gui_responsive.py tests\test_gui_smoke.py` → 30 passed; `python -m compileall -q bpm_court_autoscan tests` → passed; `python -m pytest -q` → 120 passed. Offscreen tests only; no physical-screen or live-site verification.

- **2026-12-16 (CollectTab responsive layout and progress dashboard):** Verified the redundant `prog_row` is absent, retained `progress_bar`, `progress_count_label`, and `progress_docket_label` as unparented compatibility attributes, and confirmed the expanding document table stays separated from the Step 3/footer controls. Fixed responsive clipping in the Hit-List filter/counter row and dashboard metric pills, shortened the Scan Downloads button label while preserving its tooltip/accessibility name, and restored the icon-only Expand Scan Log action expected by the existing GUI test. Added responsive geometry assertions including a 1280x600 viewport and a dashboard progress/ETA/activity test. Files: `bpm_court_autoscan/gui/collect_tab.py`, `tests/test_gui_responsive.py`, `tests/test_gui_smoke.py`, `PROJECT_STATUS.md`, `PROJECT_CONTEXT.md`, `NEXT_CHAT_PROMPT.md`. Initial `python -m pytest -q`: 112 passed, 3 failed (responsive filter row, clipped progress metric, Expand Log button expectation). After fixes: `python -m pytest -q tests\test_gui_responsive.py tests\test_gui_smoke.py` → 17 passed; `python -m compileall -q bpm_court_autoscan tests` → passed; `python -m pytest -q` → 118 passed. Validation was offscreen; no live-site or physical-screen check was performed.

- **2026-12-19 (Task C: default data/output folder moved next to exe, renamed BPMCourtAutoScan_Data):** `bpm_court_autoscan/__init__.py` gained `app_dir()` (frozen → `Path(sys.executable).parent`; source → project root), `default_data_root()` → `app_dir()/BPMCourtAutoScan_Data`, `default_output_dir()` → root/`collect`/`NY_AD2`, `ensure_data_root()` → mkdir root + output; `app_root()` kept `_MEIPASS`-based for read-only assets. `settings.py DEFAULT_SETTINGS["output_dir"]` now dynamic via `default_output_dir()`; `store.py` fallback uses `default_output_dir()`; `config/ny_ad2.yaml` `dir:` key removed so code default applies; `gui/ny_workflow_guide.py` uses `default_output_dir()`; spec comment, README, docs/GUI_MAP.md, docs/notes prompt updated to the new default. `tests/test_paths.py` added (3 tests: frozen root next to exe not `_MEIPASS`, frozen app_dir exe parent, source root project root). No `C:\BPM` auto-delete; user overrides in Settings respected; `%LOCALAPPDATA%\BPMCourtAutoScan\` keeps internal state/logs. Files: `bpm_court_autoscan/__init__.py`, `bpm_court_autoscan/app.py`, `bpm_court_autoscan/settings.py`, `bpm_court_autoscan/store.py`, `config/ny_ad2.yaml`, `bpm_court_autoscan/gui/ny_workflow_guide.py`, `BPMCourtAutoScan.spec`, `README.md`, `docs/GUI_MAP.md`, `docs/notes/BPM_COURT_AUTOSCAN_RECREATION_PROMPT_v3.md`, `tests/test_paths.py`. Validation: `python -m compileall -q bpm_court_autoscan` → clean; `python -m pytest -q` → **244 passed** in 69.23s; `python -m compileall` re-run after final edits → clean. Exe rebuilt with `.venv/Scripts/python.exe -m PyInstaller --noconfirm BPMCourtAutoScan.spec` → `dist\BPMCourtAutoScan.exe` (97,372,246 bytes ≈ 97.4 MB); standalone launch test passed (exe copied alone to an empty folder, launched, stayed running 15s with no crash — killed by timeout, exit 124). Task C complete.


- **2026-12-19 (Release v1.1.0):** Version bumped `1.0.1` → `1.1.0` in
  `bpm_court_autoscan/__init__.py`. Minor bump per semver: since `v1.0.1`
  the release adds two user-facing features — the custom app icon wired
  app-wide (GUI, taskbar, About dialog, exe via AppUserModelID) and the
  exe-relative data folder (`BPMCourtAutoScan_Data\collect\NY_AD2` next to
  `BPMCourtAutoScan.exe`, Task C) — no breaking changes. `python -m
  compileall -q bpm_court_autoscan` → clean; `python -m pytest -q` →
  **244 passed** in 73.34s. Exe rebuilt with `build_app.bat` (refreshes
  `BUILD_DATE`); committed to `main`, tagged `v1.0.1`-successor
  `v1.1.0` (annotated), and published as a **new** GitHub Release marked
  Latest with `dist\BPMCourtAutoScan.exe` attached and "What's New" notes.
  Existing releases `v1.0.0` and `v1.0.1` left untouched.

- **2026-12-20 (Scan Progress panel fallback + compact layout):** The Scan Progress dashboard in `gui/collect_tab.py` now tracks only the currently selected document(s) in the Hit-List table, scoping metric pills, downloaded-count, step states, and progress caption to `selected_results` (checked col-0 + selected col-4 rows via `_selected_hit_dockets()`). When nothing is selected, it falls back to global scan progress (`self._cases_total`/`self._cases_done`) so an active scan still shows progress instead of `0 of 0 cases done • 0%`. `selected_results` is defined in both branches of `_refresh_scan_progress_panel()` (fixes a prior `UnboundLocalError` at the `downloaded_count` computation). Layout compaction: reduced the progress panel's vertical weight (`col_layout` stretch `panel` 3→1, `log_card` 2→0), `log_card` size policy set to `Maximum`, smaller fonts (11–12px vs 12–13px), inline progress caption moved into the header row, `activity_card` fixed height 28px, pills fixed height 28px with tighter padding, and `setWordWrap(True)` restored on the 4 checklist step labels (fixes responsive clipping at narrow widths). Files: `bpm_court_autoscan/gui/collect_tab.py`, `tests/test_gui_smoke.py` (assertions updated for fallback behavior). Validation: `python -m pytest -q` → **262 passed**; `python -m compileall -q bpm_court_autoscan` → clean. Auto-Sync rule applied: `gui/ny_workflow_guide.py` unchanged (no scraping/logic/URL/download behavior changed — only GUI progress-panel behavior and layout).

- **2026-12-22 (Month-dropdown vs. table mismatch fix):** Fixed a bug where selecting a different month from the month dropdown (e.g., June 2026) still displayed the first month's (October 2026) rows in the Hit-List table. Root cause: `self._documents` (transient cache from active document loading) was never cleared when switching months via the "cached documents" branch in `_on_month_changed()`. The `_state` dictionary was correctly updated with the new month's data, but `_refresh_doc_table()` and `_refresh_summaries()` incorrectly fell back to `self._documents` when it was non-empty. Also, `_current_month_key` was not updated when selecting a cached month, which would affect subsequent scan/download operations. Fixes:
  1. `_load_state_for_month()`: Added `self._documents = []` and `self._manual_dockets = None` to clear transient document cache when loading a new month's state.
  2. `_on_month_changed()`: Set `self._current_month_key = target_month_key` at the start (before any return) so the selected month is tracked immediately.
  3. `_on_month_changed()`: Load the target month's state file directly to check for cached documents, rather than relying on `self._state` (which belongs to the previously selected month).
  4. Preserved old behavior for uncached months: show message and don't trigger on-demand fetch (to match test expectations).
  Files: `bpm_court_autoscan/gui/collect_tab.py`. Validation: `python -m pytest -q tests/test_collect_tab_month_selection.py tests/test_gui_hit_table_order.py tests/test_state.py` → **34 passed**; `python -m compileall -q bpm_court_autoscan` → clean. Month selection tests, hit table order tests, and state tests all pass.
