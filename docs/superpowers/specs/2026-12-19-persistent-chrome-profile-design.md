# Persistent Dedicated Chrome Profile for NY AD2 — Design

Status: Proposed (replaces the fresh-temp-profile design of the same day)

## Intent and why

The app should reuse one dedicated Chrome profile across runs, the same pattern
as the reference automation tool (`C:\Users\delot\Downloads\BPM_Data\.chrome_profile`).
That tool's profile stores exactly what matters: the Cloudflare cookies
(`__cf_bm`, `cf_clearance` for `.www.nycourts.gov`) — so once a run passes the
Cloudflare challenge, later runs keep the clearance and skip re-challenging.

The user picked: **own dedicated profile folder** for this app (not the other
tool's folder — no lock conflicts if both tools run at once), on **Google
Chrome** (`channel="chrome"`) for NY_AD2.

A second request folded into this design: **keep Chrome open after Connect and
reuse it for scanning.** Today the Connect worker kills the browser the moment
Connect succeeds (`worker.py` calls `adapter.terminate_browser()` after
retrieval) — the user sees the window vanish. Chrome must stay open between
Connect and Scan, and is torn down only on app close or explicit Disconnect.

## Goals

- NY_AD2 launches Google Chrome with a persistent, app-owned profile dir, so
  Cloudflare clearance and cookies survive across app runs (written to disk in
  the profile, so they survive even a browser restart).
- Connect leaves Chrome and its verified tab open; Scan (and a second Connect)
  re-attach to the still-running browser instead of launching a new one.
- Teardown of the Chrome process happens only on app close or explicit
  Disconnect — never between Connect and Scan.
- Browser stays a real Chrome started via `subprocess.Popen` + `connect_over_cdp`
  (unchanged standard).
- Keep in-page fetch PDF downloads and strict per-docket blocking (already done).

## Non-goals / anti-goals

- No `launch_persistent_context`, no `playwright.chromium.launch()`, no extra
  launch args, no custom user agent, no `--disable-extensions`.
- No sharing of the other tool's profile folder.
- No SettingsDialog browser switcher.
- No change to download or blocking behavior.
- No profile-directory deletion at teardown: the persistent profile is kept
  (it holds the Cloudflare clearance). The request's phrase "clean up the
  temporary profile directory" is stale wording from the superseded
  temp-profile design.

## Constraints (unchanged from the standard)

- 4 clean launch flags only (`--remote-debugging-port`, `--user-data-dir`,
  `--no-first-run`, `--no-default-browser-check`).
- `msedge` stays supported in `resolve_browser_executable` for future courts;
  only NY_AD2's config flips to `chrome`.
- Pure modules stay pure; GUI reaches the browser only through `collect.py`;
  UI never freezes (QThread + signals).

## Approaches considered

1. **Fresh temp profile per run** (previous design) — rejected by the user: it
   discards `cf_clearance` every run, so Cloudflare may challenge every time.
2. **Reuse the other tool's profile folder** — rejected: lock conflicts if both
   tools run simultaneously.
3. **Own dedicated persistent profile folder + Chrome** (chosen) — same value
   as the reference tool, isolated locks.

## Parts decided (and how small this got)

Current code already implements the persistent pattern:
`CDPBrowserSession` launches with the 4 clean flags against a per-app profile
dir, keeps a module registry + persisted `cdp_port.txt` for re-attach, and
`close()` only detaches Playwright (browser keeps running). So the remaining
work is a browser/channel flip plus wording, not new machinery:

- **Profile folder:** switch NY_AD2 from `log_dir/browser_profile` (Edge data)
  to a new **`log_dir/chrome_profile`**. Chrome must not inherit the old Edge
  profile data. The old `browser_profile` folder is left untouched.
- **Re-attach stays (and becomes the Connect/Scan path):** when the user clicks
  Connect or Scan and an app-launched Chrome is still alive, the session
  attaches to it via the existing in-run registry / persisted-port
  (`cdp_port.txt`) machinery — preserving cookies, Cloudflare clearance, and
  session state. A fresh launch happens only when no app-launched Chrome is
  running. `CDPBrowserSession._launch_and_attach()` already does this; nothing
  new to build.
- **Connect keeps the browser open:** remove the `adapter.terminate_browser()`
  call at `worker.py:316`. On success, the Connect worker stays in its wait
  loop (alive until disconnect), so the browser window and verified tab remain
  open. Disconnect (button toggle or app close) sets `stop_event`; the worker
  exits through `finally: adapter.close()` (disconnect-only).
- **Teardown on app close / explicit Disconnect only:** the browser process is
  killed only when the user closes BPM Court AutoScan or clicks the Connected
  button to Disconnect — never between Connect and Scan. Today app close only
  detaches (`_disconnect_court_browser` → `request_disconnect` → `close()`);
  this design adds a terminate after the worker finishes disconnecting.
  `close()` itself never kills the browser; `terminate()` gains the
  app-close/Disconnect role alongside failed launches.
- **Channel:** `config/ny_ad2.yaml` `browser.channel: msedge` → `chrome`;
  `ny_ad2` docstrings/logs Edge→Chrome; `worker.py` warm-context docstring
  likewise.
- **Reset:** `reset.py` clears `chrome_profile` (not `browser_profile`).
- **Tests:** adapter tests re-target chrome.exe paths and the new profile dir;
  new lifecycle tests pin (a) Connect success does not terminate the browser
  and (b) app-close disconnect path terminates the browser process.
- **Doc sync:** CLAUDE.md Browser Automation Standard sentence (both channels
  supported, NY_AD2 = chrome, persistent `chrome_profile`); workflow guide
  Step 3 wording (Chrome + persistent profile keeping Cloudflare clearance);
  PROJECT_STATUS.md entry.

## Left to the builder

- Exact test edits in `tests/test_ny_ad2_adapter.py` (paths/assertions).
- Exact wording in guide/doc files, consistent with the above.
- Live Cloudflare behavior is `TODO(verify)` until recon on a work PC.
