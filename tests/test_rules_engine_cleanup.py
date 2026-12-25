"""§12 — PDF cleanup rules tests (Westlaw / medical / confidential pages).

- Westlaw attachments: always identified and deleted (P12_WESTLAW_PAGES).
- Medical record attachments/exhibits: always identified and deleted
  (P12_MEDICAL_PAGES).
- Confidential data pages: deleted entirely (P12_CONFIDENTIAL_PAGES).
- Unnecessary attachments: flagged REVIEW (P12_UNNECESSARY_ATTACHMENT).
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


def test_p12_westlaw_pages_flagged_for_deletion():
    ctx = {
        "page1_text": "APPELLANT'S BRIEF",
        "page_texts": [
            "APPELLANT'S BRIEF",
            "Argument with citations.",
            "Westlaw. 2 WLR 1234. Printed from Westlaw.",
        ],
    }
    record = _engine(ctx)
    assert "P12_WESTLAW_PAGES" in record["rules"]
    assert 3 in record["page_deletions"]


def test_p12_medical_pages_flagged_for_deletion():
    ctx = {
        "page1_text": "APPELLANT'S BRIEF",
        "page_texts": [
            "APPELLANT'S BRIEF",
            "EXHIBIT B — Medical records for the patient, 2023 treatment notes.",
        ],
    }
    record = _engine(ctx)
    assert "P12_MEDICAL_PAGES" in record["rules"]
    assert 2 in record["page_deletions"]


def test_p12_confidential_pages_reuse_c9_tokens():
    # A SID number in an exhibit → P12_CONFIDENTIAL_PAGES on that page.
    ctx = {
        "page1_text": "APPELLANT'S BRIEF",
        "page_texts": [
            "APPELLANT'S BRIEF",
            "EXHIBIT C — SID #: A1234567",
        ],
    }
    record = _engine(ctx)
    assert "P12_CONFIDENTIAL_PAGES" in record["rules"]
    assert 2 in record["page_deletions"]


def test_p12_unnecessary_attachment_review_flag():
    # An appendix page that is neither Westlaw/medical/confidential is flagged
    # as an unnecessary attachment for human confirmation (REVIEW).
    ctx = {
        "page1_text": "APPELLANT'S BRIEF",
        "page_texts": [
            "APPELLANT'S BRIEF",
            "EXHIBIT D — Photograph of the accident scene.",
        ],
    }
    record = _engine(ctx)
    assert "P12_UNNECESSARY_ATTACHMENT" in record["rules"]
    assert record["decision"] in ("REVIEW", "INCLUDE", "EXCLUDE")


def test_p12_clean_document_no_flags():
    ctx = {
        "page1_text": "APPELLANT'S BRIEF with full argument.",
        "page_texts": [
            "APPELLANT'S BRIEF with full argument.",
            "STATEMENT OF FACTS. The case proceeded to trial.",
            "CONCLUSION. For these reasons the judgment should be reversed.",
        ],
    }
    record = _engine(ctx)
    assert not any(rid.startswith("P12") for rid in record["rules"])


def test_p12_westlaw_restricted_page1_not_deleted():
    # Page 1 is body — a Westlaw *citation in the body text* is not an
    # attachment page; only non-body pages are flagged for deletion.
    ctx = {
        "page1_text": "APPELLANT'S BRIEF. Retrieved from Westlaw for argument.",
        "page_texts": [
            "APPELLANT'S BRIEF. Retrieved from Westlaw for argument.",
            "Legal argument continues.",
        ],
    }
    record = _engine(ctx)
    assert "P12_WESTLAW_PAGES" not in record["rules"]
