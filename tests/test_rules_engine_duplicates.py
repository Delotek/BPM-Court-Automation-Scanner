"""§10 — Duplicates & amended versions (post-audit grouping) tests.

- Amended documents: group by docket; only the latest/amended version stays
  INCLUDE; older superseded versions → EXCLUDE (D10_AMENDED_SUPERSEDED) with
  the Webstar-ticket flag.
- Consolidated cases / multiple docket numbers: dedupe, only one copy kept
  (D10_CONSOLIDATED_DUP).
- Excel + Lexis duplicate passes plug into the same grouping entry point.
"""

from __future__ import annotations

from bpm_court_autoscan.include_exclude_process.rules_engine import (
    apply_duplicate_grouping,
)


def _row(src: str, docket: str | None, *, amended: bool = False, decision: str = "INCLUDE") -> dict:
    return {
        "src": src,
        "dst": src,
        "category": decision,
        "final_name": src,
        "docket": docket,
        "decision": decision,
        "rules": [],
        "sticky_notes": [],
        "page_deletions": [],
        "redactions": [],
        "rename_suffix": None,
        "amended": amended,
    }


def test_amended_supersedes_older_version():
    rows = [
        _row("brief_v1.pdf", "2024-13468", amended=False),
        _row("brief_v2_amended.pdf", "2024-13468", amended=True),
    ]
    apply_duplicate_grouping(rows)
    older = next(r for r in rows if r["src"] == "brief_v1.pdf")
    newer = next(r for r in rows if r["src"] == "brief_v2_amended.pdf")
    assert older["decision"] == "EXCLUDE"
    assert "D10_AMENDED_SUPERSEDED" in older["rules"]
    assert any("Webstar" in note or "Lexis" in note for note in older["sticky_notes"])
    assert newer["decision"] == "INCLUDE"


def test_amended_with_date_prefers_latest():
    rows = [
        _row("brief_march.pdf", "2024-13468"),
        _row("brief_june.pdf", "2024-13468"),
    ]
    rows[0]["date"] = "03/01/2025"
    rows[1]["date"] = "06/01/2025"
    apply_duplicate_grouping(rows)
    older = next(r for r in rows if r["src"] == "brief_march.pdf")
    newer = next(r for r in rows if r["src"] == "brief_june.pdf")
    assert older["decision"] == "EXCLUDE"
    assert "D10_AMENDED_SUPERSEDED" in older["rules"]
    assert newer["decision"] == "INCLUDE"


def test_consolidated_duplicate_only_one_kept():
    rows = [
        _row("brief_copy_a.pdf", "2024-13468"),
        _row("brief_copy_b.pdf", "2024-13468"),
    ]
    apply_duplicate_grouping(rows)
    kept = [r for r in rows if r["decision"] == "INCLUDE"]
    dropped = [r for r in rows if r["decision"] == "EXCLUDE"]
    assert len(kept) == 1
    assert len(dropped) == 1
    assert "D10_CONSOLIDATED_DUP" in dropped[0]["rules"]


def test_different_dockets_not_grouped():
    rows = [
        _row("case_a_brief.pdf", "2024-13468"),
        _row("case_b_brief.pdf", "2025-09789"),
    ]
    apply_duplicate_grouping(rows)
    assert all(r["decision"] == "INCLUDE" for r in rows)


def test_missing_docket_rows_untouched():
    rows = [
        _row("no_docket_a.pdf", None),
        _row("no_docket_b.pdf", None),
    ]
    apply_duplicate_grouping(rows)
    # No docket to group by — grouping must not crash or exclude.
    assert all(r["decision"] == "INCLUDE" for r in rows)


def test_excluded_rows_stay_excluded():
    rows = [
        _row("already_excluded.pdf", "2024-13468", decision="EXCLUDE"),
        _row("keeper.pdf", "2024-13468"),
    ]
    apply_duplicate_grouping(rows)
    # The already-EXCLUDED row must not be resurrected to INCLUDE.
    excluded = next(r for r in rows if r["src"] == "already_excluded.pdf")
    assert excluded["decision"] == "EXCLUDE"
