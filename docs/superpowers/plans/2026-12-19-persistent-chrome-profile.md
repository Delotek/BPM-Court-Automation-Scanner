# Persistent Chrome Profile + Keep-Browser-Open Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** NY AD2 collection uses a persistent dedicated Chrome profile (`log_dir/chrome_profile`) so Cloudflare cookies survive across runs, and the browser stays open after Connect until app close or explicit Disconnect.

**Architecture:** Keep the existing `CDPBrowserSession` launch path unchanged (registry re-attach + persisted `cdp_port.txt` already work). Two behavior changes only: (1) `ConnectBrowserWorker.run()` no longer calls `adapter.terminate_browser()` after Connect success — the worker falls into its wait loop until `request_disconnect()`; (2) after the disconnect worker finishes, the GUI additionally terminates the browser process (app close and explicit Disconnect both route through `_disconnect_court_browser`). Everything else is a config flip (`channel: chrome`), a profile-folder rename (`browser_profile` → `chrome_profile`), docstring/doc wording, and test re-targeting.

**Tech Stack:** Python 3, PySide6, Playwright `connect_over_cdp`, pytest, subprocess.Popen.

**Spec:** `docs/superpowers/specs/2026-12-19-persistent-chrome-profile-design.md` (user-approved; its "clean up the temporary profile directory" wording from the keep-browser-open paste is explicitly stale — the profile directory is NEVER deleted at teardown).

## Global Constraints

- Launch flags stay exactly `--remote-debugging-port`, `--user-data-dir`, `--no-first-run`, `--no-default-browser-check` (plus nothing; no `--disable-extensions`, no custom UA, no automation switches).
- No `launch_persistent_context`; no `playwright.chromium.launch()` in production court flows.
- `resolve_browser_executable` keeps supporting msedge; only `config/ny_ad2.yaml` flips to `chrome`.
- `ny_ad2.py` code defaults (channel `"msedge"` at lines 160/182) stay unchanged — only the config value flips.
- The profile directory is never deleted at teardown. Old `log_dir/browser_profile` folder is left untouched on disk (only referenced by nothing going forward).
- Pure modules stay pure (`browser_session.py`, `ny_ad2.py` must not import PySide6 at module level).
- GUI never calls Playwright directly; all browser work through `collect.py`/adapter.
- No network activity on launch; only Connect fetches.
- Do not mark live-site behavior as tested; keep `TODO(verify):` markers. Live Cloudflare behavior is `TODO(verify)` until recon.
- Auto-Sync Maintenance Rule: `ny_workflow_guide.py` changes land in the same commit as the scraping-logic change.
- GUI & Layout Lock: no widget/color/layout changes.

## Review Focus

- Live Cloudflare clearance survival (`cf_clearance` for `.www.nycourts.gov` persists in `chrome_profile` across app restarts) — TODO(verify) until recon on a work PC; the design pins the mechanism (persistent `--user-data-dir`), not the site outcome.
- Re-attach after app restart while the user's Chrome is still open: `_launch_and_attach` must reuse the persisted CDP port, not spawn a second Chrome — pinned by existing adapter tests (Task 4 re-targets them).
- Disconnect during Connect's fetch (not just after): browser must still terminate — pinned by the existing `test_connect_worker_failure_keeps_browser_open_until_disconnect` + the new GUI disconnect-terminates test.
- Factory Reset with the old folder present: reset clears only `chrome_profile`, never touches the stale `browser_profile` folder — pinned in Task 5.
- Connect success must not emit `browser_closed` or reset UI state — pinned by keeping the thread alive in the wait loop (Task 3's rewritten test).

---

### Task 1: Flip NY AD2 channel to Chrome in config

**Files:**
- Modify: `config/ny_ad2.yaml:24-25`

**Interfaces:**
- Consumes: existing `browser.channel` validation in `ny_ad2.py` (`{"chrome", "msedge", "chromium"}`).
- Produces: `channel: chrome` — every later task assumes the adapter resolves to Chrome.

- [ ] **Step 1: Edit the config**

```yaml
browser:
  channel: chrome
```

- [ ] **Step 2: Verify config loads**

Run: `python -c "from bpm_court_autoscan.store import load_config; c = load_config('config/ny_ad2.yaml'); print(c['browser']['channel'])"`
Expected: `chrome`

- [ ] **Step 3: Run adapter tests**

Run: `python -m pytest tests/test_ny_ad2_adapter.py -q`
Expected: PASS (tests inject their own channel/config; the config flip must not break them)

- [ ] **Step 4: Commit**

```bash
git add config/ny_ad2.yaml
git commit -m "config: NY AD2 browser channel msedge -> chrome"
```

### Task 2: Rename profile dir to chrome_profile in ny_ad2.py + wording

**Files:**
- Modify: `bpm_court_autoscan/ny_ad2.py:217` (profile dir), `~163-177` (open() docstring), `~207` (cdp error message), `~64` (InlinePdf docstring)
- Test: `tests/test_ny_ad2_adapter.py:1256,1311,1387,1422`

**Interfaces:**
- Consumes: `resolve_log_dir(self.config)` returning the log dir Path.
- Produces: `profile_dir=resolve_log_dir(self.config) / "chrome_profile"` — reset.py (Task 5) and .gitignore (Task 7) use the same name.

- [ ] **Step 1: Update the failing path assertions**

In `tests/test_ny_ad2_adapter.py`, change the `browser_profile` path assertions (lines ~1256, ~1311, ~1387, ~1422) to expect `chrome_profile`:

```python
assert "chrome_profile" in str(<profile_dir_argument_under_assert>)
```

(Keep each test's surrounding structure; only the folder-name literal changes.)

- [ ] **Step 2: Run tests to verify they fail**

Run: `python -m pytest tests/test_ny_ad2_adapter.py -q`
Expected: FAIL on the four retargeted assertions (`browser_profile` still produced)

- [ ] **Step 3: Implement in ny_ad2.py**

- Line 217: `profile_dir=resolve_log_dir(self.config) / "browser_profile"` → `/ "chrome_profile"`.
- open() docstring (~163-177): Edge / permanent `browser_profile` wording → Chrome / persistent `chrome_profile` (mention Cloudflare cookies surviving across runs).
- cdp_url error message (~207): "Start Edge with --remote-debugging-port" → "Start Chrome with --remote-debugging-port".
- InlinePdf docstring (~64): "the Edge renderer's own TLS stack" → "the Chrome renderer's own TLS stack".
- Do NOT touch lines 160/182 (`self._effective_channel = "msedge"` and default `"msedge"`) — code defaults stay per spec.

- [ ] **Step 4: Run tests to verify they pass**

Run: `python -m pytest tests/test_ny_ad2_adapter.py -q`
Expected: PASS (all)

- [ ] **Step 5: Commit**

```bash
git add bpm_court_autoscan/ny_ad2.py tests/test_ny_ad2_adapter.py
git commit -m "feat: NY AD2 uses persistent chrome_profile under log dir"
```

### Task 3: Keep browser open after Connect success

**Files:**
- Modify: `bpm_court_autoscan/gui/worker.py:315-317` (remove terminate-on-success), `~345` (stale docstring)
- Test: `tests/test_gui_connect.py:81` (rewrite `test_connect_worker_closes_browser_automatically_after_success`)

**Interfaces:**
- Consumes: `ConnectBrowserWorker.request_disconnect()` (sets `stop_event`), `adapter.terminate_browser()` / `adapter.close()` on `_FakeAdapter` (already exists with `terminated`/`closed` flags).
- Produces: Connect success leaves the worker thread alive in its wait loop; only `request_disconnect()` ends it. Task 4's GUI test relies on the worker exiting on disconnect.

- [ ] **Step 1: Rewrite the success-path test**

Replace `test_connect_worker_closes_browser_automatically_after_success` (line 81) with:

```python
def test_connect_worker_keeps_browser_open_after_success():
    # Wire worker with _FakeAdapter/_FakeCollect as in the existing tests
    # (monkeypatch NYAD2Adapter + collect.retrieve_all_months_documents,
    # DirectConnection signals, worker.run() in a threading.Thread).
    # After months_loaded fires:
    assert not done_event_is_set_within_0p5s        # thread stays alive
    assert adapter.terminated is False
    # Then:
    worker.request_disconnect()
    assert thread_joins_within_2s
    assert adapter.terminated is False              # worker never terminates
    assert adapter.closed is True                   # finally: adapter.close()
```

Use the same poll-loop helper style as the neighboring tests (`threading.Event().wait(0.05)`); the 0.5s stay-alive window is enough to prove no auto-exit.

- [ ] **Step 2: Run test to verify it fails**

Run: `python -m pytest tests/test_gui_connect.py::test_connect_worker_keeps_browser_open_after_success -v`
Expected: FAIL — current code terminates and returns after success

- [ ] **Step 3: Remove the terminate-on-success block**

Delete `worker.py:315-317`:

```python
    if not retrieval_failed and not self.stop_event.is_set():
        adapter.terminate_browser()
        return
```

so success falls through into the existing `while not self.stop_event.wait(0.25):` loop.

- [ ] **Step 4: Fix the stale docstring**

`worker.py` ~345 in `make_fetch_months_worker._discover_month_links_inline`: "routed through NYAD2Adapter's warm, persistent browser_profile context so no second cold browser or duplicate Edge process is ever launched" → Chrome / `chrome_profile` wording.

- [ ] **Step 5: Run the full connect test file**

Run: `python -m pytest tests/test_gui_connect.py -q`
Expected: PASS — the failure/navigation/close-during-connect tests (lines 128, 173, 190, 227, 252, 272) must pass unchanged

- [ ] **Step 6: Commit**

```bash
git add bpm_court_autoscan/gui/worker.py tests/test_gui_connect.py
git commit -m "feat: keep court browser open after Connect until Disconnect"
```

### Task 4: Terminate browser process on Disconnect / app close

**Files:**
- Modify: `bpm_court_autoscan/gui/main_window.py:927` (`_disconnect_court_browser`)
- Test: `tests/test_gui_connect.py` (or the GUI test module that stubs the worker — add one test)

**Interfaces:**
- Consumes: Task 3 (worker exits on `request_disconnect()`), `worker.wait(10000)` already in `_disconnect_court_browser`, `NYAD2Adapter.terminate_browser()` (kills process + clears registry + persisted port).
- Produces: after the disconnect worker finishes, the browser process is terminated. Reached from both the Connected→Disconnect button toggle and closeEvent (~1101).

- [ ] **Step 1: Write the failing GUI test**

Add a test that drives `_disconnect_court_browser` with a stubbed worker and asserts `terminate_browser` was called after the worker finishes:

```python
def test_disconnect_court_browser_terminates_browser_process():
    # Stub ConnectBrowserWorker with a fake exposing request_disconnect(),
    # run/wait/stop_event, and record adapter.terminate_browser() via the
    # fake adapter registry the same way existing GUI tests stub it.
    # Call window._disconnect_court_browser().
    assert worker.request_disconnect_was_called
    assert adapter.terminate_browser_was_called_after_worker_finished
```

Match however the existing GUI tests stub `ConnectBrowserWorker` (check `tests/test_collect_tab_verification_ui.py` / `tests/test_gui_smoke.py` for the established pattern before writing).

- [ ] **Step 2: Run test to verify it fails**

Run: `python -m pytest <that test file>::test_disconnect_court_browser_terminates_browser_process -v`
Expected: FAIL — no terminate call exists today

- [ ] **Step 3: Implement in `_disconnect_court_browser`**

After the existing `worker.wait(10000)` + success branch (and after the UI state reset), terminate the browser process via the app's adapter handle. If the worker already released the adapter, terminate through a fresh `NYAD2Adapter` handle constructed with the same config (its `terminate_browser()` clears the registry + persisted port and kills the process by profile dir) — or, if the module registry exposes a cleaner kill-by-profile API on `CDPBrowserSession`, prefer that. Log the terminate through `on_log`/Scan Log. Never delete the profile directory.

- [ ] **Step 4: Run GUI tests**

Run: `python -m pytest tests/test_gui_connect.py tests/test_gui_smoke.py tests/test_collect_tab_verification_ui.py -q`
Expected: PASS

- [ ] **Step 5: Commit**

```bash
git add bpm_court_autoscan/gui/main_window.py <test file>
git commit -m "feat: terminate court browser process on Disconnect and app close"
```

### Task 5: Factory Reset clears chrome_profile

**Files:**
- Modify: `bpm_court_autoscan/reset.py:17,38`
- Test: `tests/test_factory_reset.py:24-25,43,85`

**Interfaces:**
- Consumes: `chrome_profile` name from Task 2.
- Produces: reset paths list `[log_dir/"state", log_dir/"screenshots", log_dir/"chrome_profile"]`.

- [ ] **Step 1: Update reset tests**

In `tests/test_factory_reset.py`, change `browser_profile` fixture dirs and assertions (lines ~24-25, ~43, ~85) to `chrome_profile`. Add one assertion that a stale `browser_profile` directory, if present, is NOT removed by reset.

- [ ] **Step 2: Run tests to verify they fail**

Run: `python -m pytest tests/test_factory_reset.py -q`
Expected: FAIL (reset still targets `browser_profile`)

- [ ] **Step 3: Implement in reset.py**

- Line 17: `log_dir / "browser_profile"` → `log_dir / "chrome_profile"`.
- Line 38: `for sub in ("state", "screenshots", "browser_profile"):` → `("state", "screenshots", "chrome_profile")`.
- Old `browser_profile` folder on disk is intentionally left alone.

- [ ] **Step 4: Run tests to verify they pass**

Run: `python -m pytest tests/test_factory_reset.py -q`
Expected: PASS

- [ ] **Step 5: Commit**

```bash
git add bpm_court_autoscan/reset.py tests/test_factory_reset.py
git commit -m "feat: factory reset clears chrome_profile, leaves legacy browser_profile"
```

### Task 6: .gitignore the new profile folder

**Files:**
- Modify: `.gitignore:35`

- [ ] **Step 1: Add the entry**

Below the existing `browser_profile/` line add:

```
chrome_profile/
```

- [ ] **Step 2: Verify git status is clean of profile noise**

Run: `git status --short`
Expected: no `chrome_profile/` entries (folder is ignored once it exists)

- [ ] **Step 3: Commit**

```bash
git add .gitignore
git commit -m "chore: gitignore chrome_profile"
```

### Task 7: Doc sync (CLAUDE.md, workflow guide, PROJECT_STATUS.md)

**Files:**
- Modify: `CLAUDE.md:46` (Browser Automation Standard sentence)
- Modify: `bpm_court_autoscan/gui/ny_workflow_guide.py:151` (Step 3 wording)
- Modify: `docs/PROJECT_STATUS.md` (new entry at top per AGENTS.md)
- Modify: `scripts/regen_workflow_guide.py` only if the guide regen flow requires it

**Interfaces:**
- Consumes: everything above is landed.
- Produces: docs match shipped behavior.

- [ ] **Step 1: CLAUDE.md**

Line ~46: "Each court can share the default profile (`browser_profile` under the log dir)" → `chrome_profile`, and note the profile is persistent so Cloudflare clearance survives across runs, and that the browser is terminated only on Disconnect or app close.

- [ ] **Step 2: Workflow guide (Auto-Sync Maintenance Rule — same commit as scraping change)**

`ny_workflow_guide.py:151`: "under the logs folder (browser_profile). The profile keeps hCaptcha..." → Chrome + `chrome_profile` wording; mention the persistent profile keeps Cloudflare clearance, and the browser stays open after Connect until Disconnect or app close.

- [ ] **Step 3: PROJECT_STATUS.md**

New entry describing: chrome channel flip, persistent `chrome_profile`, keep-browser-open after Connect, teardown on Disconnect/app-close, profile never deleted; tests run and results; live Cloudflare clearance marked TODO(verify) until recon.

- [ ] **Step 4: Full verification**

Run: `python -m compileall -q bpm_court_autoscan`
Expected: no output (clean)

Run: `python -m pytest -q`
Expected: 260+ passing, 0 failing

- [ ] **Step 5: Commit**

```bash
git add CLAUDE.md bpm_court_autoscan/gui/ny_workflow_guide.py docs/PROJECT_STATUS.md
git commit -m "docs: persistent Chrome profile + keep-browser-open behavior"
```
