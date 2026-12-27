# Double-Routing + Stray Log Fix Summary

**File modified**: `bpm_court_autoscan/include_exclude_process/lexis_dup_check.py`

## Problem (two issues)

1. **Stray `Result -> NEEDS_REVIEW` log line**: After a `DUP_LA` PDF was routed inside the ranked-rows loop, the post-loop code would execute and log `[LEXIS i/N] Result -> NEEDS_REVIEW`, which was misleading since the record was already classified as `DUP_LA`.

2. **Clicking remaining rows after DUP_LA match**: After finding a `DUP_LA` match at row `sr3`, the loop would continue clicking `sr4`, `sr5`, etc., wasting ~30s and potentially emitting timeout logs like `Locator.click: Timeout 30000ms exceeded`.

## Fix (3 changes, all in `run_lexis_dup_stage()`)

### Change 1 — Remove the `Result -> DUP_LA` log from the early-exit path
- Removed `log(f"[LEXIS {i+1}/{total}] Result -> DUP_LA", "SUCCESS")` from lines 1539 area
- The `DUP_LA` verdict info is still appended to `outcomes`; only the redundant log line was removed

### Change 2 — Break out of the row loop immediately after DUP_LA
- Changed `continue` to `break` after the `DUP_LA` early-exit (was `continue` at old line 1554)
- This prevents clicking remaining rows (`sr4`, `sr5`, etc.) after a `DUP_LA` match at `sr3`
- No more 30s timeout logs for remaining rows

### Change 3 — Guard the post-loop `Result ->` log and routing
- Added `if audit.get("_lexis_routed"):` guard **above** the `log(f"[LEXIS {i+1}/{total}] Result -> {outcome_key}", "SUCCESS")` line
- When the flag is set (DUP_LA was already routed inside the loop), the guard pops the flag, sleeps briefly if needed, and `continue`s to skip the post-loop Result log and routing entirely
- This ensures the stray `Result -> NEEDS_REVIEW` log line never appears for already-routed `DUP_LA` records

## Verification

- Module compiles: `python -m compileall -q` passes
- Module imports: `from bpm_court_autoscan.include_exclude_process.lexis_dup_check import ...` succeeds
- Only `lexis_dup_check.py` was modified (214 insertions, 17 deletions per `git diff --stat`)
- No test files created, no pytest run, no real batch PDFs touched
- All pre-existing file modifications remain untouched