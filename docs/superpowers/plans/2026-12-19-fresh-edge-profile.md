# Fresh Browser Profile Per Run Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Every app run launches a fresh, isolated browser (per court config; `NY_AD2` uses Google Chrome) with a unique temporary profile and tears it down cleanly (terminate + delete temp dir), while the in-page PDF download and per-docket blocking behavior stay unchanged.

**Architecture:** `CDPBrowserSession` gains fresh-profile behavior: when the caller passes no `profile_dir`, the session creates a unique temp user-data-dir via `tempfile.mkdtemp`, records ownership, and on teardown terminates the launched browser process and deletes the temp dir. Cross-run CDP re-attach (persisted `cdp_port.txt`) is removed; the in-run `_CDP_SESSIONS` registry is kept so all sessions in one run share one browser. `ny_ad2.open()` stops passing `profile_dir`, so every adapter run gets the fresh behavior. The browser channel is per-court config: `config/ny_ad2.yaml` changes from `channel: msedge` to `channel: chrome`; `msedge` stays supported for future courts.

**Tech Stack:** Python, Playwright sync API (`connect_over_cdp`), `subprocess.Popen`, `tempfile`, PySide6 QThread worker (lifecycle unchanged).

**Spec:** `docs/superpowers/specs/2026-12-19-fresh-edge-profile-design.md`

## Global Constraints

- Launch args are exactly: `--remote-debugging-port=<port>`, `--user-data-dir=<dir>`, `--no-first-run`, `--no-default-browser-check` (`_CLEAN_LAUNCH_FLAGS`). Nothing else — `_FORBIDDEN_LAUNCH_ARGS` stay forbidden.
- Channel is per-court config; `config/ny_ad2.yaml` sets `channel: chrome`; `msedge` stays supported in `resolve_browser_executable` and the launcher for future courts. No cross-channel fallback. No `launch_persistent_context`, no `playwright.chromium.launch()`, no custom user agent, no `--disable-extensions`, no user-facing browser switcher in `SettingsDialog`.
- No selector, URL, or collection-flow changes. Docket Order Invariant unaffected. Keep `TODO(verify):` markers. Never mark live-site behavior as tested.
- Pure modules stay pure (`settings.py` etc. — no Playwright/PySide6 imports added).
- GUI never calls Playwright directly; existing worker lifecycle (`adapter.close()` / `adapter.terminate_browser()`) drives teardown — no new GUI plumbing.
- In-run `_CDP_SESSIONS` registry shared-browser behavior is preserved for explicitly-passed profile dirs too.

## Review Focus

- **Crashed-run temp dir leak:** if the app crashes or is killed, the temp profile dir under `%TEMP%` is orphaned — a reasonable person expects best-effort cleanup on the paths we control and acceptance of OS-level temp cleanup otherwise. Test: Task 2's failure-path teardown test.
- **Terminate-then-delete ordering:** Chromium on Windows holds locks inside its user-data-dir; the temp dir must be deleted only after the process is confirmed gone, and a failed delete must never raise into the caller. Test: Task 2's teardown-ordering test.
- **Concurrent sessions sharing the temp profile:** two `CDPBrowserSession` objects created with `profile_dir=None` in one run must share the same browser and temp dir via the registry, and only the last teardown deletes the dir. Test: Task 1's registry-share test + Task 2's shared-teardown test.
- **cdp_url external-attach path unchanged:** `ny_ad2.open(cdp_url=...)` must still attach to an externally supplied endpoint with no temp dir created and no process owned. Test: Task 4's unchanged-path test.
- **Worker close() paths:** ConnectBrowserWorker success path (`terminate_browser`), finally paths (`close`), and app-close flow must all reach the new teardown without changes. Test: Task 4's adapter-level terminate/close tests.

---

### Task 1: Fresh temp profile creation in `CDPBrowserSession`

**Files:**
- Modify: `bpm_court_autoscan/browser_session.py` (`__init__`, `_launch_and_attach`)
- Test: `tests/test_browser_session.py`

**Interfaces:**
- Consumes: existing `free_tcp_port()`, `wait_for_cdp_endpoint()`, `cdp_endpoint_alive()`, `resolve_browser_executable()`, `_CLEAN_LAUNCH_FLAGS`, `_CDP_SESSIONS` registry, `_log_browser_info()`.
- Produces: `CDPBrowserSession.__init__(self, channel="chrome", profile_dir=None, executable_path=None, on_log=None)` — when `profile_dir is None`, `self.profile_dir = Path(tempfile.mkdtemp(prefix="bpm_court_autoscan_browser_"))`; otherwise `Path(profile_dir)`. `self.owns_profile: bool` is set to `True` only by the fresh-launch branch of `_launch_and_attach` (the session that launched the browser owns its temp dir; registry re-attach sessions keep `False`). Fresh-profile sessions never read or write `cdp_port.txt`. Registry key stays `str(self.profile_dir)`. Log line mode becomes `Mode: fresh temporary profile` when `owns_profile` else `Mode: persistent profile`.

- [ ] **Step 1: Write the failing tests**

Append to `tests/test_browser_session.py` (harness helpers `_make_session`, `_patch_launch`, `clean_registry` already exist; `_make_session(tmp_path, **kwargs)` currently defaults to `profile_dir=tmp_path / "profile"`):

```python
def test_fresh_profile_creates_temp_dir_when_profile_dir_omitted(
    tmp_path, clean_registry, monkeypatch
):
    proc, manager, argvs = _patch_launch(monkeypatch)
    session = _make_session(tmp_path, profile_dir=None)
    session.open()

    assert session.owns_profile is True
    assert session.profile_dir is not None
    assert session.profile_dir != tmp_path / "profile"
    assert str(session.profile_dir) not in str(tmp_path)
    assert argvs[2] == f"--user-data-dir={session.profile_dir}"


def test_explicit_profile_dir_does_not_own_profile(tmp_path, clean_registry, monkeypatch):
    proc, manager, argvs = _patch_launch(monkeypatch)
    session = _make_session(tmp_path, profile_dir=tmp_path / "profile")
    session.open()

    assert session.owns_profile is False
    assert not (tmp_path / "profile" / "cdp_port.txt").exists()
    assert len(argvs) == 1


def test_fresh_profile_sessions_share_browser_within_run(
    tmp_path, clean_registry, monkeypatch
):
    proc, manager, argvs = _patch_launch(monkeypatch)
    first = _make_session(tmp_path, profile_dir=None)
    first.open()
    second = _make_session(tmp_path, profile_dir=None)
    second.open()

    assert len(argvs) == 1
    assert second.process is proc
    assert second.profile_dir == first.profile_dir
    # The re-attached session must NOT own the shared temp dir.
    assert second.owns_profile is False
```

- [ ] **Step 2: Run tests to verify they fail**

Run: `python -m pytest tests/test_browser_session.py::test_fresh_profile_creates_temp_dir_when_profile_dir_omitted -q`
Expected: FAIL — `_make_session` currently defaults to a profile dir; `owns_profile` attribute does not exist (AssertionError).

- [ ] **Step 3: Implement in `bpm_court_autoscan/browser_session.py`**

In `__init__`: keep the `profile_dir: Path | str | None = None` signature. When `profile_dir is None`, set `self.profile_dir = Path(tempfile.mkdtemp(prefix="bpm_court_autoscan_browser_"))` and `self.owns_profile = False` (ownership is decided at launch time, not construction — see below); otherwise `self.profile_dir = Path(profile_dir)` and `self.owns_profile = False`. Import `tempfile` at module top.

In `_launch_and_attach`, set `self.owns_profile = True` only in the fresh-launch branch (the session that actually launched the browser process owns its temp dir). A session that re-attaches via the in-run registry — including one that was constructed with `profile_dir=None` and adopted the first session's temp dir — keeps `owns_profile = False`, so the first teardown does not delete the dir under it.

In `_launch_and_attach`: fresh-profile sessions skip the persisted-port re-attach branch entirely (handled fully in Task 3; for this task just ensure the temp dir reaches `subprocess.Popen` as `--user-data-dir={self.profile_dir}` and the registry key is `str(self.profile_dir)`). Update `_log_browser_info` so the mode text is `Mode: fresh temporary profile` when `self.owns_profile` else `Mode: persistent profile`.

- [ ] **Step 4: Run tests to verify they pass**

Run: `python -m pytest tests/test_browser_session.py -q`
Expected: PASS (new tests pass; some existing tests that rely on persisted-port behavior may fail — those are fixed in Task 3).

- [ ] **Step 5: Commit**

```bash
git add bpm_court_autoscan/browser_session.py tests/test_browser_session.py
git commit -m "feat: fresh temp profile creation in CDPBrowserSession"
```

---

### Task 2: Ownership teardown — terminate + delete temp dir

**Files:**
- Modify: `bpm_court_autoscan/browser_session.py` (`disconnect`, `terminate`, module docstring, class docstring)
- Test: `tests/test_browser_session.py`

**Interfaces:**
- Consumes: `self.owns_profile` from Task 1, `_terminate_process()`, `_CDP_SESSIONS` registry.
- Produces: `terminate()` on an owned session terminates the process, pops the registry entry, and best-effort deletes the temp dir (`shutil.rmtree(ignore_errors=True)`). `disconnect()` on an owned session also terminates + deletes (replaces the "leave the browser running" behavior for owned sessions only). `disconnect()`/`terminate()` on a caller-provided profile keep today's semantics (disconnect leaves the browser alive; terminate kills but never deletes the caller's dir).

- [ ] **Step 1: Write the failing tests**

```python
def test_terminate_deletes_owned_temp_profile(tmp_path, clean_registry, monkeypatch):
    proc, manager, argvs = _patch_launch(monkeypatch)
    session = _make_session(tmp_path, profile_dir=None)
    session.open()
    owned = session.profile_dir
    assert owned.exists()

    session.terminate()

    assert proc.terminated
    assert session.process is None
    assert session.profile_dir is None
    assert not owned.exists()


def test_terminate_never_deletes_caller_profile(tmp_path, clean_registry, monkeypatch):
    proc, manager, argvs = _patch_launch(monkeypatch)
    profile = tmp_path / "profile"
    profile.mkdir()
    session = _make_session(tmp_path, profile_dir=profile)
    session.open()

    session.terminate()

    assert profile.exists()
    assert session.profile_dir == profile


def test_disconnect_terminates_owned_session(tmp_path, clean_registry, monkeypatch):
    proc, manager, argvs = _patch_launch(monkeypatch)
    session = _make_session(tmp_path, profile_dir=None)
    session.open()
    owned = session.profile_dir

    session.disconnect()

    assert proc.terminated
    assert not owned.exists()
    assert session.process is None


def test_shared_temp_profile_survives_first_teardown(
    tmp_path, clean_registry, monkeypatch
):
    proc, manager, argvs = _patch_launch(monkeypatch)
    first = _make_session(tmp_path, profile_dir=None)
    first.open()
    second = _make_session(tmp_path, profile_dir=None)
    second.open()
    shared = first.profile_dir

    first.disconnect()

    assert not proc.terminated
    assert shared.exists()

    second.disconnect()

    assert proc.terminated
    assert not shared.exists()
```

- [ ] **Step 2: Run tests to verify they fail**

Run: `python -m pytest tests/test_browser_session.py::test_terminate_deletes_owned_temp_profile -q`
Expected: FAIL — `terminate()` currently never deletes the profile dir and never Nones `profile_dir`.

- [ ] **Step 3: Implement in `bpm_court_autoscan/browser_session.py`**

Add a private helper `_teardown_owned_profile(self)` in the class: if `self.owns_profile and self.profile_dir is not None`, `_terminate_process(self.process)` if the process is not None, pop `_CDP_SESSIONS[str(self.profile_dir)]`, `shutil.rmtree(self.profile_dir, ignore_errors=True)`, then None out `self.process`, `self.port`, and `self.profile_dir`, and `shutdown_client()`. `disconnect()` calls `_teardown_owned_profile()` when `self.owns_profile`, else today's detach-only behavior. `terminate()` calls `_teardown_owned_profile()` when `self.owns_profile`, else today's kill-but-keep-dir behavior. Import `shutil` at module top. Update the module docstring line "Disconnecting never kills the user's window." to describe owned fresh-profile sessions being terminated and cleaned up, and the class docstring accordingly ("terminate()" is only for aborting a failed launch" → owned sessions clean up on disconnect too).

- [ ] **Step 4: Run tests to verify they pass**

Run: `python -m pytest tests/test_browser_session.py -q`
Expected: PASS (new tests pass).

- [ ] **Step 5: Commit**

```bash
git add bpm_court_autoscan/browser_session.py tests/test_browser_session.py
git commit -m "feat: owned fresh-profile teardown terminates browser and deletes temp dir"
```

---

### Task 3: Remove persisted-port cross-run re-attach

**Files:**
- Modify: `bpm_court_autoscan/browser_session.py` (`_launch_and_attach`, `_terminate_process` finally block, `terminate` leftovers, remove `read_persisted_cdp_port`/`write_persisted_cdp_port`/`clear_persisted_cdp_port`/`_CDP_PORT_FILE`)
- Test: `tests/test_browser_session.py`

**Interfaces:**
- Consumes: `owns_profile` (Task 1), registry from Task 1.
- Produces: `_launch_and_attach` has two paths only — in-run registry re-attach (works for both owned and caller profiles), then a fresh launch. No `cdp_port.txt` anywhere. `_terminate_process` finally block no longer references persisted ports. Module no longer defines `read_persisted_cdp_port`, `write_persisted_cdp_port`, `clear_persisted_cdp_port`, `_CDP_PORT_FILE`.

- [ ] **Step 1: Remove/replace the obsolete tests**

In `tests/test_browser_session.py`, delete: `test_persisted_port_reattach_after_registry_loss`, `test_stale_persisted_port_launches_fresh`, `test_garbage_persisted_port_launches_fresh`, `test_reattach_failure_clears_persisted_port`, `test_fresh_session_after_terminate_launches_new_browser` (its concern — no re-attach to a dead port — is covered by the Task 1 registry tests plus `test_connect_failure_terminates_and_cleans_up`), `test_terminate_removes_persisted_cdp_port`, and `test_persisted_port_read_skips_dead_endpoint` / `test_persisted_port_read_accepts_alive_endpoint` / `test_persisted_port_missing_file`.

Keep: `test_clean_launch_args_only`, `test_launch_args_never_contain_automation_flags`, `test_no_custom_user_agent_passed`, `test_registry_reattach_within_run`, `test_disconnect_leaves_browser_process_running` (caller-profile semantics), `test_terminate_kills_browser_and_clears_state` (drop its `cdp_port.txt` assertion if present), `test_connect_failure_terminates_and_cleans_up` (drop its `cdp_port.txt` assertion), `test_missing_browser_raises_with_guidance`, `test_no_context_raises`, `test_log_browser_info_format` (Task 5 updates the mode string), `test_missing_browser_raises_no_fallback`, `test_repeated_open_reuses_connection`.

- [ ] **Step 2: Run to verify the suite reflects the removals**

Run: `python -m pytest tests/test_browser_session.py -q`
Expected: PASS with the reduced set (Task 1/2 tests still green).

- [ ] **Step 3: Implement in `bpm_court_autoscan/browser_session.py`**

Delete the three persisted-port helper functions, `_CDP_PORT_FILE`, the persisted-port re-attach branch in `_launch_and_attach`, the persisted-port clearing in the connect-failure path, the persisted-port lines in `terminate()`, and the registry/persisted-port references in `_terminate_process`'s finally block (keep the registry pop-by-process-identity, which is in-run cleanup). `resolve_browser_executable`, `free_tcp_port`, `wait_for_cdp_endpoint`, `cdp_endpoint_alive` stay — `cdp_endpoint_alive` is still used by the registry liveness check and `ny_ad2`'s cdp_url path.

- [ ] **Step 4: Run tests to verify they pass**

Run: `python -m pytest tests/test_browser_session.py -q`
Expected: PASS, no references to `persisted` remain in the module.

- [ ] **Step 5: Commit**

```bash
git add bpm_court_autoscan/browser_session.py tests/test_browser_session.py
git commit -m "refactor: remove cross-run CDP port persistence; in-run registry only"
```

---

### Task 4: Adapter drops `profile_dir`; docstrings and close paths

**Files:**
- Modify: `bpm_court_autoscan/ny_ad2.py` (`open()` launch branch lines ~215-222, `terminate_browser()` ~251, `close()` ~263, their docstrings)
- Modify: `config/ny_ad2.yaml:25` (`browser.channel` value)
- Modify: `bpm_court_autoscan/gui/worker.py:349` (docstring wording only)
- Test: `tests/test_ny_ad2_adapter.py`

**Interfaces:**
- Consumes: `CDPBrowserSession` with `profile_dir=None` default (Task 1), owned teardown (Task 2).
- Produces: `ny_ad2.open()` launch branch constructs `CDPBrowserSession(channel=..., executable_path=..., on_log=...)` with no `profile_dir` kwarg. `config/ny_ad2.yaml` `browser.channel` is `chrome`, so NY_AD2 launches installed Google Chrome; `ny_ad2.py:160` `self._effective_channel = "msedge"` default becomes `"chrome"`. `cdp_url` branch unchanged. Docstrings describe fresh temp profile + teardown-on-close.

- [ ] **Step 1: Replace the profile-based adapter tests**

In `tests/test_ny_ad2_adapter.py`, replace `test_open_launches_persistent_real_edge_context` (~line 1235) with a fresh-profile equivalent and drop/replace the other four cross-run/profile tests:

```python
def test_open_launches_fresh_temp_profile_chrome(tmp_path, monkeypatch, test_config):
    argvs = _patch_cdp_launch(monkeypatch, port=59201)
    adapter = NYAD2Adapter(test_config, on_log=None)
    context = adapter.open()

    assert context is not None
    assert argvs[0].endswith(("chrome.exe", "chrome"))
    assert "--remote-debugging-port=59201" in argvs
    assert argvs[2].startswith("--user-data-dir=")
    assert "browser_profile" not in argvs[2]
    assert sorted(argvs[3:]) == ["--no-default-browser-check", "--no-first-run"]
```

Replacements (same harness, same assertions as the originals except as noted):
- `test_open_reuses_profile_directory_between_opens` → `test_open_reuses_browser_within_run`: two `open()` calls after `close()` within one adapter/run share one launch (`len(argvs) == 1`) — the registry path; drop the `browser_profile` dir assertion.
- `test_open_reconnects_to_running_edge_after_close` → delete (it asserted the caller-profile re-attach; in-run sharing is covered by the replacement above).
- `test_open_reattaches_to_browser_from_previous_app_run` → delete (cross-run re-attach removed by design).
- `test_open_launches_fresh_when_persisted_port_is_stale` → delete (no persisted port exists).
- `test_log_reports_browser_without_engine_suffix` (~line 2172): change `"Mode: persistent profile"` to `"Mode: fresh temporary profile"` and drop the `Profile:` assertion if it referenced the log-dir profile.

Also update other msedge-specific adapter tests to be config-driven rather than hard-coded to `msedge.exe` (the harness `_patch_cdp_launch` monkeypatches the executable; assertions should follow whatever `test_config`'s `config/ny_ad2.yaml` `browser.channel` resolves to — after the config change below, that is chrome.exe). Check `test_log_reports_browser_without_engine_suffix` and any test asserting `effective_channel`/log text against `"msedge"` and update accordingly.

- [ ] **Step 2: Switch the config channel**

In `config/ny_ad2.yaml` line 25, change `channel: msedge` to `channel: chrome` under `browser:`. This makes NY_AD2 launch installed Google Chrome; `resolve_browser_executable("chrome")` finds `chrome.exe` with no fallback.

- [ ] **Step 3: Run to verify failures**

Run: `python -m pytest tests/test_ny_ad2_adapter.py::test_open_launches_fresh_temp_profile_chrome -q`
Expected: FAIL — `open()` still passes `profile_dir=log_dir / "browser_profile"`.

- [ ] **Step 4: Implement in `bpm_court_autoscan/ny_ad2.py`**

In `open()`'s launch branch, remove `profile_dir=resolve_log_dir(self.config) / "browser_profile"` from the `CDPBrowserSession(...)` construction. Change line 160 `self._effective_channel = "msedge"` default to `"chrome"`. Update `open()` docstring: no permanent profile; each run uses a fresh isolated temporary browser profile (Google Chrome per config) that is deleted on close/terminate. Update `terminate_browser()` docstring (terminates the launched browser and deletes the temporary profile; drop "persisted CDP port" wording). Update `close()` docstring: in CDP mode with a fresh-profile session, disconnect terminates the browser and removes the temp profile. In `bpm_court_autoscan/gui/worker.py:349`, replace "warm, persistent browser_profile context so no second cold browser or duplicate Edge process is ever launched" with wording about the fresh temp-profile browser being reused within the run.

- [ ] **Step 5: Run tests to verify they pass**

Run: `python -m pytest tests/test_ny_ad2_adapter.py -q`
Expected: PASS.

- [ ] **Step 6: Commit**

```bash
git add bpm_court_autoscan/ny_ad2.py bpm_court_autoscan/gui/worker.py config/ny_ad2.yaml tests/test_ny_ad2_adapter.py
git commit -m "feat: adapter launches fresh temp Chrome profile; NY_AD2 channel=chrome"
```

---

### Task 5: CLAUDE.md standard line + full verification

**Files:**
- Modify: `CLAUDE.md` (Browser Automation Standard paragraph)
- Test: full suite

**Interfaces:**
- Consumes: Tasks 1-4.
- Produces: documentation consistent with new behavior; green suite.

- [ ] **Step 1: Update CLAUDE.md**

In the Browser Automation Standard section, replace the sentence "`disconnect()` detaches Playwright but never kills the user's open browser — `terminate()` is only for aborting a failed launch." with: "Each court can launch its own browser channel (`chrome` or `msedge`) per its config — NY_AD2 uses `chrome`. When a court launches without an explicit `profile_dir`, the session owns a fresh temporary user-data-dir that is deleted on teardown; with an explicit `profile_dir`, `disconnect()` still detaches Playwright without killing the user's open browser."

- [ ] **Step 2: Syntax check**

Run: `python -m compileall -q bpm_court_autoscan`
Expected: no output (success).

- [ ] **Step 3: Full test suite**

Run: `python -m pytest -q`
Expected: all tests pass (Task C baseline was 260; expect a different count after test removals/replacements).

- [ ] **Step 4: Commit**

```bash
git add CLAUDE.md
git commit -m "docs: CLAUDE.md browser standard reflects owned fresh-profile sessions"
```

---

### Task 6: Workflow guide sync (Auto-Sync Maintenance Rule)

**Files:**
- Modify: `bpm_court_autoscan/gui/ny_workflow_guide.py` (~lines 149-158, Step 3 paragraph)
- Test: full suite (guide tests, if any, must still pass)

**Interfaces:**
- Consumes: none.
- Produces: guide text matching implemented behavior, in the same change set.

- [ ] **Step 1: Rewrite the Step 3 browser paragraph**

Replace: "AutoScan runs a real Microsoft Edge window through Playwright, the app's only browser automation engine, with a permanent browser profile stored under the logs folder (browser_profile). The profile keeps hCaptcha clearance cookies between runs, and the browser window stays open after a scan finishes or stops so the session is not discarded — this does not guarantee that NYSCEF will accept verification." with: "AutoScan runs a real Google Chrome window through Playwright, the app's only browser automation engine, with a fresh, isolated temporary browser profile created for each app run — no personal accounts, extensions, or cookies from your normal browser carry over. The browser window is closed and its temporary profile deleted when the scan finishes or stops, or when the app closes. This does not guarantee that NYSCEF will accept verification."

- [ ] **Step 2: Run guide-related tests and full suite**

Run: `python -m pytest -q`
Expected: all pass.

- [ ] **Step 3: Commit**

```bash
git add bpm_court_autoscan/gui/ny_workflow_guide.py
git commit -m "docs: workflow guide reflects fresh temporary browser profile per run"
```

---

### Task 7: PROJECT_STATUS.md entry

**Files:**
- Modify: `docs/PROJECT_STATUS.md` (newest entry)

**Interfaces:**
- Consumes: Tasks 1-6 results (actual test counts).
- Produces: handoff record per AGENTS.md.

- [ ] **Step 1: Append the Task D entry**

Record: fresh temp browser profile per run + owned teardown, NY_AD2 config channel switched from `msedge` to `chrome` (msedge stays supported per-court), persisted-port re-attach removal, docstring/guide/CLAUDE.md sync, actual test count from Task 5 Step 3, and that live-site behavior is not yet verified (recon only). Keep the entry style consistent with the existing log.

- [ ] **Step 2: Commit**

```bash
git add docs/PROJECT_STATUS.md
git commit -m "docs: record fresh browser profile work in PROJECT_STATUS.md"
```
