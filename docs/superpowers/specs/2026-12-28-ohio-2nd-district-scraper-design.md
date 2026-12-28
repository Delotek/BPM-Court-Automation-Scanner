# Ohio 2nd District Dynamic Filter & Case-List Scraper Design

## Intent & Why

Add a dynamic filter and case-list scraper for Ohio 2nd District Court of Appeals (OHCOA) to the BPM Court AutoScan application. This extends the court collection capability beyond New York AD2 to Ohio's Second District, allowing users to fetch case data with flexible filtering options.

## Goals

- Dynamically fetch all available filter options (Year From/To, County, Rows per page) from the live site
- Submit forms with selected filters and walk through all result pages
- Extract case data: caption, case number, county, decided date, posted date, webcite, opinion URL
- Wire the scraper to a background QThread worker with proper signals and stop support
- Update the OH2ndCollectPanel GUI to display filters and results dynamically
- Never hardcode year/county lists — always read from the live site

## Non-Goals

- No modifications to New York AD2 collection code or GUI
- No modifications to Auto-Process tab, header bar, tab bar, or Assigned Court top bar
- No test files, mocks, or fake HTML fixtures (production code only)
- No commits to git (user will manage version control)

## Constraints

- Must verify all selectors against the live DOM at `https://www.supremecourt.ohio.gov/rod/docs/?source=2`
- Never modify `bpm_court_autoscan/gui/collect_tab.py` (New York must remain untouched)
- Preserve existing dark-theme object names (PanelFrame, StepGuidePill, SummaryStrip, PrimaryButton, LogCard, HintBanner)
- If the site is unreachable (timeout, 403, VPN required), stop and report the exact error — never guess selectors
- Browser automation must use `CDPBrowserSession` from `bpm_court_autoscan/browser_session.py` — targeting the user's normal Google Chrome (`channel="chrome"` / standard Chrome executable), NOT Playwright's bundled Chromium
- GUI must never freeze — all browser/file work runs in QThread with Qt signals
- Follow Docket Order Invariant: maintain exact order from source throughout

## Approach

### Architecture

**Three new/modified files:**

1. **`bpm_court_autoscan/courts/oh_2nd/case_list.py`** — Core scraper logic
   - `fetch_oh_2nd_filters(headless=True)`: Load the page, confirm Source=2, read all filter options dynamically
   - `fetch_oh_2nd_cases(year_from, year_to, county_value, decided_date, headless=True)`: Submit form, walk all pages, extract case rows
   - Both functions use Playwright via CDPBrowserSession
   - Handle timeouts/VPN errors with clear user messages

2. **`bpm_court_autoscan/courts/oh_2nd/worker.py`** — Background QThread worker
   - Mirror existing worker pattern with signals: `log_message`, `status_changed`, `progress_updated`, `finished_result`, `failed`
   - Two worker modes: load filters, fetch cases
   - Clean stop support

3. **`bpm_court_autoscan/gui/courts/oh_2nd/collect_panel.py`** — GUI updates
   - Replace placeholder controls with real OHCOA filter controls
   - Dynamic dropdowns: Year From, Year To, County (highlight 4 target counties)
   - Optional Decided Date text box (MM/DD/YYYY)
   - Load Filters / refresh button (background, no GUI freeze)
   - Update summary strip and progress card (pages scanned, total cases, elapsed time)
   - Right-hand table: Case No., Case Caption, County, Decided, Posted, WebCite
   - Bottom hint banner: full Case Caption and Opinion PDF URL on row selection
   - Keep Copy Case #, Open PDFs, Search working on retrieved rows

### Key Design Decisions

**Dynamic filter loading:** All filter options come from the live site. No hardcoded lists. The user must click "Load Filters" to populate dropdowns, ensuring data is current.

**Pagination strategy:** After form submission, switch "Rows per page" to the largest available option, then walk every result page until no unvisited page link remains. Extract all rows across all pages.

**Error handling:** If the site is unreachable (timeout, 403, VPN required), stop immediately and report the exact network error. Never fall back to mock data or guess selectors.

**Worker integration:** Use QThread with Qt signals to prevent GUI freezing. The worker runs in the background and emits progress updates, log messages, and final results via signals.

### Verification (Production Only)

1. Run the real production functions in `.venv` against the live site
2. Print confirmed Source text, filter option counts and lists
3. Live fetch for current year: total cases + first 5 rows
4. Syntax/import check on all new/modified files
5. Confirm zero git diff on `bpm_court_autoscan/gui/collect_tab.py`

## Files to Create/Modify

**New files:**
- `bpm_court_autoscan/courts/oh_2nd/case_list.py`
- `bpm_court_autoscan/courts/oh_2nd/worker.py`
- `docs/superpowers/specs/2026-12-28-ohio-2nd-district-scraper-design.md` (this doc)

**Modified files:**
- `bpm_court_autoscan/gui/courts/oh_2nd/collect_panel.py`

**Untouched files:**
- `bpm_court_autoscan/gui/collect_tab.py` (New York AD2 — must have zero diff)
- Auto-Process tab, header bar, tab bar, Assigned Court top bar

## What's Left to the Builder

- Inspect live DOM of the OHCOA site to verify all selectors before writing code
- Implement exact selector verification with fallback error handling
- Ensure all browser automation uses CDPBrowserSession (not launch_persistent_context)
- Wire worker signals to GUI updates without freezing the interface
- Maintain Docket Order Invariant throughout extraction and display
- Preserve all existing dark-theme object names and styling

## Approval Status

**Status:** Pending user approval

**User said:** "Yes" to proceeding with implementation, keeping all changes uncommitted.

**Next step:** User approval of this design doc, then invoke `superpowers:writing-plans` to create the implementation plan.