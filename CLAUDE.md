# CLAUDE.md: BPM Court AutoScan


## Context & Reading Discipline
- Never read entire large files (`>250` lines) unless explicitly asked.
- Search with Grep first, then read only the relevant function/line range (`offset` + `limit`, ~80–150 lines).
- Do not read all of `docs/PROJECT_STATUS.md` — read only the top ~80 lines (latest entries).
- For broad read-only searches/audits across multiple files, delegate to a subagent and return only a compact `file:line` summary to the main chat.
- Keep shell outputs small: use `git diff --stat`, `python -m compileall -q`, and targeted `pytest <file> -q --tb=short` (save full `pytest -q` for final verification).cls

Claude Code project notes. Read this and the shared [AGENTS.md](AGENTS.md) before
working; other coding tools should also follow `AGENTS.md`.

## What this project is

A Windows desktop application (PySide6, dark theme) that collects court briefs for the New York Appellate Division, 2nd Department. Display name: **BPM Court AutoScan**. Internal package name: `bpm_court_autoscan`.

Collection only. Processing (Auto-Process) is a separate tool. Do not add it.

## Source of truth

- Spec: `docs/notes/BPM_COURT_AUTOSCAN_RECREATION_PROMPT_v3.md`. This is the authoritative requirements document. If this file and the spec disagree, the spec wins. Ask before changing behavior the spec defines.
- Job aid: `docs/workflow_guide/NY Supreme - 2nd Dept Manual Download Job Aid.docx`.
- Rules engine: `docs/superpowers/specs/2026-12-25-bpm-job-aid-rules-engine-design.md` (new in this session — section-tagged §1–§12 rule engine for Auto-Process Include/Exclude, with `config/bpm_rules.yaml`, `rules_engine.py`, and 53 unit tests). Current handoff and change history: `docs/PROJECT_STATUS.md`.
- Lexis DupLa rules: `docs/LEXIS_DUPLA_RULES.md` (source of truth for Lexis Advance duplicate-checking logic, filter gates, search sequences, 5-field matching, and naming conventions; includes the **Fast & Reliable Browser Automation Priority** section).

## Non-negotiable rules

1. **No network activity on launch.** Opening the app makes no request and starts no browser. Selecting a court makes no request. Only the **Connect** button fetches the handdowns month list.
2. **Never guess page elements.** Selectors live in `config/ny_ad2.yaml`. Any `UNVERIFIED` selector must raise `SelectorNotVerified` before that stage's browser action. Do not invent selectors, URLs, or page structure.
3. **Never rename downloaded briefs.** Use the server's suggested filename.
4. **Never overwrite.** Collisions are logged as `COLLISION`, never overwritten.
5. **Stage 1 downloads nothing.** Source PDFs are downloaded only for user-selected documents (Stage 3). Briefs are downloaded only on user action (Stage 6).
6. **Dockets that are NO_BRIEF, NOT_FOUND, ERROR, or COLLISION go to `later_check.csv`.** Never drop them silently.
7. **No credentials in code or config.** Never write a password or login into the repository. Use Windows Credential Manager via `keyring` for future logins.
8. **GUI never calls Playwright directly.** GUI and CLI both call `collect.py`.
9. **UI never freezes.** Browser and file work runs in a QThread, with updates through Qt signals.
10. **Pure modules stay pure.** `rules.py`, `docket_list.py`, `handdowns.py` (parsing), `pdf_dockets.py` (`extract_dockets`), `state.py`, `store.py`, `compare.py`, and `settings.py` must not import Playwright, PySide6, or pypdf at module level.
11. **Local-only brief storage.** Downloaded briefs remain in the configured local output folder. Do not add a team-share path or Copy to Share workflow unless explicitly requested.
12. **Docket Order Invariant.** Dockets keep the exact top-to-bottom order of their listing PDF everywhere: PDF extraction (`motion_list.extract_case_entries`, order-preserving dedupe), month-state JSON (`save_month_state` / `merge_scan_result` preserve insertion order; never `sort_keys=True`), and the Results (Hit-List) table (`_refresh_hit_table` renders rows in state order; sorting stays disabled; never sort by `Case #`). With multiple listings, earlier listings come first (Listing 1 = rows 1..M, Listing 2 = M+1..N). Regression tests: `tests/test_gui_hit_table_order.py`.

## Testing vs. Live Process Rule

- Do NOT create new test files, `_FakeAdapter` stubs, mock scripts, or temporary harnesses unless I explicitly ask for tests.
- When I ask to "check", "test", "debug", or "run" the NY workflow, run the actual production code path (`.venv\Scripts\python.exe -m bpm_court_autoscan.app`, the real CLI, or real `NYAD2Adapter` / `collect.py` functions) — do not substitute a mock or fake test.
- Do NOT invoke TDD (`superpowers:test-driven-development`) or `superpowers:subagent-driven-development` for live checks, debugging runs, or quick fixes unless I explicitly ask for them.
- If a step requires GUI interaction or manual CAPTCHA / hCaptcha / Cloudflare verification, pause cleanly and tell me the exact action needed in Chrome — never claim a mocked test verified live behavior.
- Never run `pytest` as a substitute for running the real workflow when I asked for a live check (only run `pytest` when verifying code edits or when I ask for tests).

## Browser Automation Standard

All current and future court adapters must launch their browser through
`bpm_court_autoscan/browser_session.py` (`CDPBrowserSession`): a real
Chrome/Edge started via `subprocess.Popen` with only
`--remote-debugging-port`, `--user-data-dir`, `--no-first-run`, and
`--no-default-browser-check`, then driven via Playwright
`connect_over_cdp`. Do **not** use `launch_persistent_context` or
`playwright.chromium.launch()` in production court flows — they add automation
fingerprint flags Cloudflare challenges. Do not add extra launch args, a custom
user agent, or automation switches. Each court can share the default profile
(`chrome_profile` under the log dir) or pass its own `profile_dir`; the profile
is persistent, so Cloudflare clearance survives across runs. The browser stays
open after Connect until Disconnect or app close;
`disconnect()` detaches Playwright but never kills the user's open browser —
`terminate()` ends the court browser process on Disconnect or app close, and is
only called from those paths (or aborting a failed launch).

## GUI & Layout Lock (DO NOT MODIFY WITHOUT EXPLICIT PERMISSION)

The PySide6 interface in `bpm_court_autoscan/gui/` (`theme.py`, `main_window.py`, `collect_tab.py`) has a finalized dark navy-slate layout. Do not add extra widgets, helper bars, icons, or alter colors, border-radius, padding, or QSS selectors unless explicitly requested.

- **Exact layout order:**
  1. `HeaderBar` (`BPM Court AutoScan`, `v1.0 • Live`, and right-aligned `_DotsMenuButton` overflow menu `⋮` containing `Clear / Reset All`, `Logs`, and `About`).
  2. `QTabBar` row placed **above** the `CourtBar` card (`Manual Court Collection`, `Collected Hub`, `Later Check`, `Accuracy`).
  3. `CourtBar` card with Step 1 guide pill (`1. Select an assigned court and click Connect`), `Assigned Court:` dropdown (`AdjustToContents`), compact stateful `ConnectButton`, and `Open Court Sites`.
  4. Two-column `CollectTab` splitter (`38%` left / `62%` right).
  5. Right panel order (`collect_tab.py`): top filter/search row → 6-button Hit-List action toolbar (`Download All PDFs`, `Download Selected`, `Open PDFs Folder`, `Scan Downloads`, `Mark / Unmark`, `Copy Case #`) → Hit-List table (`hit_table`) → bottom preview `HintBanner`.
- **Header overflow menu (`main_window.py`):**
  - `_DotsMenuButton` paints three centered vertical dots via `QPainter` inside a `34x34` dark-slate button.
  - `HeaderMenu` uses matching `QWidgetAction` `QPushButton` rows for `Clear / Reset All` (danger highlight), `Logs`, and `About` so alignment and width are uniform, and dismisses when clicking outside.
- **Connect button states & sizing (`main_window.py`):**
  - Uses an inner `QHBoxLayout` (`SetFixedSize`) with a vertically centered `8x8` `QFrame` dot (`border-radius: 4px`) and `QLabel` sized dynamically via `_sync_connect_btn_size()` so text is never clipped.
  - States: `Connect` (default) → rotating `QTimer` spinner (`◐`/`◓`/`◑`/`◒` `Connecting...`) → `Connected` (emerald) or `Failed — Retry` (crimson). Do **not** append `| Connected` or extra status text inside the button.
- **Hidden bottom status bar (`main_window.py`):**
  - `self.statusBar().hide()` is called on startup and `MainWindow.set_status()` is a no-op so no messages or errors appear in a bottom status strip; all status/error messages stay in `Scan Log`.
- **Dropdown popups (`collect_tab.py`):**
  - All `QComboBox` widgets (`month_combo`, `date_filter_combo`) must keep `setMaxVisibleItems(10)` and `QComboBox { combobox-popup: 0; }` so dropdowns open compactly below the control instead of full-screen.
  - `month_combo` uses `"Select Month & Year..."` as its placeholder, and `_on_months_loaded()` must call `self.month_combo.setCurrentIndex(-1)` (formatting items cleanly without repeated calendar emojis) so the dropdown stays at the placeholder after Connect until the user picks a month.
- **Empty document table (`collect_tab.py`):**
  - `_EmptyStateTable` renders centered `"No documents"` text only—do **not** add an emoji or icon above it.

## Commands

- Install: `pip install -r requirements.txt`
- Tests: `python -m pytest -q`
- Syntax check: `python -m compileall -q bpm_court_autoscan`
- Run app: `python -m bpm_court_autoscan.app`
- CLI help: `python -m bpm_court_autoscan.cli --help`
- Recon (live site, needs a work PC with network): `python tools/recon_ny.py`

Run the tests after every change. Report the result. Do not claim a test passes unless you ran it.

## Auto-Sync Maintenance Rule

Any change to NY AD2 scraping logic, document matching, URL patterns, or download
handling — and any new NY SOP update — **must** update
`bpm_court_autoscan/gui/ny_workflow_guide.py` in the same commit so the
workflow guide stays consistent with the implemented collection steps.

## Working style

- Make small, reviewable changes. Say which files you changed and why.
- Before a large refactor, explain the plan and wait for approval.
- Keep `TODO(verify):` markers. Do not remove them unless the matching recon data has been confirmed in writing.
- Never mark live-site behavior as tested. The live sites are verified only after recon.
- If something in the spec is unclear, ask. Do not invent an answer.

## Open items (from the spec, section 12)

- Whether docket numbers come from the handdown PDFs (assumed yes).
- Decision file names and layout.
- How NYSCEF shows multiple cases for one docket.
- Whether documents open in a new tab instead of downloading.

## Git / Workflow rules

- Always check `.gitignore` and `git status` before staging, committing, or pushing. Never stage runtime data, browser profiles, downloaded PDFs, logs, secrets, or `.venv`. If a new generated/local folder or file appears, add it to `.gitignore` first before running `git add`.

## graphify

This project has a knowledge graph at graphify-out/ with god nodes, community structure, and cross-file relationships.

Rules:
- When graphify-out/graph.json exists, use the graph before your first grep, search or source-file read for a codebase question, and put this rule in every subagent prompt that explores code. For a precise structural lookup, run a terse `file:line` command — `graphify def NAME`, `graphify callers NAME` / `graphify callees NAME` (add `--depth 3` for callers of callers), `graphify chain FROM TO`, `graphify importers FILE`, `graphify tests NAME`, or `graphify outline FILE`; `callers` already cross-checks with rg, so do not grep again to confirm. Use `graphify query "<question>"` for a broad question about how a feature spans files. Read raw files only for the lines these commands point to. Use `graphify path "<A>" "<B>"` for relationships and `graphify explain "<concept>"` for focused concepts. When the answer is under a Markdown heading, `graphify section "<heading>"` prints that section's text, so the .md need not be opened. These return a scoped subgraph, usually much smaller than GRAPH_REPORT.md or raw grep output.
- If graphify-out/wiki/index.md exists, use it for broad navigation instead of raw source browsing.
- Read graphify-out/GRAPH_REPORT.md only for broad architecture review or when query/path/explain do not surface enough context.
- After modifying code, run `graphify update .` to keep the graph current (AST-only, no API cost).
- A committed graphify-out/graph.json is rewritten whole on every build, so a large diff to it in a pull request is expected. Do not flag it as churn or suggest skipping the graph rebuild or its hooks.
