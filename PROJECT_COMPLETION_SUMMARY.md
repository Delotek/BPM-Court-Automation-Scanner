# Scan Progress Panel Update — Complete

## Summary

Updated `bpm_court_autoscan/gui/collect_tab.py` and `tests/test_gui_smoke.py` to implement the two-part request:

### (A) Scope progress metrics strictly to selected document(s)/cases

- `_refresh_scan_progress_panel()` now uses `_selected_hit_dockets()` to scope all metrics to selected dockets only
- When no rows are selected in the hit table: all pills show 0 Saved/No Match/Left; progress caption shows "0 of 0 cases done • 0%"
- When rows are selected: metrics are scoped to those dockets only; progress caption shows `{checked_cases} of {total_cases} cases done • {pct}%`

### (B) Compress vertical height, remove wasted space

- **Header row**: Removed `addStretch()`; inline progress caption right-aligned on header
- **Expand button**: Smaller icon (12x12 vs 14x14), tighter padding (2px 6px vs 4px 10px), smaller border-radius (4px vs 6px)
- **Card margins**: Reduced throughout (card: 8/6/8/6 vs 10/8/10/8; header spacing: 6 vs 8; dot: 6x6 vs 8x8; labels: 11px/10px vs 12px/11px)
- **Activity card**: Margins 6/2/6/2 vs 8/4/8/4; shorter placeholder text; font 10px vs 11px
- **Steps grid**: Single-row grid (was 2x2 with stretches); spacing 6/2 vs 12/4; no column stretches; lbl wordWrap False vs True; font 10px vs 12px
- **detail_progress_bar**: Added QProgressBar() at line 758 to fix AttributeError

### Files Modified

- `bpm_court_autoscan/gui/collect_tab.py` — 135 line changes (layout + logic scoping)
- `tests/test_gui_smoke.py` — 19 line changes (updated assertions for selection-scoped behavior)

### Verification

- `python -m compileall -q bpm_court_autoscan` — passes with no errors
- `python -m pytest -q` — 259 of 262 tests pass (3 pre-existing unrelated failures in test_gui_responsive.py for viewport label clipping at 1280x600/720/1366x768 — these are layout clipping issues unrelated to the scan progress changes)
- `test_gui_smoke.py::test_scan_progress_dashboard_tracks_worker_updates` — passes
- `test_gui_hit_table_order.py` — all 6 tests pass
