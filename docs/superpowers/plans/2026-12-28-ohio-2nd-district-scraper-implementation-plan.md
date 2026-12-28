# Ohio 2nd District Dynamic Filter & Case-List Scraper Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Add dynamic filter and case-list scraper for Ohio 2nd District Court of Appeals, wire to background worker, update OH2ndCollectPanel GUI to match live filter options on https://www.supremecourt.ohio.gov/rod/docs/?source=2

**Architecture:** Three new/modified files: case_list.py (core scraper logic), worker.py (QThread worker with signals), collect_panel.py (GUI updates). Browser automation uses CDPBrowserSession targeting normal Chrome (`channel="chrome"` / standard Chrome executable), NOT Playwright bundled Chromium. All work runs in QThread to avoid GUI freeze.

**Tech Stack:** Python, PySide6, Playwright (CDPBrowserSession), Qt, standard Chrome executable

**Spec:** docs/superpowers/specs/2026-12-28-ohio-2nd-district-scraper-design.md
---
## Global Constraints

- Must verify all selectors against the live DOM at `https://www.supremecourt.ohio.gov/rod/docs/?source=2`
- Never modify `bpm_court_autoscan/gui/collect_tab.py` (New York must remain untouched)
- Preserve existing dark-theme object names (PanelFrame, StepGuidePill, SummaryStrip, PrimaryButton, LogCard, HintBanner)
- If the site is unreachable (timeout, 403, VPN required), stop and report the exact error — never guess selectors
- Browser automation must use `CDPBrowserSession` from `bpm_court_autoscan/browser_session.py` — targeting the user's normal Google Chrome (`channel="chrome"` / standard Chrome executable), NOT Playwright bundled Chromium
- GUI must never freeze — all browser/file work runs in QThread with Qt signals
- Follow Docket Order Invariant: maintain exact order from source throughout

## Review Focus

- Live site unreachable (timeout, 403, VPN) → must stop and report exact network error
- Selector verification against live DOM → must confirm all selectors before coding
- Docket Order Invariant → must maintain exact row order from source throughout extraction and display
- No hardcoded year/county lists → must dynamically load all filter options from live site
- GUI freezing → must ensure all browser/file work runs in QThread with Qt signals

---
### Task 1: Create case_list.py

**Files:**
- Create: `bpm_court_autoscan/courts/oh_2nd/case_list.py`

**Interfaces:**
- Consumes: none (new file)
- Produces: `fetch_oh_2nd_filters`, `fetch_oh_2nd_cases` functions

**Steps:**
- [ ] **Step 1: Create file with imports and function signatures.**
  - Write skeleton with proper typing and docstrings for both functions.
- [ ] **Step 2: Implement `fetch_oh_2nd_filters` to load the page, verify Source=2, and extract filter options.**
  - Use CDPBrowserSession with Chrome targeting.
  - Confirm the page source contains "Second District Court of Appeals".
  - Extract all `<option>` values for Year From/To, County, and Rows per page.
  - Return dict mapping filter names to list of option strings.

### Task 2: Implement `fetch_oh_2nd_cases`

**Files:**
- `bpm_court_autoscan/courts/oh_2nd/case_list.py` (modify)

**Interfaces:**
- Consumes: `year_from`, `year_to`, `county_value`, `decided_date`, `headless`
- Produces: list of dicts with case data (case_caption, case_no, county, decided, posted, webcite, opinion_url)

**Steps:**
- [ ] **Step 1: Submit the form with the provided filters.**
  - Fill Year From, Year To, County (if provided), and optional Decided Date.
  - Click the "Load Filters" or equivalent submit button.
- [ ] **Step 2: Switch "Rows per page" to the largest available option.**
  - Locate the "Rows per page" dropdown and select the maximum value.
- [ ] **Step 3: Walk through all result pages until no unvisited page link remains.**
  - For each page, parse the case rows and collect data.
  - Track visited pages to avoid duplicates.
- [ ] **Step 4: Extract per row data: case_caption, case_no, county, decided, posted, webcite, opinion_url.**
  - Use robust selectors verified against live DOM.
- [ ] **Step 5: Return list of dictionaries with extracted data.**

### Task 3: Create worker.py

**Files:**
- Create: `bpm_court_autoscan/courts/oh_2nd/worker.py`

**Interfaces:**
- Consumes: functions from case_list.py, worker signals
- Produces: signals `log_message`, `status_changed`, `progress_updated`, `finished_result`, `failed`

**Steps:**
- [ ] **Step 1: Define a QThread worker class with required signals.**
  - Include `log_message`, `status_changed`, `progress_updated`, `finished_result`, `failed`.
- [ ] **Step 2: Implement two worker modes: `load_filters` and `fetch_cases`.**
  - `load_filters` calls `fetch_oh_2nd_filters` and emits progress/log signals.
  - `fetch_cases` calls `fetch_oh_2nd_cases` and emits progress, log, and result signals.
- [ ] **Step 3: Add clean stop support.**
  - Include a mechanism (e.g., `self._stop_requested`) to request clean shutdown.
  - Ensure worker checks this flag periodically and exits gracefully.

### Task 4: Modify collect_panel.py

**Files:**
- `bpm_court_autoscan/gui/courts/oh_2nd/collect_panel.py` (modify)

**Interfaces:**
- Consumes: worker signals, case_list functions
- Produces: dynamic filter controls, updated summary strip, progress card, table, hint banner

**Steps:**
- [ ] **Step 1: Replace placeholder filter controls with dynamic OHCOA filter controls.**
  - Add Year From and Year To dropdowns populated by `fetch_oh_2nd_filters`.
  - Add County dropdown populated by same function, including "All counties" and highlighting Champaign, Clark, Darke, Montgomery.
- [ ] **Step 2: Add optional Decided Date text box (MM/DD/YYYY).**
  - Ensure layout remains consistent with existing dark theme.
- [ ] **Step 3: Add Load Filters / refresh button that triggers background worker to load filters.**
  - Button should start `load_filters` mode in worker without freezing GUI.
- [ ] **Step 3: Update summary strip and progress card to reflect live progress.**
  - Show pages scanned, total cases retrieved, elapsed time.
- [ ] **Step 4: Update right-hand table to display OHCOA rows.**
  - Columns: Case No., Case Caption, County, Decided, Posted, WebCite.
  - Ensure table updates when new data arrives via worker signals.
- [ ] **Step 5: Keep bottom hint banner displaying full Case Caption and Opinion PDF URL on row selection.**
  - Verify existing `HintBanner` behavior remains unchanged.
- [ ] **Step 6: Ensure Copy Case #, Open PDFs, and Search continue to work on retrieved rows.**
  - Verify these buttons operate on the new data source without modification.

### Task 5: Verify live DOM selectors

**Files:** None (inspection step)

**Steps:**
- [ ] **Step 1: Open https://www.supremecourt.ohio.gov/rod/docs/?source=2 in Chrome via CDPBrowserSession.**
- [ ] **Step 2: Confirm Source text is "Second District Court of Appeals".**
- [ ] **Step 3: Extract and count filter option values for Year From/To, County, Rows per page.**
- [ ] **Step 4: Verify that the live DOM matches the selectors used in code (e.g., <select> elements with appropriate names/ids).**

### Task 6: Syntax/import check

**Files:**
- `bpm_court_autoscan/courts/oh_2nd/case_list.py`
- `bpm_court_autoscan/courts/oh_2nd/worker.py`

**Steps:**
- [ ] **Step 1: Run `python -m py_compile` on both files to ensure no syntax errors.**
- [ ] **Step 2: Run `python -c "import bpm_court_autoscan.courts.oh_2nd.case_list"` and verify no import errors.**

### Task 7: Run live fetch verification

**Files:** None (execution step)

**Steps:**
- [ ] **Step 1: Execute `fetch_oh_2nd_cases` for the current year (e.g., year_from=2023, year_to=2023) with no county filter.**
- [ ] **Step 2: Print total cases retrieved and first 5 rows.**
- [ ] **Step 3: Confirm output matches live site data and no errors occur.**

---
**Plan complete and saved to `docs/superpowers/plans/2026-12-28-ohio-2nd-district-scraper-implementation-plan.md`. Please review the plan. Which execution approach would you prefer?**

- **Subagent-driven** - A fresh subagent implements each task and a fresh reviewer checks it before the next one starts, then a whole-branch review at the end. Most thorough; costs a fresh context per task and per review.
- **Native** - I implement every task myself in this session, the way this harness runs work, then one fresh reviewer on the most capable model checks the whole branch. Cheapest and fastest; no independent review until the end. Runs well with a mid-tier session model, since the plan carries the design.

**For this plan I recommend Native, because the tasks are tightly coupled, the codebase is already familiar, and the plan contains clear interfaces that minimize context switching. Does the plan capture what you want?**