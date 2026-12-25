"""§10 Excel duplicate check (Option 3) + §11 excluded-filename convention.

Excel:
- Auto-discover ``*Duplicate Checking*.xlsx`` in the source folder AND its
  parent; openpyxl red-font OR red-fill rows flag duplicates.
- Match against PDF filename (normalized, extension-stripped).
- Matched → EXCLUDE (D10_EXCEL_DUP) with ``dupindupcheckingexcel`` rename
  suffix; row index recorded; workbook NEVER mutated.
- Missing/unparseable workbook → visible status dict, never an exception.

Naming (§11): EXCLUDED rows get ``<stem> <reason-slug>.pdf`` (e.g.
``not a brief``, ``dupindupcheckingexcel``), collision-safe, no content edits.
"""

from __future__ import annotations

from pathlib import Path

from bpm_court_autoscan.include_exclude_process.rules_engine import (
    apply_excel_duplicate_check,
    excel_status,
)
from bpm_court_autoscan.include_exclude_process.rules_engine import (
    excluded_rename_suffix as _excluded_rename_suffix,
)


def _make_workbook(path: Path, rows: list[tuple[str, str]]) -> None:
    """rows: (filename_text, flag) where flag in {'red', 'normal'}."""
    import openpyxl
    from openpyxl.styles import Font, PatternFill

    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "Duplicate Checking"
    ws.append(["Filename", "Notes"])
    red_font = Font(color="FFFF0000")
    red_fill = PatternFill(start_color="FFFF0000", end_color="FFFF0000", fill_type="solid")
    for text, flag in rows:
        ws.append([text, ""])
        if flag == "red":
            cell = ws.cell(row=ws.max_row, column=1)
            cell.font = red_font
            cell.fill = red_fill
    wb.save(path)


def test_excel_red_row_excludes_matching_pdf(tmp_path: Path):
    wb = tmp_path / "BPM - Duplicate Checking.xlsx"
    _make_workbook(wb, [("2024-13468_APPLE_BRIEF.pdf", "red"), ("OTHER.pdf", "normal")])
    rows = [
        {
            "src": str(tmp_path / "2024-13468_APPLE_BRIEF.pdf"),
            "dst": str(tmp_path / "2024-13468_APPLE_BRIEF.pdf"),
            "decision": "INCLUDE",
            "final_name": "2024-13468_APPLE_BRIEF.pdf",
            "docket": "2024-13468",
            "rules": [],
            "sticky_notes": [],
            "page_deletions": [],
            "redactions": [],
            "rename_suffix": None,
        }
    ]
    status = apply_excel_duplicate_check(rows, tmp_path)
    assert rows[0]["decision"] == "EXCLUDE"
    assert "D10_EXCEL_DUP" in rows[0]["rules"]
    assert rows[0]["rename_suffix"] == "dupindupcheckingexcel"
    assert status["matched_rows"] == [2]  # 1-based sheet row incl. header offset
    assert "error" not in status


def test_excel_red_fill_only_also_matches(tmp_path: Path):
    # Font stays default but the fill is red → still flagged.
    import openpyxl
    from openpyxl.styles import PatternFill

    wb_path = tmp_path / "BPM - Duplicate Checking.xlsx"
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.append(["Filename"])
    ws.append(["2024-13468_APPLE_BRIEF.pdf"])
    ws.cell(row=2, column=1).fill = PatternFill(
        start_color="FFC00000", end_color="FFC00000", fill_type="solid"
    )
    wb.save(wb_path)
    rows = [
        {
            "src": str(tmp_path / "2024-13468_APPLE_BRIEF.pdf"),
            "decision": "INCLUDE",
            "final_name": "2024-13468_APPLE_BRIEF.pdf",
            "docket": "2024-13468",
            "rules": [],
            "rename_suffix": None,
        }
    ]
    status = apply_excel_duplicate_check(rows, tmp_path)
    assert rows[0]["decision"] == "EXCLUDE"
    assert "D10_EXCEL_DUP" in rows[0]["rules"]


def test_excel_missing_workbook_degrades_visibly(tmp_path: Path):
    rows = [
        {
            "src": str(tmp_path / "x.pdf"),
            "decision": "INCLUDE",
            "rules": [],
            "rename_suffix": None,
        }
    ]
    status = apply_excel_duplicate_check(rows, tmp_path)
    assert status["found"] is False
    assert status["matched_rows"] == []
    assert "error" not in status  # visible degrade, not a crash
    assert rows[0]["decision"] == "INCLUDE"


def test_excel_unparseable_workbook_reports_error(tmp_path: Path):
    wb = tmp_path / "BPM - Duplicate Checking.xlsx"
    wb.write_bytes(b"this is not an excel file")
    rows = [
        {
            "src": str(tmp_path / "x.pdf"),
            "decision": "INCLUDE",
            "rules": [],
            "rename_suffix": None,
        }
    ]
    status = apply_excel_duplicate_check(rows, tmp_path)
    assert status["found"] is True
    assert "error" in status  # visible parse error, no exception raised
    assert rows[0]["decision"] == "INCLUDE"


def test_excel_discovered_in_parent_directory(tmp_path: Path):
    parent_wb = tmp_path / "BPM Duplicate Checking master.xlsx"
    _make_workbook(parent_wb, [("2024-13468_APPLE_BRIEF.pdf", "red")])
    source_dir = tmp_path / "batch"
    source_dir.mkdir()
    rows = [
        {
            "src": str(source_dir / "2024-13468_APPLE_BRIEF.pdf"),
            "decision": "INCLUDE",
            "final_name": "2024-13468_APPLE_BRIEF.pdf",
            "docket": "2024-13468",
            "rules": [],
            "rename_suffix": None,
        }
    ]
    status = apply_excel_duplicate_check(rows, source_dir)
    assert status["found"] is True
    assert rows[0]["decision"] == "EXCLUDE"
    assert "D10_EXCEL_DUP" in rows[0]["rules"]


def test_excel_status_helper_lists_discovery(tmp_path: Path):
    _make_workbook(tmp_path / "BPM - Duplicate Checking.xlsx", [("A.pdf", "normal")])
    status = excel_status(tmp_path)
    assert status["found"] is True
    assert "Duplicate Checking" in Path(status["workbook"]).name


# ------------------------------ §11 excluded filename convention


def test_excluded_rename_suffix_not_a_brief():
    assert _excluded_rename_suffix("appellant_brief", "not a brief") == "not a brief"


def test_excluded_rename_suffix_dup_in_excel():
    assert _excluded_rename_suffix(
        "brief", "duplicate flagged in BPM - Duplicate Checking Excel"
    ) == "dupindupcheckingexcel"


def test_excluded_rename_suffix_preserves_extension():
    from bpm_court_autoscan.include_exclude_process.rules_engine import (
        apply_excluded_filename,
    )

    name = apply_excluded_filename("2024-13468_BRIEF.pdf", "not a brief")
    assert name == "2024-13468_BRIEF not a brief.pdf"
