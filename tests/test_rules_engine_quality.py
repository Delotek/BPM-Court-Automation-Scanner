"""§6 first-page appendix + §7 completeness/substantiveness/quality tests.

§6 — "Contents of Appendix" on page 1 → EXCLUDE (A6_APPENDIX_FIRST_PAGE).
§7 — TOC/page-number gaps (Q7_TOC_PAGE_GAP), non-substantive body
(Q7_NON_SUBSTANTIVE), joinder briefs (Q7_JOINDER), STRICKEN (Q7_STRICKEN),
SEALED (Q7_SEALED) → EXCLUDE; illegible/image-only/handwriting (Q7_ILLEGIBLE)
→ REVIEW. Roman-numeral front matter must NOT trip the gap detector.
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
    }
    return RuleEngine(load_rules(), ctx=base | ctx).evaluate()


_GOOD_BRIEF = (
    "Supreme Court of the State of New York\n"
    "APPELLANT'S BRIEF\n\n"
    "PRELIMINARY STATEMENT\n"
    "Plaintiff argues the trial court erred in granting summary judgment.\n"
    "See Smith v. Jones, 12 N.Y.3d 100 (2009).\n\n"
    "STATEMENT OF THE CASE\n"
    "The facts are as follows. Defendant moved to dismiss.\n\n"
    "ARGUMENT\n"
    "POINT ONE: The court abused its discretion.\n\n"
    "CONCLUSION\n"
    "For the foregoing reasons, this Court should reverse.\n"
)


def test_a6_contents_of_appendix_first_page_exclude():
    ctx = {
        "page1_text": "TABLE OF CONTENTS\nContents of Appendix\nAPPELLANT'S BRIEF",
    }
    record = _engine(ctx)
    assert "A6_APPENDIX_FIRST_PAGE" in record["rules"]
    assert record["decision"] == "EXCLUDE"


def test_a6_appendix_contents_on_later_page_ok():
    ctx = {
        "page1_text": _GOOD_BRIEF,
        "page_texts": ["...", "Contents of Appendix"],  # page 2, not page 1
    }
    record = _engine(ctx)
    assert "A6_APPENDIX_FIRST_PAGE" not in record["rules"]


def test_q7_stricken_exclude():
    ctx = {
        "page1_text": "APPELLANT'S BRIEF\nSTRICKEN FROM THE RECORD",
    }
    record = _engine(ctx)
    assert "Q7_STRICKEN" in record["rules"]
    assert record["decision"] == "EXCLUDE"


def test_q7_sealed_exclude():
    ctx = {
        "page1_text": "APPELLANT'S BRIEF\nSEALED BY ORDER OF THE COURT",
    }
    record = _engine(ctx)
    assert "Q7_SEALED" in record["rules"]
    assert record["decision"] == "EXCLUDE"


def test_q7_illegible_review():
    # Very low text (scanned/image-only) → REVIEW for human sign-off.
    ctx = {
        "page1_text": "BRIEF",  # 5 chars: under any substantive threshold
        "page_texts": ["BRIEF", ""],
    }
    record = _engine(ctx)
    assert "Q7_ILLEGIBLE" in record["rules"]
    assert record["decision"] == "REVIEW"


def test_q7_sequential_pages_not_flagged():
    ctx = {
        "page1_text": _GOOD_BRIEF,
        "page_footer_numbers": [1, 2, 3, 4, 5],
    }
    record = _engine(ctx)
    assert "Q7_TOC_PAGE_GAP" not in record["rules"]


def test_q7_missing_page_number_gap_flagged():
    ctx = {
        "page1_text": _GOOD_BRIEF,
        "page_footer_numbers": [1, 2, 4, 5],  # gap: page 3 missing
    }
    record = _engine(ctx)
    assert "Q7_TOC_PAGE_GAP" in record["rules"]
    assert record["decision"] == "EXCLUDE"


def test_q7_roman_numeral_front_matter_not_gap():
    # Front matter (i, ii, iii) followed by arabic numbering is legal.
    ctx = {
        "page1_text": _GOOD_BRIEF,
        "page_footer_numbers": ["i", "ii", "iii", 1, 2, 3],
    }
    record = _engine(ctx)
    assert "Q7_TOC_PAGE_GAP" not in record["rules"]


def test_q7_non_substantive_exclude():
    # Enough text to be legible, but no arguments / citations / conclusion —
    # e.g. a transmittal letter or cover sheet, not a real brief.
    cover = (
        "APPELLANT'S BRIEF\n"
        "Docket No. 2024-13468\n"
        "Supreme Court of the State of New York\n"
        "Please find enclosed the appellant's brief for filing with the court. "
        "Thank you for your attention to this matter. Please call with any "
        "questions regarding this submission or the enclosed materials.\n"
    )
    ctx = {
        "page1_text": cover,
        "page_texts": [cover],
    }
    record = _engine(ctx)
    assert "Q7_NON_SUBSTANTIVE" in record["rules"]
    assert record["decision"] == "EXCLUDE"


def test_q7_joinder_brief_exclude():
    ctx = {
        "page1_text": _GOOD_BRIEF + "\nJOINDER IN MOTION OF CO-APPELLANT",
        "page_texts": [_GOOD_BRIEF + "\nJOINDER IN MOTION OF CO-APPELLANT"],
    }
    record = _engine(ctx)
    assert "Q7_JOINDER" in record["rules"]
    assert record["decision"] == "EXCLUDE"
