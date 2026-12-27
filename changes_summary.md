# Double-Routing Bug Fix Summary

**File modified**: `bpm_court_autoscan/include_exclude_process/lexis_dup_check.py`

## Problem

The `run_lexis_dup_stage()` function had a permanent double-routing bug: when a PDF was classified as `DUP_LA` inside the ranked-rows loop, `_route_lexis_outcome()` would immediately route the PDF to `EXCLUDED/` with a `-DupLA-` filename. However, the **post-loop code** at the end of the function would then route the **same** PDF again, causing a second file move/copy operation. This resulted in the PDF being written to `EXCLUDED/` first, then subsequently to `NEEDS REVIEW/` (or vice versa depending on iteration order), producing the dual log lines:

```
MATCH -> EXCLUDED/KYCOA_2024-CA-0143_AmicusBrief-DupLA-2025 KY APP. CT. BRIEFS LEXIS 91.pdf
MATCH -> NEEDS REVIEW/KYCOA_2024-CA-0143_AmicusBrief - No openable result rows.pdf
```

## Root Cause

In `run_lexis_dup_stage()`, the `DUP_LA` early-exit path (line ~1535-1553) called `_route_lexis_outcome()` which writes the PDF to the destination folder and marks `routed_rec["routed"] = True`. But the function then continued to the post-loop section (line ~1661-1712) which re-routed the same audit record based on its `lexis_outcome` field, producing a second file operation.

## Fix (2 changes)

1. **Inside the ranked-rows DUP_LA early-exit** (after line 1548): Set `audit["_lexis_routed"] = True` before calling `_route_lexis_outcome()` to mark that this audit has already been routed.

2. **In the post-loop routing section** (after line 1662): Added a guard `if audit.get("_lexis_routed"):` that pops the flag and `continue`s to skip the post-loop routing, preventing the duplicate file operation.

## Verification

- Module compiles and imports successfully
- No test files created or modified
- No real batch PDFs touched
- Only `lexis_dup_check.py` was modified (all other pre-existing modifications remain untouched)

## What Was NOT Changed

- No test files, mocks, or pytest runs
- No real source PDFs modified
- `check_duplicate()` function was not touched (different code path, no double-route bug)
- Other pre-existing file modifications (gui/, pdf_audit.py, pipeline.py, etc.) remain untouched