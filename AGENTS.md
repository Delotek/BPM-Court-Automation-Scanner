# Shared Agent Instructions

These instructions apply to AI coding agents and automation tools working in this
repository. Keep project context in the repository so it is available across tools
and sessions.

## Read before making changes

1. Read the latest dated entry and **Current handoff** in `docs/PROJECT_STATUS.md`.
2. Read `CLAUDE.md` for the project's domain rules and GUI lock, even when using a
   different coding tool.
3. Read the relevant sections of
   `docs/notes/BPM_COURT_AUTOSCAN_RECREATION_PROMPT_v3.md` before changing behavior.
   It is the authoritative requirements document; status notes do not override it.
4. Read `README.md` when changing setup, commands, or user-facing workflows.
5. Inspect the worktree and relevant files before editing. Preserve existing
   user/agent changes and do not infer who made them from the diff.

## Keep the handoff current

At the end of every coding or documentation task:

- Update the **Current handoff** section in `docs/PROJECT_STATUS.md` when the known
  state, validation results, blockers, or open questions change.
- Add a dated entry at the top of its change history. State what changed and why,
  list the files touched, and record exact test/build commands and results.
- Say when checks were not run and why. Distinguish automated tests and saved
  recon evidence from live-site or physical-screen verification.
- Record user-made and tool-made changes neutrally; do not claim authorship unless
  it is known. Preserve older entries rather than rewriting the history.

Use the smallest relevant test command, then run broader checks when needed. Never
claim a check passed unless it was actually run. Do not mark live-site behavior as
verified based only on mocks or unit tests.

## Project-specific constraints

Follow all non-negotiable rules and the GUI & Layout Lock in `CLAUDE.md`. In
particular, do not guess URLs or page elements: selectors belong in
`config/ny_ad2.yaml`, and an `UNVERIFIED` selector must block that browser stage
until confirmed by recon. Do not change behavior defined by the spec without
clarification.

### Browser Automation Standard

All current and future court adapters must launch their browser through
`bpm_court_autoscan/browser_session.py` (`CDPBrowserSession`): a real Chrome/Edge
started with `subprocess.Popen` (only `--remote-debugging-port`,
`--user-data-dir`, `--no-first-run`, `--no-default-browser-check`) and driven via
Playwright `connect_over_cdp`. Do NOT use `launch_persistent_context` or
`playwright.chromium.launch()` in production court flows. Each court can share
the default profile or pass its own `profile_dir`; see the Browser Automation
Standard section in `CLAUDE.md`.

