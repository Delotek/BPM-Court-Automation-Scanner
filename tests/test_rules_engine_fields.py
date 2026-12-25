"""§4 — Five required pieces of court information.

Body vs stamp classification:
- Docket Number, Court Name, Party Names, Document Title MUST appear inside
  document CONTENT (NOT stamp-only) → otherwise EXCLUDE (F1_STAMP_ONLY_*).
- Document Date / Filed Date REQUIRED but EXEMPT from content-only rule — may
  fall back stamp → filename → court website metadata (F1_MISSING_DATE → REVIEW
  only when truly unverifiable; F1_UNVERIFIABLE_ME → EXCLUDE for Maine-like
  jurisdictions with no website).

Detectors live in rules_engine.py Task 3. pymupdf block positions classify
body (rect not within 60pt page-margin band) vs stamp (inside margin band).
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


def test_f1_docket_in_body_not_stamp():
    # Docket found in body text → no stamp-only rule.
    text = (
        "Supreme Court of the State of New York\n"
        "Docket No. 2024-13468\n"
        "APPELLANT'S BRIEF\n"
    )
    record = _engine(
        {
            "page1_text": text,
            "jurisdiction": "ny",
            "docket": "2024-13468",
        }
    )
    assert "F1_STAMP_ONLY_DOCKET" not in record["rules"]


def test_f1_docket_stamp_only_exclude():
    # Docket only on the stamp (margin band) → EXCLUDE via F1_STAMP_ONLY_DOCKET.
    text = (
        "Supreme Court of the State of New York\n"
        "APPELLANT'S BRIEF\n"
    )
    record = _engine(
        {
            "page1_text": text,
            "jurisdiction": "ny",
            "docket": None,
            "page1_text_blocks": [
                # A margin-band block carrying only the docket.
                {
                    "rect": [30, 30, 100, 50],
                    "text": "Docket No. 2024-13468",
                },
            ],
        }
    )
    assert "F1_STAMP_ONLY_DOCKET" in record["rules"]
    assert record["decision"] == "EXCLUDE"


def test_f1_court_stamp_only_exclude():
    record = _engine(
        {
            "page1_text": "APPELLANT'S BRIEF\n",
            "jurisdiction": "ny",
            "court": None,
            "page1_text_blocks": [
                {"rect": [30, 30, 400, 50], "text": "Supreme Court of New York"},
            ],
        }
    )
    assert "F1_STAMP_ONLY_COURT" in record["rules"]
    assert record["decision"] == "EXCLUDE"


def test_f1_parties_stamp_only_exclude():
    record = _engine(
        {
            "page1_text": "APPELLANT'S BRIEF\n",
            "jurisdiction": "ny",
            "parties": None,
            "page1_text_blocks": [
                {"rect": [30, 30, 400, 50], "text": "John Doe v. Acme Corp."},
            ],
        }
    )
    assert "F1_STAMP_ONLY_PARTIES" in record["rules"]
    assert record["decision"] == "EXCLUDE"


def test_f1_title_stamp_only_exclude():
    record = _engine(
        {
            "page1_text": "APPELLANT'S BRIEF\n",
            "jurisdiction": "ny",
            "title": None,
            "page1_text_blocks": [
                {"rect": [30, 30, 400, 50], "text": "APPELLANT'S BRIEF"},
            ],
        }
    )
    assert "F1_STAMP_ONLY_TITLE" in record["rules"]
    assert record["decision"] == "EXCLUDE"


def test_f1_date_exempt_from_content_only():
    # Date may come from filename / stamp / metadata — not body-only.
    text = "Supreme Court of New York\nAPPELLANT'S BRIEF\n"
    record = _engine(
        {
            "page1_text": text,
            "jurisdiction": "ny",
            "date": "11/19/2025",
            "docket": "2024-13468",
            "court": "Supreme Court of New York",
            "parties": "John Doe v. Acme Corp.",
            "title": "APPELLANT'S BRIEF",
        }
    )
    assert "F1_MISSING_DATE" not in record["rules"]
    assert "F1_UNVERIFIABLE_ME" not in record["rules"]
    assert record["decision"] == "INCLUDE"


def test_f1_missing_date_review():
    record = _engine(
        {
            "page1_text": "Supreme Court of New York\nAPPELLANT'S BRIEF\n",
            "jurisdiction": "ny",
            "date": None,
            "docket": "2024-13468",
            "court": "Supreme Court of New York",
            "parties": "John Doe v. Acme Corp.",
            "title": "APPELLANT'S BRIEF",
        }
    )
    assert "F1_MISSING_DATE" in record["rules"]
    assert record["decision"] == "REVIEW"


def test_f1_unverifiable_maine_exclude():
    record = _engine(
        {
            "page1_text": "Supreme Court of Maine\nAPPELLANT'S BRIEF\n",
            "jurisdiction": "maine",
            "date": None,
            "docket": None,
            "court": None,
            "parties": None,
            "title": None,
        }
    )
    assert "F1_UNVERIFIABLE_ME" in record["rules"]
    assert record["decision"] == "EXCLUDE"


def test_f1_block_rect_body_not_margin():
    # A block far from page edges counts as body content, not stamp.
    blocks = [
        {"rect": [200, 300, 500, 400], "text": "Docket No. 2024-13468"},
    ]
    record = _engine(
        {
            "page1_text": "APPELLANT'S BRIEF\n",
            "jurisdiction": "ny",
            "docket": None,
            "page1_text_blocks": blocks,
        }
    )
    assert "F1_STAMP_ONLY_DOCKET" not in record["rules"]


def test_f1_multiple_stamp_only_fields_single_exclude():
    record = _engine(
        {
            "page1_text": "APPELLANT'S BRIEF\n",
            "jurisdiction": "ny",
            "docket": None,
            "court": None,
            "page1_text_blocks": [
                {"rect": [30, 30, 400, 50], "text": "Docket No. 2024-13468"},
                {"rect": [30, 60, 400, 80], "text": "Supreme Court of New York"},
            ],
        }
    )
    assert "F1_STAMP_ONLY_DOCKET" in record["rules"]
    assert "F1_STAMP_ONLY_COURT" in record["rules"]
    assert record["decision"] == "EXCLUDE"
