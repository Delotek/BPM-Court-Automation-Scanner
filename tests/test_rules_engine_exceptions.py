"""§5 — Special jurisdiction & sticky-note exceptions.

All three decisions are INCLUDE and intentionally override §4 EXCLUDE decisions
(missing docket, stamp-only court, etc.). Exact sticky-note strings from the
Job Aid:

- X5_DISTRICT_DISCREPANCY: filename district differs from document text → INCLUDE
  using filename's district; sticky: "District discrepancy: filename district used."
- X5_IN_NO_DOCKET: Indiana Supreme Court, no docket → INCLUDE (override missing
  docket rule); sticky: DOCKET NUMBER: "There is no docket number for this case.
  Please use No_Docket_in_Original."
- X5_SC_STAMP_MISMATCH: South Carolina court-name mismatch with stamp → INCLUDE;
  sticky: COURT NAME: "Follow the stamp."
"""

from __future__ import annotations

from bpm_court_autoscan.include_exclude_process.rules_engine import (
    RuleEngine,
    load_rules,
)


def _engine(ctx: dict) -> dict:
    base = {
        "page1_text": "",
        "filename": "",
        "jurisdiction": None,
        "date": "11/19/2025",
        "docket": "2024-13468",
        "court": "Supreme Court of the State of New York",
        "parties": "Doe v. Roe",
        "title": "APPELLANT'S BRIEF",
        "page_texts": None,
    }
    return RuleEngine(load_rules(), ctx=base | ctx).evaluate()


def test_x5_indiana_no_docket_overrides_f1_exclude():
    # Indiana Supreme Court, missing docket (§4 would EXCLUDE) → §5 INCLUDE +
    # exact sticky note.
    ctx = {
        "page1_text": "Indiana Supreme Court\nAPPELLANT'S BRIEF",
        "jurisdiction": "indiana",
        "date": "11/19/2025",
        "court": "Indiana Supreme Court",
        "parties": "Doe v. Roe",
        "title": "APPELLANT'S BRIEF",
        "docket": None,
    }
    record = _engine(ctx)
    assert "X5_IN_NO_DOCKET" in record["rules"]
    assert record["decision"] == "INCLUDE"
    assert any(
        "There is no docket number for this case. Please use No_Docket_in_Original."
        in note
        for note in record["sticky_notes"]
    )


def test_x5_sc_stamp_mismatch_overrides_f1_exclude():
    ctx = {
        "page1_text": "Supreme Court of South Carolina\nAPPELLANT'S BRIEF",
        "jurisdiction": "south carolina",
        "date": "11/19/2025",
        "court": None,  # court only on stamp → §4 F1_STAMP_ONLY_COURT would EXCLUDE
        "parties": "Doe v. Roe",
        "title": "APPELLANT'S BRIEF",
        "docket": "2024-00123",
        "page1_text_blocks": [
            {"rect": [30, 30, 500, 50], "text": "Supreme Court of South Carolina"},
        ],
    }
    record = _engine(ctx)
    assert "X5_SC_STAMP_MISMATCH" in record["rules"]
    assert record["decision"] == "INCLUDE"
    assert any('COURT NAME: "Follow the stamp."' in note for note in record["sticky_notes"])


def test_x5_district_discrepancy_uses_filename_district():
    ctx = {
        "page1_text": "Supreme Court of Ohio, First District\nAPPELLANT'S BRIEF",
        "jurisdiction": "ohio",
        "date": "11/19/2025",
        "court": "Supreme Court of Ohio",
        "parties": "Doe v. Roe",
        "title": "APPELLANT'S BRIEF",
        "docket": "2024-00123",
        "filename": "2024-00123_SECOND_DISTRICT_APPELLANT_BRIEF.pdf",
    }
    record = _engine(ctx)
    assert "X5_DISTRICT_DISCREPANCY" in record["rules"]
    assert record["decision"] == "INCLUDE"
    assert any(
        "District discrepancy: filename district used." in note
        for note in record["sticky_notes"]
    )


def test_x5_district_match_no_sticky():
    # Filename district matches document text → no discrepancy note.
    ctx = {
        "page1_text": "Supreme Court of Ohio, First District\nAPPELLANT'S BRIEF",
        "jurisdiction": "ohio",
        "date": "11/19/2025",
        "court": "Supreme Court of Ohio, First District",
        "parties": "Doe v. Roe",
        "title": "APPELLANT'S BRIEF",
        "docket": "2024-00123",
        "filename": "2024-00123_FIRST_DISTRICT_APPELLANT_BRIEF.pdf",
    }
    record = _engine(ctx)
    assert "X5_DISTRICT_DISCREPANCY" not in record["rules"]
    assert record["decision"] == "INCLUDE"
