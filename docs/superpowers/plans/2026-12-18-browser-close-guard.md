# Browser-Close Guard Tied to Connect Button State — Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** A browser close during `"Connecting..."` fails the connection immediately (no retry, no reopen, disk cache untouched, button resets to `Connect`); a browser close after `"Connected"` is ignored completely (button stays `Connected`, table and disk data untouched, no error).

**Architecture:** Two layers that cover each other's gaps (Approach 3 from the spec). In `ConnectBrowserWorker`, a `_connected` flag flips after `months_loaded` is emitted: connect-phase closes emit `failed("Failed to connect: browser was closed while connecting.")` and abort; post-connect closes emit nothing. In `MainWindow`, `_on_connect_browser_closed` and `_on_connect_worker_finished` early-return / skip their clear-and-reset paths while `self._connected` is true. The explicit user-disconnect path (`_disconnect_court_browser`) is untouched.

**Tech Stack:** Python 3, PySide6 (QThread workers + Qt signals), pytest (offscreen Qt where needed).

**Spec:** `docs/superpowers/specs/2026-12-18-browser-close-guard-design.md` (Status: Approved)

## Global Constraints

- Exact failure message, verbatim: `Failed to connect: browser was closed while connecting.`
- No retry and no browser reopen anywhere in the close path.
- No close path (worker or GUI) deletes or clears on-disk month state (`paths["state_dir"]` files via `store.py`/`state.py`); `clear_connection()` clears in-memory UI only and stays that way.
- No GUI layout, theme, or widget changes; no changes to `collect_tab.py`, `collect.py`, or `ny_ad2.py`.
- Explicit user disconnect (`_disconnect_court_browser`) keeps current behavior.
- No change to `bpm_court_autoscan/gui/ny_workflow_guide.py` (connection lifecycle, not scraping steps).
- Preserve all uncommitted user working-tree changes: targeted `git add <file>` only, never `git add -A`.
- Tests after every change: `.venv/Scripts/python.exe -m pytest -q` and `.venv/Scripts/python.exe -m compileall -q bpm_court_autoscan`. Never claim live-site behavior tested.
- Commit messages end with: `Co-Authored-By: Claude Opus 4.5 <noreply@anthropic.com>`

## Review Focus

- **Months fetch throws a close-shaped error** (adapter raises on a dead browser instead of returning months): the outer `except` must detect the close shape by exception type name and emit `failed(BROWSER_CLOSED_MESSAGE)` while `_connected` is still False — no retry, no reopen. Pinned by Task 1 test (b). Existing `test_connect_worker_closes_browser_after_failed_navigation` covers the non-close error, which keeps the generic `f"{type(exc).__name__}: {exc}"` message.
- **Close lands between `fetch_available_months()` returning and `months_loaded.emit` completing** (flag not yet set): close is treated as connect-phase → failure message. Pinned by Task 1 test 1 ordering (close set before the flag flips is indistinguishable from during-connect; the flag flips only after the emit returns).
- **GUI receives a stale `browser_closed`/`finished` after the user already disconnected** (worker signal in flight when `_connected` was reset): `_on_connect_browser_closed` must guard on the authoritative `self._connected` flag only, not on `_connecting`. Pinned by Task 2 test (post-connect close leaves state intact).
- **`_on_connect_worker_finished` fires for a normal post-connect worker exit** (thread ends while still connected — e.g. after suppressed close, the poll loop breaks and `finally` runs): must skip the `clear_connection()` + "Disconnected." reset when `_connected`. Pinned by Task 2 test.
- **Stop-requested close** (`stop_event` set by user disconnect while page also closes): no `failed` emission and no `browser_closed` emission — the existing disconnect path owns the UI transition. Pinned by Task 1 test 1's stop_event guard (emit only when `not self.stop_event.is_set()`), exercised by the untouched existing disconnect test.

---

### Task 1: Worker-level guard in `ConnectBrowserWorker`

**Files:**
- Modify: `bpm_court_autoscan/gui/worker.py` (`ConnectBrowserWorker.__init__` and `run`)
- Test: `tests/test_gui_connect.py`

**Interfaces:**
- Consumes: existing `ConnectBrowserWorker` signals `log_message(str)`, `months_loaded(object)`, `failed(str)`, `browser_closed()`; existing `_FakeAdapter`/`_FakePage` test doubles in `tests/test_gui_connect.py`.
- Produces: new module-level constant `BROWSER_CLOSED_MESSAGE = "Failed to connect: browser was closed while connecting."` in `bpm_court_autoscan/gui/worker.py` (Task 2's GUI tests may import it); new private attribute `ConnectBrowserWorker._connected: bool` (set `True` after `months_loaded.emit(months)` returns; no public API change).

- [ ] **Step 1: Update the conflicting existing test, then write the new failing tests**

In `tests/test_gui_connect.py`:

(a) Update `test_connect_worker_stops_when_user_closes_browser`: the design changes post-connect behavior — after months are loaded, a page close must emit **nothing**. Rename to `test_connect_worker_ignores_close_after_connected`; set `adapter.page.closed = True` after the months-loaded event; join the thread (it exits via the poll loop's `break`); assert `closed_flag` (a `browser_closed` event) is NOT set, `failures == []`, `adapter.closed is True`.

(b) New test `test_connect_worker_fails_when_browser_closed_during_connect`: do NOT wait for months-loaded — monkeypatch `fetch_available_months` on the fetched adapter instance (from `_FakeAdapter.instances[-1]`) with a function that first sets `page.closed = True`, then raises a locally-defined `class TargetClosedError(Exception)` (close-shaped, reproducing Playwright's error on a dead browser mid-fetch); join the thread; assert `failures == [worker_module.BROWSER_CLOSED_MESSAGE]`, `browser_closed` event NOT set, `adapter.closed is True`, and the fake adapter was constructed exactly once (`len(_FakeAdapter.instances) == 1` — no retry/reopen). Define the exception class at module level in the test file (nested classes cannot be pickled by pytest's assertion rewriting, and the raised type must be named `TargetClosedError` for the close-shape check).

Use the existing pattern in this file: `worker_module.NYAD2Adapter` monkeypatched to `_FakeAdapter`, `threading.Thread(target=worker.run)`, Qt signals connected with `Qt.ConnectionType.DirectConnection` writing into `threading.Event` / list captures.

- [ ] **Step 2: Run tests to verify they fail**

Run: `.venv/Scripts/python.exe -m pytest tests/test_gui_connect.py -q`
Expected: FAIL — the new connect-phase test gets `failures == []` (no distinct message exists) and/or an import error on `BROWSER_CLOSED_MESSAGE`; the renamed post-connect test fails because `browser_closed` still fires.

- [ ] **Step 3: Implement the worker guard in `bpm_court_autoscan/gui/worker.py`**

The poll loop only starts after `months_loaded.emit(months)`, so a close during
`open()`/`fetch_available_months()` surfaces as an exception from an adapter call,
not as a poll-loop hit. Detection therefore lives in three places:

Module-level (new, alongside `BROWSER_CLOSED_MESSAGE = "Failed to connect: browser was closed while connecting."`):

```python
_CLOSE_SHAPED_ERROR_NAMES = {"TargetClosedError"}

def _is_close_shaped(exc: Exception) -> bool:
    return type(exc).__name__ in _CLOSE_SHAPED_ERROR_NAMES
```

(String match on the type name — `worker.py` must not import Playwright.)

In `ConnectBrowserWorker.__init__`: `self._connected = False`. In `run()`: as its
first statement set `self._connected = False` (local to the run), and immediately
after `self.months_loaded.emit(months)` succeeds set `self._connected = True`.

- Inner retrieval `except Exception` (around `collect.retrieve_all_months_documents`): if `self._connected` is False, `not self.stop_event.is_set()`, and `_is_close_shaped(exc)` → `self.failed.emit(BROWSER_CLOSED_MESSAGE)` instead of the generic message; otherwise keep the existing behavior (including the existing log).
- Outer `except Exception` (around `open()`/`_require_page()`/`fetch_available_months()`/the poll loop): same substitution — close-shaped with the flag down and no stop request → `self.failed.emit(BROWSER_CLOSED_MESSAGE)`; a non-close-shaped error keeps `f"{type(exc).__name__}: {exc}"`. No retry, no reopen — the single `finally: adapter.close()` handles cleanup.
- In the poll loop, when `page.is_closed()`: if `self._connected` is True → `break` silently (no emission of any kind). If `self._connected` is False → `self.browser_closed.emit()` and `break` (reachable only if the page closed without raising, e.g. between fetch return and emit — kept for safety). The unconditional `self.browser_closed.emit()` is gone; the signal itself stays declared, and `MonthBrowserWorker` is untouched.

Both emission paths remain inside the existing single `try/except Exception/finally:
adapter.close()`; do not add a second `adapter.close()` call.

- [ ] **Step 4: Run tests to verify they pass**

Run: `.venv/Scripts/python.exe -m pytest tests/test_gui_connect.py -q`
Expected: PASS (all tests in the file, including the two untouched existing ones).

- [ ] **Step 5: Commit**

```bash
git add bpm_court_autoscan/gui/worker.py tests/test_gui_connect.py
git commit -m "worker: tie browser-close handling to connect phase

Co-Authored-By: Claude Opus 4.5 <noreply@anthropic.com>"
```

---

### Task 2: GUI-level guards in `MainWindow`

**Files:**
- Modify: `bpm_court_autoscan/gui/main_window.py:804-823` (`_on_connect_browser_closed`, `_on_connect_worker_finished`)
- Test: `tests/test_gui_connect.py`

**Interfaces:**
- Consumes: `BROWSER_CLOSED_MESSAGE` from Task 1 (`bpm_court_autoscan.gui.worker`); existing `MainWindow` flags `_connecting`, `_connected`, `_connect_failed`; existing handlers `_on_connect_browser_closed`, `_on_connect_worker_finished`; Qt test pattern from `tests/test_gui_responsive.py` (offscreen `QT_QPA_PLATFORM`, `_get_or_create_app`, instantiate `MainWindow`).
- Produces: no API change — behavior-only guards.

- [ ] **Step 1: Write the failing test**

New test `test_main_window_post_connect_close_keeps_connected` in `tests/test_gui_connect.py` (file gains the offscreen-Qt imports/pattern from `tests/test_gui_responsive.py`):

1. `MainWindow` instance (offscreen; `qtbot`-free — use direct calls, matching the repo's existing GUI tests).
2. Simulate a completed connection: set `window._connected = True`, `window._connecting = False`, `window._connect_failed = False`, and stub `window.collect_tab.clear_connection` with a flag-setting sentinel (closure counter) so the test asserts it is/was not called.
3. Call `window._on_connect_browser_closed()` directly.
4. Call `window._on_connect_worker_finished()` directly (with `window._connect_worker = None`, exercising the early return).
5. Assert: `window._connected is True`; `clear_connection` sentinel count is `0`; no log line containing "closed" was appended (stub `window.collect_tab.append_log` similarly) and no "Disconnected." status was set (stub `window.set_status`).

Add a second test `test_main_window_close_during_connect_resets_button`: set `window._connecting = True`, `_connected = False`; call `window._on_connect_browser_closed()`; assert `_connected is False`, `_connect_failed is False`, sentinel `clear_connection` WAS called, and a log line with `worker_module.BROWSER_CLOSED_MESSAGE`-bearing text ("Court browser closed.") was appended — i.e., the pre-connect close path still resets the button to `Connect`.

- [ ] **Step 2: Run tests to verify they fail**

Run: `.venv/Scripts/python.exe -m pytest tests/test_gui_connect.py -q`
Expected: FAIL — `test_main_window_post_connect_close_keeps_connected` fails because `_on_connect_browser_closed` resets `_connected` to False and calls `clear_connection`.

- [ ] **Step 3: Implement the guards in `bpm_court_autoscan/gui/main_window.py`**

`_on_connect_browser_closed`: first line `if self._connected: return` (keep everything else unchanged — the pre-connect path below the guard still resets flags, calls `clear_connection()`, logs "Court browser closed.", sets buttons and status).

`_on_connect_worker_finished`: in the `if self._connected:` block, delete the flag resets, `clear_connection()` call, and `set_status("Disconnected.")` — the block becomes a no-op pass-through that just clears `self._connect_worker` (already done above it) and calls `_set_connect_buttons()`; keep the worker-reference clearing and early return unchanged. If the block is then empty, remove the block (leaving the method to only clear the worker ref and refresh buttons).

- [ ] **Step 4: Run tests to verify they pass**

Run: `.venv/Scripts/python.exe -m pytest tests/test_gui_connect.py -q`
Expected: PASS (whole file).

- [ ] **Step 5: Commit**

```bash
git add bpm_court_autoscan/gui/main_window.py tests/test_gui_connect.py
git commit -m "gui: ignore post-connect browser close in connect handlers

Co-Authored-By: Claude Opus 4.5 <noreply@anthropic.com>"
```

---

### Task 3: Full verification

**Files:**
- None (verification only).

- [ ] **Step 1: Full suite**

Run: `.venv/Scripts/python.exe -m pytest -q`
Expected: PASS, 0 failures (200+ pre-existing tests plus the new/updated ones from Tasks 1–2).

- [ ] **Step 2: Syntax check**

Run: `.venv/Scripts/python.exe -m compileall -q bpm_court_autoscan`
Expected: no output, exit 0.

- [ ] **Step 3: Report**

Report pytest and compileall results verbatim. State explicitly that live-site behavior is not verified (recon only). Do not commit anything in this task.
