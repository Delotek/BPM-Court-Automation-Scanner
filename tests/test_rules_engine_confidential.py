"""§9 — Confidential / unredacted info detection tests.

Scan body AND appendices/exhibits for: medical records, SSN/SSS, TIN/Tax ID,
SID #, Driver's License #, bank account numbers.

- Already redacted → INCLUDE (C9_ALREADY_REDACTED).
- Found in appendices/exhibits → page_deletions carries those page numbers
  (C9_APPENDIX_CONFIDENTIAL) for full-page deletion before batching.
- Found in document body → redaction target (C9_BODY_CONFIDENTIAL) or EXCLUDE
  when it cannot be redacted (image page).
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


def test_c9_ssn_in_appendix_page_deletion_list():
    # SSN on a non-body page → mark that page for deletion, decision stays EXCLUDE
    # only if the page cannot be deleted; the record carries page_deletions.
    ctx = {
        "page1_text": "APPELLANT'S BRIEF with argument sections.",
        "page_texts": [
            "APPELLANT'S BRIEF",
            "Statement of facts with legal argument.",
            "EXHIBIT A\nSocial Security Number: 123-45-6789",
        ],
    }
    record = _engine(ctx)
    assert "C9_APPENDIX_CONFIDENTIAL" in record["rules"]
    assert 3 in record["page_deletions"]


def test_c9_medical_records_in_appendix_deletion_list():
    ctx = {
        "page1_text": "APPELLANT'S BRIEF",
        "page_texts": [
            "APPELLANT'S BRIEF",
            "Medical records for patient treatment dated 2024.",
        ],
    }
    record = _engine(ctx)
    assert "C9_APPENDIX_CONFIDENTIAL" in record["rules"]
    assert 2 in record["page_deletions"]


def test_c9_bank_account_in_body_redaction_target():
    ctx = {
        "page1_text": (
            "APPELLANT'S BRIEF. The trial evidence included the defendant's "
            "bank account number 1234567890123 which was improperly admitted."
        ),
        "page_texts": [
            "APPELLANT'S BRIEF. The trial evidence included the defendant's "
            "bank account number 1234567890123 which was improperly admitted."
        ],
    }
    record = _engine(ctx)
    assert "C9_BODY_CONFIDENTIAL" in record["rules"]
    assert record["redactions"], "body confidential data must produce a redaction target"


def test_c9_already_redacted_include():
    ctx = {
        "page1_text": (
            "APPELLANT'S BRIEF. The SSN was disclosed as XXX-XX-[REDACTED] "
            "and the record shows the redactions applied below."
        ),
        "page_texts": [
            "APPELLANT'S BRIEF. The SSN was disclosed as XXX-XX-[REDACTED].",
        ],
    }
    record = _engine(ctx)
    assert "C9_ALREADY_REDACTED" in record["rules"]
    assert "C9_BODY_CONFIDENTIAL" not in record["rules"]
    assert "C9_APPENDIX_CONFIDENTIAL" not in record["rules"]


def test_c9_clean_document_no_hits():
    ctx = {
        "page1_text": (
            "APPELLANT'S BRIEF. The court below erred in granting summary "
            "judgment. See Smith v. Jones, 12 N.Y.3d 100 (2009)."
        ),
        "page_texts": [
            "APPELLANT'S BRIEF. The court below erred.",
            "Argument continues with citation to controlling precedent.",
        ],
    }
    record = _engine(ctx)
    assert not any(rid.startswith("C9") for rid in record["rules"])


def test_c9_tin_and_driver_license_tokens():
    ctx = {
        "page1_text": "APPELLANT'S BRIEF",
        "page_texts": [
            "APPELLANT'S BRIEF",
            "TIN: 12-3456789 and Driver's License #: D1234567 in exhibit.",
        ],
    }
    record = _engine(ctx)
    assert "C9_APPENDIX_CONFIDENTIAL" in record["rules"]
    assert 2 in record["page_deletions"]
