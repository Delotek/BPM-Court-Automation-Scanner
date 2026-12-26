"""§2–§12 merged guards from the KY / strict-accuracy merge task.

Covers new §2 brief titles, §7 filing-status checks (incl. strict STRICKEN),
§8 S8_FULL_ADDRESS_BODY + exemptions, §9/§12 false-positive guards (Westlaw,
medical, bank), §12 PII / cleanup detectors (DOB, phone, email, minor photo,
envelope), Kentucky "MR" comment, DupLA suffix, coverage/check_statuses ledger,
fail-closed REVIEW, and PII value redaction in log output.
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


_GOOD_BRIEF = (
    "Supreme Court of the State of New York\n"
    "APPELLANT'S BRIEF\n\n"
    "PRELIMINARY STATEMENT\n"
    "Plaintiff argues the trial court erred in granting relief and seeks "
    "reversal of the ruling below. The issues are preserved for appeal and "
    "the standard of review is de novo.\n"
    "See Smith v. Jones, 12 N.Y.3d 100 (2009). Brown v. Board, 347 U.S. 483 (1954).\n\n"
    "STATEMENT OF THE CASE\n"
    "The parties are Plaintiff-appellant and Defendant-appellee. The pleading "
    "alleged breach of contract and negligence. After discovery, the trial court "
    "disposed of the case on the merits. This appeal followed.\n\n"
    "ARGUMENT\n"
    "POINT ONE: The court abused its discretion in granting relief.\n"
    "The record contains no evidence supporting the trial court's finding. Each "
    "element of the claim was addressed in the moving papers and remains "
    "undisputed by the opposing party.\n\n"
    "CONCLUSION\n"
    "For the foregoing reasons, this Court should reverse the ruling and "
    "remand for further proceedings consistent with this brief.\n"
)


# ------------------------------------------------------------------ §2 titles


def test_j2_response_brief_include():
    ctx = {"page1_text": "RESPONSE BRIEF OF THE APPELLEE"}
    record = _engine(ctx)
    assert "J2_BRIEF_RESPONSE" in record["rules"]
    assert record["decision"] == "INCLUDE"


def test_j2_appellant_reply_brief_include():
    ctx = {"page1_text": "APPELLANT REPLY BRIEF"}
    record = _engine(ctx)
    assert "J2_BRIEF_APPELLANT_REPLY" in record["rules"]
    assert record["decision"] == "INCLUDE"


def test_j2_cross_appellant_brief_include():
    ctx = {"page1_text": "CROSS-APPELLANT BRIEF"}
    record = _engine(ctx)
    assert "J2_BRIEF_CROSS_APPELLANT" in record["rules"]
    assert record["decision"] == "INCLUDE"


def test_j2_cross_appellee_brief_include():
    ctx = {"page1_text": "CROSS-APPELLEE BRIEF"}
    record = _engine(ctx)
    assert "J2_BRIEF_CROSS_APPELLEE" in record["rules"]
    assert record["decision"] == "INCLUDE"


def test_j2_cross_appellant_reply_brief_include():
    ctx = {"page1_text": "CROSS-APPELLANT REPLY BRIEF"}
    record = _engine(ctx)
    assert "J2_BRIEF_CROSS_APPELLANT_REPLY" in record["rules"]
    assert record["decision"] == "INCLUDE"


def test_j2_combined_appellee_cross_appellant_include():
    ctx = {"page1_text": "COMBINED APPELLEE/CROSS-APPELLANT BRIEF"}
    record = _engine(ctx)
    assert "J2_BRIEF_COMBINED_APPELLEE_CROSS_APPELLANT" in record["rules"]
    assert record["decision"] == "INCLUDE"


def test_j2_combined_reply_cross_appellee_include():
    ctx = {"page1_text": "COMBINED REPLY/CROSS-APPELLEE BRIEF"}
    record = _engine(ctx)
    assert "J2_BRIEF_COMBINED_REPLY_CROSS_APPELLEE" in record["rules"]
    assert record["decision"] == "INCLUDE"


def test_j2_pro_se_brief_include():
    ctx = {"page1_text": "PRO SE BRIEF OF APPELLANT"}
    record = _engine(ctx)
    assert "J2_BRIEF_PRO_SE" in record["rules"]
    assert record["decision"] == "INCLUDE"


def test_j2_numeric_suffix_preserved():
    ctx = {
        "page1_text": "APPELLANT'S BRIEF1",
        "filename": "case_Brief2.pdf",
    }
    record = _engine(ctx)
    assert record["decision"] == "INCLUDE"


# ------------------------------------------------------------------ §7 filing status


def test_q7_stricken_strict_exclude():
    ctx = {
        "page1_text": "APPELLANT'S BRIEF\nSTRICKEN FROM THE RECORD BY ORDER",
    }
    record = _engine(ctx)
    assert "Q7_STRICKEN" in record["rules"]
    assert record["decision"] == "EXCLUDE"


def test_q7_stricken_motion_to_strike_not_flagged():
    # A reference to a "motion to strike" about a different filing is NOT this
    # document being stricken.
    ctx = {
        "page1_text": "APPELLANT'S BRIEF\nThe movant's motion to strike is denied.",
    }
    record = _engine(ctx)
    assert "Q7_STRICKEN" not in record["rules"]


def test_q7_withdrawn_exclude():
    ctx = {"page1_text": "NOTICE OF WITHDRAWAL — WITHDRAWN BY COUNSEL"}
    record = _engine(ctx)
    assert "Q7_WITHDRAWN" in record["rules"]
    assert record["decision"] == "EXCLUDE"


def test_q7_rejected_exclude():
    ctx = {"page1_text": "FILING REJECTED — DEFICIENT FORMAT"}
    record = _engine(ctx)
    assert "Q7_REJECTED" in record["rules"]
    assert record["decision"] == "EXCLUDE"


def test_q7_superseded_exclude():
    ctx = {"page1_text": "SUPERSEDED BY LATER AMENDED BRIEF FILED 01/02/2025"}
    record = _engine(ctx)
    assert "Q7_SUPERSEDED" in record["rules"]
    assert record["decision"] == "EXCLUDE"


def test_q7_confidential_review():
    ctx = {
        "page1_text": _GOOD_BRIEF + "\nCONFIDENTIAL — FILED UNDER SEAL",
    }
    record = _engine(ctx)
    assert "Q7_CONFIDENTIAL" in record["rules"]
    assert record["decision"] == "REVIEW"


def test_q7_returned_then_filed_not_excluded():
    # RETURNED stamp WITH a subsequent FILED stamp → not excluded.
    ctx = {
        "page1_text": _GOOD_BRIEF + "\nRETURNED FOR CORRECTION ... FILED 01/05/2025",
    }
    record = _engine(ctx)
    assert "Q7_RETURNED" not in record["rules"]


def test_q7_returned_no_filed_review():
    ctx = {
        "page1_text": _GOOD_BRIEF + "\nRETURNED TO COUNSEL FOR REFILE",
    }
    record = _engine(ctx)
    assert "Q7_RETURNED" in record["rules"]
    assert record["decision"] == "REVIEW"


# ------------------------------------------------------------------ §8 full address body + exemptions


def test_s8_full_address_body_exclude():
    blocks = [
        {"rect": [200, 300, 500, 400], "text": "The appellant resides at 1234 Maple Street, Springfield, IL 62704."},
    ]
    ctx = {
        "page1_text": "APPELLANT'S BRIEF",
        "page1_text_blocks": blocks,
    }
    record = _engine(ctx)
    assert "S8_FULL_ADDRESS_BODY" in record["rules"]
    assert record["decision"] == "EXCLUDE"


def test_s8_full_address_body_exempt_attorney_office():
    blocks = [
        {"rect": [200, 300, 500, 400], "text": "Counsel's office: 9876 Attorney Lane, Suite 400, Law Firm Plaza."},
    ]
    ctx = {
        "page1_text": "APPELLANT'S BRIEF",
        "page1_text_blocks": blocks,
    }
    record = _engine(ctx)
    assert "S8_FULL_ADDRESS_BODY" not in record["rules"]


def test_s8_full_address_body_exempt_correctional():
    blocks = [
        {"rect": [200, 300, 500, 400], "text": "Inmate housed at 555 Correctional Road, State Prison."},
    ]
    ctx = {
        "page1_text": "APPELLANT'S BRIEF",
        "page1_text_blocks": blocks,
    }
    record = _engine(ctx)
    assert "S8_FULL_ADDRESS_BODY" not in record["rules"]


# ------------------------------------------------------------------ §9 / §12 false-positive guards


def test_p12_westlaw_citation_not_attachment():
    # A bare WL citation in an exhibit page is NOT a Westlaw attachment.
    ctx = {
        "page1_text": "APPELLANT'S BRIEF",
        "page_texts": [
            "APPELLANT'S BRIEF",
            "See Smith v. Jones, 2004 WL 1234567 (citation only).",
        ],
    }
    record = _engine(ctx)
    assert "P12_WESTLAW_PAGES" not in record["rules"]


def test_p12_westlaw_brand_is_attachment():
    ctx = {
        "page1_text": "APPELLANT'S BRIEF",
        "page_texts": [
            "APPELLANT'S BRIEF",
            "PRINTED FROM WESTLAW — Thomson Reuters KeyCite report.",
        ],
    }
    record = _engine(ctx)
    assert "P12_WESTLAW_PAGES" in record["rules"]
    assert 2 in record["page_deletions"]


def test_p12_medical_discussion_not_record():
    # General injury discussion is NOT a medical record attachment.
    ctx = {
        "page1_text": "APPELLANT'S BRIEF",
        "page_texts": [
            "APPELLANT'S BRIEF",
            "The plaintiff was diagnosed with a back injury and incurred medical expenses.",
        ],
    }
    record = _engine(ctx)
    assert "P12_MEDICAL_PAGES" not in record["rules"]


def test_p12_medical_record_is_attachment():
    ctx = {
        "page1_text": _GOOD_BRIEF,
        "page_texts": [
            _GOOD_BRIEF,
            "EXHIBIT B — Nursing notes and physician chart, treatment record.",
        ],
    }
    record = _engine(ctx)
    assert "P12_MEDICAL_PAGES" in record["rules"]
    assert 2 in record["page_deletions"]


def test_c9_bank_name_not_account_number():
    # Bank name + dollar amount alone is NOT an exposed account number.
    ctx = {
        "page1_text": (
            "APPELLANT'S BRIEF. The account at First National Bank holds "
            "$5,000.00 in insurance premiums under policy number POL-123."
        ),
        "page_texts": [
            "APPELLANT'S BRIEF. The account at First National Bank holds "
            "$5,000.00 in insurance premiums under policy number POL-123."
        ],
    }
    record = _engine(ctx)
    assert "C9_BODY_CONFIDENTIAL" not in record["rules"]


def test_c9_blank_account_field_not_flagged():
    ctx = {
        "page1_text": "Bank account number: ____ (not provided).",
        "page_texts": ["Bank account number: ____ (not provided)."],
    }
    record = _engine(ctx)
    assert "C9_BODY_CONFIDENTIAL" not in record["rules"]


def test_c9_masked_identifier_not_flagged():
    ctx = {
        "page1_text": "Bank account: ****1234 (partially masked).",
        "page_texts": ["Bank account: ****1234 (partially masked)."],
    }
    record = _engine(ctx)
    assert "C9_BODY_CONFIDENTIAL" not in record["rules"]


# ------------------------------------------------------------------ §12 PII / cleanup


def test_p12_dob_flagged():
    ctx = {
        "page1_text": "APPELLANT'S BRIEF",
        "page_texts": [
            "APPELLANT'S BRIEF",
            "Date of birth: 03/14/1985.",
        ],
    }
    record = _engine(ctx)
    assert "P12_DOB" in record["rules"]
    assert 2 in record["page_deletions"]


def test_p12_phone_flagged_private():
    ctx = {
        "page1_text": _GOOD_BRIEF,
        "page_texts": [
            _GOOD_BRIEF,
            "Call the witness at 555-123-4567.",
        ],
    }
    record = _engine(ctx)
    assert "P12_PHONE" in record["rules"]
    assert 2 in record["page_deletions"]


def test_p12_phone_exempt_attorney():
    ctx = {
        "page1_text": "APPELLANT'S BRIEF",
        "page_texts": [
            "APPELLANT'S BRIEF",
            "Attorney Jane Roe, 555-987-6543, counsel for appellant.",
        ],
    }
    record = _engine(ctx)
    assert "P12_PHONE" not in record["rules"]


def test_p12_email_flagged_private():
    ctx = {
        "page1_text": _GOOD_BRIEF,
        "page_texts": [
            _GOOD_BRIEF,
            "Contact jane.doe@example.com for details.",
        ],
    }
    record = _engine(ctx)
    assert "P12_EMAIL" in record["rules"]
    assert 2 in record["page_deletions"]


def test_p12_email_exempt_attorney():
    ctx = {
        "page1_text": _GOOD_BRIEF,
        "page_texts": [
            _GOOD_BRIEF,
            "Counsel: attorney@lawfirm.com.",
        ],
    }
    record = _engine(ctx)
    assert "P12_EMAIL" not in record["rules"]


def test_p12_envelope_flagged():
    ctx = {
        "page1_text": _GOOD_BRIEF,
        "page_texts": [
            _GOOD_BRIEF,
            "MAILING ENVELOPE — reverse side scan.",
        ],
    }
    record = _engine(ctx)
    assert "P12_ENVELOPE" in record["rules"]
    assert 2 in record["page_deletions"]


# ------------------------------------------------------------------ Kentucky / DupLA


def test_kentucky_mr_comment():
    ctx = {
        "page1_text": _GOOD_BRIEF,
        "jurisdiction": "kentucky",
    }
    record = _engine(ctx)
    assert any("MR" in note for note in record["sticky_notes"])


def test_dupla_suffix_appended():
    ctx = {
        "page1_text": _GOOD_BRIEF,
        "lexis_dup_confirmed": True,
        "lexis_site": "LexisNexis Advance",
    }
    record = _engine(ctx)
    assert record["rename_suffix"] == "DupLA LexisNexis Advance"


def test_dupla_suffix_default_site():
    ctx = {
        "page1_text": _GOOD_BRIEF,
        "lexis_dup_confirmed": True,
    }
    record = _engine(ctx)
    assert record["rename_suffix"] == "DupLA"


def test_pending_lexis_does_not_block_precleared_include():
    ctx = {
        "page1_text": _GOOD_BRIEF,
        "lexis_dup_confirmed": False,
        "pre_cleared": True,
    }
    record = _engine(ctx)
    assert record["decision"] == "INCLUDE"


# ------------------------------------------------------------------ coverage / fail-closed


def test_coverage_ledger_present():
    ctx = {
        "page1_text": "APPELLANT'S BRIEF with argument.",
        "page_texts": ["APPELLANT'S BRIEF with argument.", "", "   "],
    }
    record = _engine(ctx)
    assert record["coverage"]["total_pages"] == 3
    assert record["coverage"]["text_ranges"] == 1
    assert record["coverage"]["visual_ranges"] == 2
    assert record["coverage"]["unverified_ranges"] == 2


def test_check_statuses_keys_present():
    ctx = {"page1_text": _GOOD_BRIEF}
    record = _engine(ctx)
    statuses = record["check_statuses"]
    for key in ("courts", "titles", "fields", "quality", "sensitive", "confidential", "cleanup", "duplicates"):
        assert key in statuses
        assert statuses[key] in ("CLEAR", "FOUND", "UNVERIFIED", "NOT_CHECKED")


def test_fail_closed_review_when_unverified():
    # No usable page-1 text + an unverified page range → forced REVIEW.
    ctx = {
        "page1_text": "",
        "page_texts": ["", "   ", "image only"],
    }
    record = _engine(ctx)
    assert record["decision"] == "REVIEW"


def test_fail_closed_not_triggered_for_precleared():
    ctx = {
        "page1_text": _GOOD_BRIEF,
        "page_texts": [_GOOD_BRIEF, "image only"],
        "pre_cleared": True,
    }
    record = _engine(ctx)
    assert record["decision"] == "INCLUDE"


def test_check_statuses_never_clear_for_image_only():
    ctx = {
        "page1_text": "APPELLANT'S BRIEF",
        "page_texts": ["APPELLANT'S BRIEF", "   ", "image-only page"],
    }
    record = _engine(ctx)
    # quality / cleanup are page-dependent and NOT_CHECKED or UNVERIFIED here.
    assert record["check_statuses"]["quality"] != "CLEAR"
    assert record["check_statuses"]["cleanup"] != "CLEAR"


# ------------------------------------------------------------------ PII value redaction in log output


def test_redactions_never_contain_actual_values():
    # Reasons must report category + page only, never SSN / address / victim.
    ctx = {
        "page1_text": (
            "APPELLANT'S BRIEF. SSN 123-45-6789 and address 1234 Maple Street "
            "appear in the record."
        ),
        "page_texts": [
            "APPELLANT'S BRIEF.",
            "SSN 123-45-6789 appears on this exhibit page.",
        ],
    }
    record = _engine(ctx)
    combined = " ".join(record["reasons"] + record["sticky_notes"])
    assert "123-45-6789" not in combined
    assert "1234 Maple Street" not in combined
    assert "Maple Street" not in combined


def test_q7_stricken_whole_document_not_page_salvage():
    # STRICKEN is whole-document EXCLUDE — no page_deletions that would imply
    # salvaging stricken pages.
    ctx = {
        "page1_text": "APPELLANT'S BRIEF — STRICKEN",
        "page_texts": ["APPELLANT'S BRIEF — STRICKEN", "Page 2 content."],
    }
    record = _engine(ctx)
    assert record["decision"] == "EXCLUDE"
    assert record["page_deletions"] == []


def test_s8_victim_defendant_confusion_guard():
    # "convicted of rape" alone is not graphic → no S8_GRAPHIC_ABUSE, and the
    # defendant is not confused with a victim.
    ctx = {
        "page1_text": "The defendant was convicted of rape and sentenced to prison.",
    }
    record = _engine(ctx)
    assert "S8_GRAPHIC_ABUSE" not in record["rules"]


def test_p12_page_numbers_are_1_based_physical():
    ctx = {
        "page1_text": "APPELLANT'S BRIEF",
        "page_texts": [
            "APPELLANT'S BRIEF",   # page 1 (body, never deleted)
            "EXHIBIT A — physician note.",  # page 2
        ],
    }
    record = _engine(ctx)
    assert "P12_MEDICAL_PAGES" in record["rules"]
    assert record["page_deletions"] == [2]
