# Design: Fresh clean browser profile per app run

Date: 2026-12-19
Status: Approved (user picked fresh temp profile over wiping the persistent profile)

## Intent and why

The Playwright-controlled browser window must behave like a normal, freshly
opened browser: no signed-in Microsoft/Google accounts, no extensions, no
stale cookies or Cloudflare state from previous runs. Evidence: manual NYSCEF
case search spun endlessly in the automated window while the same docket
(2024-13502) loaded and downloaded fine in a normal browser window; a
persistent shared profile and cross-run CDP re-attach are the suspected
interference. The fresh temp profile + CDP standard supports both `chrome`
and `msedge` per court config; `NY_AD2` (NYSCEF) is set to `channel="chrome"`
(installed Google Chrome), per user decision 2026-12-19. `msedge` stays
supported for future courts.

## Goals

- Every app run launches the court browser with a unique, empty, temporary
  user-data-dir (no synced accounts, extensions, or stale cookies).
- Within one app run, Connect, handdowns loading, NYSCEF Case Search, manual
  verification, and PDF downloads share that one browser/context (login state
  persists across stages during the run).
- Closing the browser/app tears down cleanly: terminate the launched browser,
  delete the temp profile — no zombie processes, no profile locks.
- Keep the existing download behavior unchanged (in-page fetch, %PDF check,
  Content-Disposition naming, flat NY_AD2\<list_folder>\ destination,
  COLLISION never overwrite) and per-docket blocking.

## Non-goals / anti-goals

- No `launch_persistent_context`, no `playwright.chromium.launch()`, no extra
  launch args, no custom user agent (Browser Automation Standard).
- No wiping of the old persistent `browser_profile` directory (locked-profile
  risk on crashed runs).
- No changes to selectors, URLs, or collection logic.

## Constraints

- Launch still via `subprocess.Popen` with only the 4 clean flags:
  `--remote-debugging-port`, `--user-data-dir`, `--no-first-run`,
  `--no-default-browser-check`.
- Channel is per-court config; `NY_AD2` uses `channel: chrome`, `msedge` stays
  supported for future courts. No cross-channel fallback.
- No user-facing browser switcher in `SettingsDialog`.
- Pure modules stay pure; GUI still goes through `collect.py`.
- Docket Order Invariant unaffected.

## Approaches considered

1. **Unique temp profile per app run (chosen)** — `tempfile.mkdtemp` user-data-dir
   created at first launch in a run; registry + in-run sharing kept; teardown
   terminates the browser and deletes the dir. Fresh state guaranteed by
   construction; no stale-lock risk. Trade-off: per-run Cloudflare/NYSCEF
   clearance starts empty (same as a normal fresh browser window).
2. Wipe the persistent `browser_profile` before each launch — rejected:
   deleting a locked profile from a crashed run fails or destroys state
   unpredictably.
3. Keep the persistent profile as-is — rejected: that is the interference
   being removed (stale cookies/accounts, cross-run re-attach).

## Parts decided

- `CDPBrowserSession` gains `fresh_profile: bool = True` behavior: when the
  caller passes no `profile_dir`, a unique temp dir is created; the session
  records that it owns the dir and deletes it on terminate/close teardown.
- Cross-run re-attach (persisted `cdp_port.txt`) is removed for fresh-profile
  sessions: a temp dir from a previous run is gone anyway, so a previous run's
  browser is never re-attached to. The in-run `_CDP_SESSIONS` registry stays
  so all sessions in one run share the same browser for the same temp profile.
- `ny_ad2.open()` no longer passes `log_dir/browser_profile`; it lets the
  session create the fresh temp profile.
- `config/ny_ad2.yaml` sets `browser.channel: chrome` (installed Google
  Chrome for NYSCEF); `msedge` remains valid for future court configs.
- Adapter `close()`/teardown now terminates the browser it launched and
  removes the temp dir (CLAUDE.md's "disconnect never kills the browser" line
  is updated to reflect the user-approved fresh-profile teardown).
- No SettingsDialog browser switcher; channel is config-driven per court.

## What's left to the builder

- Exact placement of temp-dir creation/cleanup and how "app close" triggers
  teardown in the GUI worker lifecycle.
- Test updates (profile naming, re-attach tests, teardown assertions).
- Keeping `TODO(verify):` markers and never marking live-site behavior tested.
