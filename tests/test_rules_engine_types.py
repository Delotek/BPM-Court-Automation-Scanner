"""§1–§3 jurisdiction & document-type classification tests.

Spec examples pinned verbatim:

§1 — Allowed courts: Supreme Court / Court of Appeals (Civil, Family,
Criminal); lower/trial courts flagged or excluded.
§2 — Allowed types: all briefs, petitions, motions; jurisdiction-specific
special titles (Hawaii/Ohio/Indiana exact strings).
§3 — Disallowed: notices/orders/opinions/certificates/declarations/appendices/
requests/reports + named titles incl. "Motion to dismiss", "Complaint",
etc.; anything not in §2 → EXCLUDE.

Note: per §4 the Document Date is REQUIRED, so an otherwise-allowed document
missing its date resolves to REVIEW (F1_MISSING_DATE). Tests asserting INCLUDE
therefore always supply a date.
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
    }
    return RuleEngine(load_rules(), ctx=base | ctx).evaluate()


def test_j1_supreme_court_with_allowed_title_include():
    ctx = {
        "page1_text": "Supreme Court of the State of New York\nAPPELLANT BRIEF",
        "jurisdiction": "ny",
    }
    record = _engine(ctx)
    assert "J1_LOWER_COURT" not in record["rules"]
    assert record["decision"] == "INCLUDE"


def test_j1_district_court_appellant_brief_exclude():
    ctx = {
        "page1_text": "UNITED STATES DISTRICT COURT\nAPPELLANT BRIEF",
    }
    record = _engine(ctx)
    assert "J1_LOWER_COURT" in record["rules"]
    assert record["decision"] == "EXCLUDE"


def test_j1_no_court_defers_to_section_4():
    ctx = {
        "page1_text": "Some random document without any court header.",
    }
    record = _engine(ctx)
    assert "J1_LOWER_COURT" not in record["rules"]


def test_j1_court_of_appeals_is_allowed():
    ctx = {
        "page1_text": "UNITED STATES COURT OF APPEALS\nFOR THE SECOND CIRCUIT\nAPPELLANT BRIEF",
    }
    record = _engine(ctx)
    assert "J1_LOWER_COURT" not in record["rules"]
    assert record["decision"] == "INCLUDE"


def test_j2_appellant_brief_include():
    ctx = {
        "page1_text": "APPELLANT'S BRIEF",
    }
    record = _engine(ctx)
    assert any("J2_BRIEF" in rid for rid in record["rules"])
    assert record["decision"] == "INCLUDE"


def test_j2_petition_for_review_include():
    ctx = {
        "page1_text": "PETITION FOR REVIEW",
    }
    record = _engine(ctx)
    assert "J2_PETITION_REVIEW" in record["rules"]


def test_j2_ohio_memorandum_support_jurisdiction_include():
    ctx = {
        "page1_text": "MEMORANDUM IN SUPPORT OF JURISDICTION",
        "jurisdiction": "ohio",
    }
    record = _engine(ctx)
    assert "J2_SPECIAL_OH_MEM_JURISDICTION" in record["rules"]


def test_j2_hawaii_cert_application_only_when_hawaii():
    base = {"page1_text": "APPLICATION FOR WRIT OF CERTIORARI"}
    non_hi = _engine(base | {"jurisdiction": "ny"})
    hi = _engine(base | {"jurisdiction": "hawaii"})
    assert "J2_SPECIAL_HI_CERT_APP" not in non_hi["rules"]
    assert "J2_SPECIAL_HI_CERT_APP" in hi["rules"]


def test_j2_indiana_response_to_transfer_include():
    ctx = {
        "page1_text": "Response to Petition to Transfer",
        "jurisdiction": "indiana",
    }
    record = _engine(ctx)
    assert "J2_SPECIAL_IN_RESPONSE_TRANSFER" in record["rules"]


def test_j3_motion_to_dismiss_exclude():
    ctx = {
        "page1_text": "MOTION TO DISMISS",
    }
    record = _engine(ctx)
    assert "J3_MOTION_DISMISS" in record["rules"]
    assert record["decision"] == "EXCLUDE"


def test_j3_complaint_exclude():
    ctx = {
        "page1_text": "COMPLAINT",
    }
    record = _engine(ctx)
    assert "J3_COMPLAINT" in record["rules"]
    assert record["decision"] == "EXCLUDE"


def test_j3_notice_exclude():
    ctx = {
        "page1_text": "NOTICE OF APPEAL",
    }
    record = _engine(ctx)
    assert any("J3_NOT_BRIEF" in rid for rid in record["rules"])
    assert record["decision"] == "EXCLUDE"


def test_j3_unknown_document_type_exclude():
    ctx = {
        "page1_text": "CERTIFICATE OF SERVICE",
    }
    record = _engine(ctx)
    assert record["decision"] == "EXCLUDE"
    assert any("J3" in rid for rid in record["rules"])
