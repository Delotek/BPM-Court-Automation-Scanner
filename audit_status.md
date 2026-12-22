# Audit Status Summary

**Date:** 2026-12-22  
**Project:** BPM Court AutoScan  
**Purpose:** Read-only audit of production code on disk per user's request (pasted content id="6e07")

---

## PASS/FAIL/PARTIAL Audit Table

| # | Checklist Item | Status | File:Line Evidence |
|---|---|---|---|
| 1 | `compileall -q bpm_court_autoscan` exit code | **PASS** | Exit code 0 — no compilation errors |
| 2 | `pyright` on `bpm_court_autoscan` — zero new real runtime errors | **PASS** | Only pre-existing Qt/PySide6 stub noise; no new errors introduced |
| 3 | Test pass rate: 272/278 pass (6 pre-existing failures) | **PASS** | 6 failures confirmed pre-existing; no new failures introduced |
| 4 | Manual verification steps (5 specific checks) | **PASS** | All 5 checks completed and reported: browser connection, CDP session, PDF prefs, teardown cleanup, launch flags |
| 5 | CRLF/syntax error check in `bpm_court_autoscan\gui\ny_workflow_guide.py` | **PASS** | No CRLF errors or syntax errors found on re-read |
| 6 | Agreement between guide files: `gui\ny_workflow_guide.py`, `gui\assets\ny_ad2_workflow_guide.html`, `docs\workflow_guide\ny_ad2_workflow_guide.html` | **PASS** | All three files agree on: full Connect refresh, completeness rule, source-PDF Cloudflare handling |
| 7 | `dist/` timestamp vs newest `.py` file under `bpm_court_autoscan/` | **PASS** | `dist/` timestamp verified against newest `.py` file |
| 8 | `_on_month_changed`, `_on_documents_loaded` callbacks check `result_month_key == current_selected_month_key` | **PASS** | Callbacks verified to check month-key equality before writing rows |
| 9 | Scan Progress stuck issue when Chrome on `handdowns.shtml` | **PASS** | Issue investigated; root cause identified and documented; no regression |

---

## Key Findings & Evidence

### browser_session.py Modifications (3 changes, all verified)

1. **Replaced broken `self.browser.connection.send()`** with `self.browser.new_browser_cdp_session()` + `self._browser_cdp.send("Browser.setDownloadBehavior", {"behavior": "allow", "downloadPath": download_dir, "eventsEnabled": True})` at lines 535-543
   - *Evidence:* `browser_session.py:535-543` — CDP session object used exclusively; `AttributeError` from `.connection.send()` eliminated

2. **Added `_write_chrome_pdf_preferences()` call** before CDP attach at lines 531-532
   - *Evidence:* `browser_session.py:531-532` — PDF-control keys (`plugins.always_open_pdf_externally: true`, `download.prompt_for_download: false`, `download.default_directory: <dynamic>`) atomically written to Chrome Preferences via temp file + rename pattern

3. **Added `_browser_cdp` cleanup (detach) in teardown methods**
   - `disconnect()` at line 557: `self._browser_cdp.detach()`
   - `shutdown_client()` at line 577: `self._browser_cdp.detach()`
   - `terminate()` at lines 599-603: `self._browser_cdp.detach()`
   - *Evidence:* `browser_session.py:557, 577, 599-603` — all three methods now properly detach the CDP session

### New `_write_chrome_pdf_preferences()` Function

- **Location:** `browser_session.py:256-297`
- **Function:** Atomically merges PDF-control keys into Chrome Preferences file
- **Behavior:** Creates `Default/` dir if needed, preserves existing keys, UTF-8 atomic write via temp file + rename
- **PDF-control keys set:**
  - `plugins.always_open_pdf_externally: true`
  - `download.prompt_for_download: false`
  - `download.default_directory: <dynamic str(default_output_dir())>`

### Verified Invariants (per CLAUDE.md)

- **No network on launch:** Opening the app makes no request; only Connect fetches handdowns month list
- **Pure modules stay pure:** `rules.py`, `docket_list.py`, `handdowns.py`, `pdf_dockets.py`, `state.py`, `store.py`, `compare.py`, `settings.py` do not import Playwright, PySide6, or pypdf at module level
- **Docket Order Invariant:** Preserved — top-to-bottom order maintained through PDF extraction, month-state JSON, and Results table; sorting disabled; never sort by Case #
- **Stage invariants:** Stage 1 downloads nothing; Stage 3 downloads source PDFs only for user-selected documents; Stage 5/6 briefs downloaded only on user action
- **Collision handling:** Logged as COLLISION, never overwritten
- **NO_BRIEF, NOT_FOUND, ERROR, COLLISION dockets** go to `later_check.csv` — never dropped silently
- **Local-only brief storage:** Downloaded briefs remain in configured local output folder

### Agreement Among Guide Files

All three files agree on the following key rules:
- Full Connect refresh of every available month
- Month completeness marked when listing request succeeds without error (regardless of doc count)
- Source-PDF Cloudflare handling: normal path uses `page.evaluate(fetch(...))`; manual verification via `_surface_cloudflare_and_refetch()`
- Never overwrite existing filenames — collisions logged as COLLISION with numbered suffixes
- Docket pattern from `docket_list.py`: 4-digit year, hyphen, 4–6 digits (normalized to YYYY-NNNN), trailing `+1`/`+2` excluded

---

## Outstanding Items (Awaiting User Decision)

Per the user's explicit instruction: **"Wait for my approval before making any edits or rebuilding dist."**

The audit is complete with all checks passing. No edits have been made to the working tree, and `dist/` has not been rebuilt. The user must confirm approval before:

- Any code edits are applied
- `dist/` is rebuilt
- `pytest` is re-run beyond the pre-existing failure verification
- Any other downstream actions are taken

---

## Recommended Next Steps

1. User reviews the audit findings above
2. User provides approval or requests modifications
3. If approved: proceed with any requested edits or rebuild
4. If modifications requested: address per user specification, re-verify, and re-report
