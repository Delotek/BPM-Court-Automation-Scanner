"""Unit test for hit table row ordering - strict PDF list order preservation.

Covers every pipeline layer that touches docket order:
extract (motion_list.extract_case_entries) -> state merge (state.py) ->
JSON persistence (save_month_state / load_month_state) -> GUI rows
(collect_tab._refresh_hit_table). Nothing anywhere may sort dockets by
"Case #" (or at all); rows must follow exact top-to-bottom PDF order.
"""
from __future__ import annotations

import re
from pathlib import Path

import pytest
from PySide6.QtCore import Qt
from PySide6.QtWidgets import QApplication, QTableWidgetItem

from bpm_court_autoscan.motion_list import extract_case_entries
from bpm_court_autoscan.state import (
    load_month_state,
    merge_document,
    merge_scan_result,
    new_month_state,
    save_month_state,
)


def _make_numeric_item(value: int) -> QTableWidgetItem:
    """Helper to create a _NumericItem-like item for testing."""
    from bpm_court_autoscan.gui.collect_tab import _NumericItem
    item = _NumericItem(value)
    item.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
    return item


def _get_or_create_window(tmp_path: Path):
    """Helper to get or create a test window."""
    app = QApplication.instance()
    if app is None:
        app = QApplication([])
    from bpm_court_autoscan.gui.main_window import MainWindow
    window = MainWindow(settings_path=tmp_path / "settings.json")
    return window, app


def test_hit_table_rows_strict_pdf_list_order(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """Verify that hit table rows appear in strict PDF list order (1, 2, 3...).

    - Row 0 must be # = 1 (first case from PDF list)
    - Row 1 must be # = 2, Row 2 must be # = 3, strictly in PDF list order
    - Updating a row's Brief PDFs or Done state must NOT reorder the table
    - Rows must append at bottom in PDF list order, never prepend at index 0
    """
    window, app = _get_or_create_window(tmp_path)

    try:
        collect = window.collect_tab

        # Set up state with 3 dockets in PDF list order: docket "1", "2", "3"
        # Docket "1" has 2 PDFs, docket "2" has 0 PDFs, docket "3" has 1 PDF
        collect._state = {
            "documents": {},
            "results": {
                "docket-1": {
                    "status": "HIT",
                    "brief_count": 2,
                    "titles": ["Brief A", "Brief B"],
                    "source_date": "2024-01-15",
                    "source_doc": "2024-01-15_MOTION_LIST.pdf",
                },
                "docket-2": {
                    "status": "HIT",
                    "brief_count": 0,
                    "titles": [],
                    "source_date": "2024-01-15",
                    "source_doc": "2024-01-15_MOTION_LIST.pdf",
                },
                "docket-3": {
                    "status": "HIT",
                    "brief_count": 1,
                    "titles": ["Brief C"],
                    "source_date": "2024-01-15",
                    "source_doc": "2024-01-15_MOTION_LIST.pdf",
                },
            },
            "done": {},
        }

        # Manually trigger the refresh
        collect._refresh_hit_table()
        app.processEvents()

        # Expect 3 rows in strict PDF list order
        assert collect.hit_table.rowCount() == 3, f"Expected 3 rows, got {collect.hit_table.rowCount()}"

        # Row 0: First case from PDF list - docket-1, # = 1
        item0_num = collect.hit_table.item(0, 1)
        assert item0_num is not None, "Row 0 numeric item should exist"
        assert item0_num.text() == "1", f"Row 0 should have # = 1, got '{item0_num.text()}'"

        item0_docket = collect.hit_table.item(0, 4)
        assert item0_docket is not None, "Row 0 docket item should exist"
        assert item0_docket.text() == "docket-1", f"Row 0 should have docket-1, got '{item0_docket.text()}'"

        # Row 1: Second case from PDF list - docket-2, # = 2
        item1_num = collect.hit_table.item(1, 1)
        assert item1_num is not None, "Row 1 numeric item should exist"
        assert item1_num.text() == "2", f"Row 1 should have # = 2, got '{item1_num.text()}'"

        item1_docket = collect.hit_table.item(1, 4)
        assert item1_docket is not None, "Row 1 docket item should exist"
        assert item1_docket.text() == "docket-2", f"Row 1 should have docket-2, got '{item1_docket.text()}'"

        # Row 2: Third case from PDF list - docket-3, # = 3
        item2_num = collect.hit_table.item(2, 1)
        assert item2_num is not None, "Row 2 numeric item should exist"
        assert item2_num.text() == "3", f"Row 2 should have # = 3, got '{item2_num.text()}'"

        item2_docket = collect.hit_table.item(2, 4)
        assert item2_docket is not None, "Row 2 docket item should exist"
        assert item2_docket.text() == "docket-3", f"Row 2 should have docket-3, got '{item2_docket.text()}'"

        # Verify Brief PDFs counts are correct per row
        item0_briefs = collect.hit_table.item(0, 5)
        assert item0_briefs is not None, "Row 0 brief PDFs item should exist"
        assert item0_briefs.text() == "2", f"Row 0 should have 2 brief PDFs, got '{item0_briefs.text()}'"

        item1_briefs = collect.hit_table.item(1, 5)
        assert item1_briefs is not None, "Row 1 brief PDFs item should exist"
        assert item1_briefs.text() == "0", f"Row 1 should have 0 brief PDFs, got '{item1_briefs.text()}'"

        item2_briefs = collect.hit_table.item(2, 5)
        assert item2_briefs is not None, "Row 2 brief PDFs item should exist"
        assert item2_briefs.text() == "1", f"Row 2 should have 1 brief PDF, got '{item2_briefs.text()}'"

        # --- Test that updating a row's Done state does NOT reorder the table ---
        # Mark docket-2 as done
        collect._state["done"]["docket-2"] = True
        collect._refresh_hit_table()
        app.processEvents()

        # Table must still have 3 rows in the SAME order
        assert collect.hit_table.rowCount() == 3, "Table should still have 3 rows after update"

        # Row order must be preserved: 1, 2, 3 (not re-sorted)
        item0_num_after = collect.hit_table.item(0, 1)
        assert item0_num_after is not None
        assert item0_num_after.text() == "1", "Row 0 should still be # = 1 after update"

        item1_num_after = collect.hit_table.item(1, 1)
        assert item1_num_after is not None
        assert item1_num_after.text() == "2", "Row 1 should still be # = 2 after update (sorting disabled during update)"

        item2_num_after = collect.hit_table.item(2, 1)
        assert item2_num_after is not None
        assert item2_num_after.text() == "3", "Row 2 should still be # = 3 after update (sorting disabled during update)"

        # Verify docket text still matches
        assert collect.hit_table.item(0, 4).text() == "docket-1"
        assert collect.hit_table.item(1, 4).text() == "docket-2"
        assert collect.hit_table.item(2, 4).text() == "docket-3"

        # Verify brief PDFs counts still correct after update
        assert collect.hit_table.item(0, 5).text() == "2"
        assert collect.hit_table.item(1, 5).text() == "0"  # Still 0 even though done=True
        assert collect.hit_table.item(2, 5).text() == "1"

        print("TEST 1 PASSED: Basic row ordering preserved strictly in PDF list order")

    finally:
        window.close()
        app.processEvents()


def test_hit_table_multiple_listings_sequential_scan(tmp_path: Path) -> None:
    """Verify that multiple sequential scans append in PDF list order, never interleave.

    Simulates:
    1. First scan of Listing 1 (docket-1, docket-2, docket-3) - results added
    2. Second scan of Listing 2 (docket-4, docket-5) - results should APPEND at bottom
    3. Table rows should be: 1=docket-1, 2=docket-2, 3=docket-3, 4=docket-4, 5=docket-5
    """
    window, app = _get_or_create_window(tmp_path)

    try:
        collect = window.collect_tab

        # --- Simulate first listing scan (3 dockets) ---
        collect._state = {
            "documents": {},
            "results": {
                "docket-1": {
                    "status": "HIT",
                    "brief_count": 2,
                    "titles": ["Brief A", "Brief B"],
                    "source_date": "2024-01-15",
                    "source_doc": "2024-01-15_MOTION_LIST.pdf",
                },
                "docket-2": {
                    "status": "HIT",
                    "brief_count": 1,
                    "titles": ["Brief C"],
                    "source_date": "2024-01-15",
                    "source_doc": "2024-01-15_MOTION_LIST.pdf",
                },
                "docket-3": {
                    "status": "HIT",
                    "brief_count": 1,
                    "titles": ["Brief D"],
                    "source_date": "2024-01-15",
                    "source_doc": "2024-01-15_MOTION_LIST.pdf",
                },
            },
            "done": {},
        }

        collect._refresh_hit_table()
        app.processEvents()

        assert collect.hit_table.rowCount() == 3
        assert collect.hit_table.item(0, 4).text() == "docket-1"
        assert collect.hit_table.item(1, 4).text() == "docket-2"
        assert collect.hit_table.item(2, 4).text() == "docket-3"

        # --- Simulate second listing scan (2 more dockets) ---
        # These should APPEND at the bottom, maintaining their PDF list order
        # NOTE: We simulate this by updating state directly (as if a new scan completed)
        collect._state["results"]["docket-4"] = {
            "status": "HIT",
            "brief_count": 3,
            "titles": ["Brief E", "Brief F", "Brief G"],
            "source_date": "2024-01-22",
            "source_doc": "2024-01-22_MOTION_LIST.pdf",
        }
        collect._state["results"]["docket-5"] = {
            "status": "NO_BRIEF",
            "brief_count": 0,
            "titles": [],
            "source_date": "2024-01-22",
            "source_doc": "2024-01-22_MOTION_LIST.pdf",
        }

        collect._refresh_hit_table()
        app.processEvents()

        # Should now have 5 rows, with Listing 1's cases first, then Listing 2's cases
        assert collect.hit_table.rowCount() == 5, f"Expected 5 rows after second scan, got {collect.hit_table.rowCount()}"

        # Listing 1 cases (positions 1-3)
        assert collect.hit_table.item(0, 4).text() == "docket-1", "Row 0 should be docket-1"
        assert collect.hit_table.item(1, 4).text() == "docket-2", "Row 1 should be docket-2"
        assert collect.hit_table.item(2, 4).text() == "docket-3", "Row 2 should be docket-3"

        # Listing 2 cases (positions 4-5)
        assert collect.hit_table.item(3, 4).text() == "docket-4", "Row 3 should be docket-4"
        assert collect.hit_table.item(4, 4).text() == "docket-5", "Row 4 should be docket-5"

        # Row numbers should be sequential 1-5
        assert collect.hit_table.item(0, 1).text() == "1"
        assert collect.hit_table.item(1, 1).text() == "2"
        assert collect.hit_table.item(2, 1).text() == "3"
        assert collect.hit_table.item(3, 1).text() == "4"
        assert collect.hit_table.item(4, 1).text() == "5"

        print("TEST 2 PASSED: Multiple listings append in order without interleaving")

    finally:
        window.close()
        app.processEvents()


def test_hit_table_sorting_disabled_during_update(tmp_path: Path) -> None:
    """Verify that updating row data (Done, Brief PDFs) doesn't trigger re-sorting.

    Even if sorting is enabled on the table, row updates should not cause rows to jump.
    """
    window, app = _get_or_create_window(tmp_path)

    try:
        collect = window.collect_tab

        collect._state = {
            "documents": {},
            "results": {
                "docket-1": {
                    "status": "HIT",
                    "brief_count": 1,
                    "titles": ["Brief A"],
                    "source_date": "2024-01-15",
                    "source_doc": "2024-01-15_MOTION_LIST.pdf",
                },
                "docket-2": {
                    "status": "HIT",
                    "brief_count": 2,
                    "titles": ["Brief B", "Brief C"],
                    "source_date": "2024-01-15",
                    "source_doc": "2024-01-15_MOTION_LIST.pdf",
                },
                "docket-3": {
                    "status": "HIT",
                    "brief_count": 0,
                    "titles": [],
                    "source_date": "2024-01-15",
                    "source_doc": "2024-01-15_MOTION_LIST.pdf",
                },
            },
            "done": {},
        }

        collect._refresh_hit_table()
        app.processEvents()

        # Initial order should be by PDF list order (insertion order)
        assert collect.hit_table.item(0, 4).text() == "docket-1"
        assert collect.hit_table.item(1, 4).text() == "docket-2"
        assert collect.hit_table.item(2, 4).text() == "docket-3"

        # Enable sorting on the table (as per current implementation)
        collect.hit_table.setSortingEnabled(True)

        # Now update docket-1 to have MORE PDFs than docket-2 (simulate download)
        collect._state["results"]["docket-1"]["brief_count"] = 5
        collect._state["done"]["docket-1"] = True

        collect._refresh_hit_table()
        app.processEvents()

        # CRITICAL: Row order must NOT change despite brief_count change
        # The row numbers (column 1) should still be 1, 2, 3 in original order
        assert collect.hit_table.item(0, 4).text() == "docket-1", "Row 0 should still be docket-1 after update"
        assert collect.hit_table.item(1, 4).text() == "docket-2", "Row 1 should still be docket-2 after update"
        assert collect.hit_table.item(2, 4).text() == "docket-3", "Row 2 should still be docket-3 after update"

        assert collect.hit_table.item(0, 1).text() == "1"
        assert collect.hit_table.item(1, 1).text() == "2"
        assert collect.hit_table.item(2, 1).text() == "3"

        # Verify brief counts updated correctly
        assert collect.hit_table.item(0, 5).text() == "5"  # Updated
        assert collect.hit_table.item(1, 5).text() == "2"
        assert collect.hit_table.item(2, 5).text() == "0"

        # Verify done state updated
        done_item_0 = collect.hit_table.item(0, 2)
        assert done_item_0 is not None
        assert done_item_0.text() == "✓"

        print("TEST 3 PASSED: Sorting disabled during updates preserves row order")

    finally:
        window.close()
        app.processEvents()


# --- Full-pipeline order tests (extract -> merge -> save JSON -> reload -> GUI) ---

# Realistic listing-PDF row text (same shape as ground-truth
# 12-04-2026_MOTION_LIST.pdf rows: "<Title> <docket>[ +N] [OPN] <doc>.pdf").
# Docket years are deliberately mixed and NOT in sorted order.
_LISTING_1_TEXT = (
    "Supreme Court, Appellate Division, Second Department. December 11, 2026.\n"
    "256 Pacific Development LLC v Territo 2026-00721 +1 M318363.pdf\n"
    "U.S. Bank Trust National Association v Khan 2025-01776 OPN D82168.pdf\n"
    "Barnes v City of New York 2023-09789 M318404.pdf\n"
    "63-37 MET Ave. Corp. v Jadwig 2024-03112 M318399.pdf\n"
    "Mtr of Applications to Withdraw Appeals 2026-09999 M318500.pdf\n"
)

_LISTING_2_TEXT = (
    "Supreme Court, Appellate Division, Second Department. December 16, 2026.\n"
    "Robinson Avenue Holding v Quiroga 2022-04550 M318721.pdf\n"
    "Estate of Zeppelin v Harbor View 2026-00042 +2 M318744.pdf\n"
    "Mtr of Scheduling Orders 2024-07777 OPN D82230.pdf\n"
)

# Expected docket order = exact top-to-bottom PDF order, per listing.
_LISTING_1_DOCKETS = [
    "2026-00721",
    "2025-01776",
    "2023-09789",
    "2024-03112",
    "2026-09999",
]
_LISTING_2_DOCKETS = [
    "2022-04550",
    "2026-00042",
    "2024-07777",
]


def _build_state_from_pdf_order(month_key: str) -> dict:
    """Build month state in pipeline order, exactly as collect.scan_month() does:
    extract entries per listing PDF in text order, merge documents and scan
    results with dict insertion order (no sorting anywhere)."""
    state = new_month_state(month_key)
    for filename, text, date_iso in (
        ("12-11-2026_MOTION_LIST.pdf", _LISTING_1_TEXT, "2026-12-11"),
        ("12-16-2026_MOTION_LIST.pdf", _LISTING_2_TEXT, "2026-12-16"),
    ):
        entries: list = extract_case_entries(text)
        dockets = [entry.docket for entry in entries]
        assert dockets, f"extraction returned no dockets for {filename}"
        merge_document(
            state,
            {
                "kind": "MOTION_LIST",
                "date": date_iso,
                "date_iso": date_iso,
                "filename": filename,
                "url": f"https://example.test/{filename}",
                "status": "scanned",
                "dockets": list(dockets),
            },
        )
        # Persist the per-document PDF order explicitly, like collect.scan_month().
        state["documents"][filename]["dockets"] = list(dockets)
        for docket in dockets:
            # Cross-document dedupe keeps first-seen position (seen-set order),
            # matching collect.scan_month()'s work_items loop.
            if docket in state["results"]:
                continue
            merge_scan_result(
                state,
                docket,
                {
                    "status": "HIT",
                    "titles": [f"Brief for {docket}"],
                    "caption": f"Case {docket}",
                    "brief_count": 1,
                    "source_doc": filename,
                    "source_date": date_iso,
                },
            )
    return state


def test_full_pipeline_mixed_year_pdf_order_end_to_end(tmp_path: Path) -> None:
    """Docket Order Invariant across the whole pipeline, with mixed years.

    Listing 1 (2026-12-11) has dockets 2026-/2025-/2023-/2024-/2026- in that
    (non-sorted) PDF order; Listing 2 (2026-12-16) appends 2022-/2026-/2024-.
    After extract -> merge -> save_month_state -> load_month_state ->
    _refresh_hit_table(), table rows must equal the exact PDF order with
    sequential 1-based # values — never sorted by Case #.
    """
    month_key = "2026-12"
    state = _build_state_from_pdf_order(month_key)

    # Extraction layer: per-document dockets in exact PDF order.
    assert state["documents"]["12-11-2026_MOTION_LIST.pdf"]["dockets"] == _LISTING_1_DOCKETS
    assert state["documents"]["12-16-2026_MOTION_LIST.pdf"]["dockets"] == _LISTING_2_DOCKETS

    # Results layer: insertion order = Listing 1 first, then Listing 2.
    expected_order = _LISTING_1_DOCKETS + _LISTING_2_DOCKETS
    assert list(state["results"].keys()) == expected_order

    # Persistence layer: save -> reload keeps the same order.
    save_month_state(tmp_path, month_key, state)
    reloaded, notice = load_month_state(tmp_path, month_key)
    assert notice is None
    assert list(reloaded["results"].keys()) == expected_order
    assert reloaded["documents"]["12-11-2026_MOTION_LIST.pdf"]["dockets"] == _LISTING_1_DOCKETS
    assert reloaded["documents"]["12-16-2026_MOTION_LIST.pdf"]["dockets"] == _LISTING_2_DOCKETS

    # GUI layer: rows render in reloaded (PDF) order, # renumbered 1..8.
    window, app = _get_or_create_window(tmp_path)
    try:
        collect = window.collect_tab
        collect._state = reloaded
        collect._refresh_hit_table()
        app.processEvents()

        table = collect.hit_table
        assert table.rowCount() == len(expected_order), (
            f"Expected {len(expected_order)} rows, got {table.rowCount()}"
        )
        for row, docket in enumerate(expected_order):
            num_text = table.item(row, 1).text()
            docket_text = table.item(row, 4).text()
            assert docket_text == docket, (
                f"Row {row + 1}: expected docket {docket} (PDF position "
                f"{expected_order.index(docket) + 1}), got {docket_text}"
            )
            assert num_text == str(row + 1), (
                f"Row {row + 1}: # cell should be sequential, got {num_text!r}"
            )
        print(
            "TEST 4 PASSED: mixed-year pipeline keeps exact PDF order "
            "extract -> save -> reload -> hit table"
        )
    finally:
        window.close()
        app.processEvents()


def test_save_month_state_preserves_results_key_order_in_json_bytes(tmp_path: Path) -> None:
    """save_month_state must serialize results in dict insertion order.

    json.dump defaults to sort_keys=False; the save path passes it explicitly
    so a future refactor can never silently re-key the month-state JSON and
    scramble docket order on disk. The raw file bytes (not just a reloaded
    dict) must list dockets in PDF order.
    """
    month_key = "2026-12"
    state = _build_state_from_pdf_order(month_key)
    save_month_state(tmp_path, month_key, state)

    raw = (tmp_path / f"NY_AD2_{month_key}.json").read_text(encoding="utf-8")
    # Pull the top-level "results" block's keys out of the serialized bytes in
    # document order (top-level blocks appear after "documents").
    results_block = raw.split('"results"', 1)[1]
    keys_in_bytes = re.findall(r'"(\d{4}-\d{4,6})":\s*\{', results_block)
    assert keys_in_bytes == _LISTING_1_DOCKETS + _LISTING_2_DOCKETS, (
        f"JSON bytes must list dockets in PDF order, got {keys_in_bytes}"
    )


def test_save_month_state_passes_sort_keys_false_explicitly(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """save_month_state must pass sort_keys=False to json.dump explicitly.

    Guards the serialization contract against a future refactor or a stdlib
    default change: docket (PDF) order in the month-state JSON must never
    depend on an implicit default. The kwarg is captured at the json.dump
    call site used by save_month_state.
    """
    import bpm_court_autoscan.state as state_module

    month_key = "2026-12"
    state = _build_state_from_pdf_order(month_key)

    captured: dict = {}
    real_dump = state_module.json.dump

    def recording_dump(*args, **kwargs):
        captured.update(kwargs)
        return real_dump(*args, **kwargs)

    monkeypatch.setattr(state_module.json, "dump", recording_dump)

    save_month_state(tmp_path, month_key, state)

    assert captured.get("sort_keys") is False, (
        "save_month_state must pass sort_keys=False explicitly so docket "
        "insertion (PDF) order on disk never depends on json's default"
    )
