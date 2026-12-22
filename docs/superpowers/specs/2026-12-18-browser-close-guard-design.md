# Short Design: Browser-Close Guard Tied to Connect Button State

Date: 2026-12-18
Status: Approved

## Intent and why

The Connect button has three visual states — `Connect`, `Connecting...`
(spinner), `Connected` — but today the browser-close handling ignores that
state entirely. `ConnectBrowserWorker` polls `page.is_closed()` and emits
`browser_closed` unconditionally, and `_on_connect_browser_closed` resets all
button flags and calls `collect_tab.clear_connection()` no matter when the
close happens. Result: a user who closes the browser window after a successful
connect wipes the fetched month table and resets the button — data loss the
spec forbids.

## Goals

1. Close during "Connecting..." → immediately stop/fail the attempt:
   no retry, no browser reopen, distinct message
   `Failed to connect: browser was closed while connecting.`, button resets
   to `Connect`, existing cached month data on disk untouched.
2. Close after "Connected" → ignored completely: button stays `Connected`,
   in-table months and on-disk state files stay, no error or popup.

## Non-goals / anti-goals

- No GUI layout or theme changes.
- No change to the explicit user-disconnect path
  (`_disconnect_court_browser`, i.e. clicking the `Connected` button).
- No retry/reconnect logic anywhere in the close path.
- No disk-state deletion in any close path.

## Constraints

- GUI never calls Playwright directly; all browser work stays in
  `gui/worker.py` QThread workers.
- Pure modules stay pure (no Playwright/PySide6 imports in `state.py`,
  `store.py`, etc.).
- On-disk month cache = per-month state files in `paths["state_dir"]`
  (written via `store.py`/`state.py`); close handling never touches them.
- Tests after every change: `python -m pytest -q`;
  syntax check `python -m compileall -q bpm_court_autoscan`.
- Uncommitted working-tree changes by the user are preserved; targeted
  `git add` only.

## Approaches considered

1. **State check in the GUI only** (main_window guards the handler on
   `_connected`): smallest diff, but the worker still spins in its poll loop
   and emits `browser_closed`/`failed` noise after connect, and a close during
   connecting still surfaces as a generic `TargetClosedError: ...` failure
   rather than the spec's message.
2. **State check in the worker only** (worker suppresses signals after
   months load): fixes the noise, but main_window's
   `_on_connect_worker_finished` still wipes the UI when the thread ends
   post-connected, and the GUI's authoritative `_connected` flag is bypassed.
3. **Both (chosen)**: the worker knows the connect-phase boundary
   (months loaded) and maps connect-phase closes to the distinct failure while
   suppressing post-connect close signals; main_window guards its handlers on
   the authoritative `_connected` flag so worker-finished after Connected
   leaves the UI intact. Each layer covers the other's gap.

## The design

### worker.py — `ConnectBrowserWorker`

- New internal flag `self._connected = False`.
- In `run()`: after `months_loaded.emit(months)` succeeds, set
  `self._connected = True`.
- Close detection during the connect phase (browser closed while
  `open()`/`fetch_available_months()`/retrieval is in flight): abort
  immediately and emit `failed` with
  `Failed to connect: browser was closed while connecting.` — no retry, no
  reopen, no further work.
- After `_connected` is set, the poll loop no longer emits `browser_closed`
  on a close; it just exits cleanly (finally still closes the adapter).
- `browser_closed` emission is therefore only reachable pre-connect.

### main_window.py

- `_on_connect_browser_closed`: if `self._connected`, return immediately
  (keep button `Connected`, table untouched, no log line, no popup).
  Otherwise keep current reset behavior.
- `_on_connect_worker_finished`: if `self._connected`, do not call
  `collect_tab.clear_connection()` and do not reset to "Disconnected." — the
  connect state survives the worker thread ending. Clear the worker reference
  as today.

### collect.py / ny_ad2.py

- No behavioral change required; the connect-phase close surfaces through the
  existing adapter calls raising / `page.is_closed()` checks that the worker
  already exercises. If implementation shows an adapter-level close exception
  needs explicit mapping (e.g. `TargetClosedError`), map it in the worker, not
  the adapter — `ny_ad2.py` stays engine-agnostic.

### collect_tab.py

- No change expected: `clear_connection()` is simply not called in the
  post-Connected path. If tests show a gap, adjust only there.

## Tests (TDD)

In `tests/test_gui_connect.py` (worker level, existing `_FakeAdapter`/
`_FakePage`/DirectConnection pattern):

1. Browser closed during connecting → `failures` contains
   `Failed to connect: browser was closed while connecting.`, no retry (no
   second `open()`), adapter closed once, no `browser_closed` emission
   mapping needed, months state untouched.
2. Browser closed after months loaded → no `browser_closed` event, no
   failure, worker exits, adapter closed.

Main-window level (pattern from `tests/test_gui_smoke.py` /
`test_gui_responsive.py`):

3. With `_connected` true, calling `_on_connect_browser_closed()` and
   `_on_connect_worker_finished()` leaves `_connected` true, button text
   `Connected`, and hit-table rows intact.

Then full suite + compileall.
