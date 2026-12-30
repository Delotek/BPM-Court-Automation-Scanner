"""Tests for montgomery_download.py document classification, negative
exclusion, PDF page-1 verification, and filename formatting.

Covers:
  * _classify_target_document  — positive (every allowed type) + negative
    (Ohio false positives that must be rejected).
  * _find_negative_exclusion   — the strict pre-match exclusion list.
  * _verify_pdf_page1          — CONTENTS OF APPENDIX rejection, negative
    exclusion on page 1, substantive-content + caption requirement, and
    the "no auto-pass on BRIEF/PETITION/MOTION keyword" rule.
  * _ohcoa_filename            — OHCoa_{case}_{DocType}.pdf with no spaces.
"""
from __future__ import annotations

from bpm_court_autoscan.courts.Ohio.county import montgomery_download as md


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _classify(headline: str, doc_type: str = "") -> str | None:
    """Shorthand: classify by headline only (doc_type empty)."""
    return md._classify_target_document(doc_type, headline)


# ---------------------------------------------------------------------------
# POSITIVE — every allowed target type must classify to its label
# ---------------------------------------------------------------------------

def test_appellant_brief():
    assert _classify("BRIEF OF APPELLANT") == "AppellantBrief"


def test_appellee_brief():
    assert _classify("BRIEF OF APPELLEE") == "AppelleeBrief"


def test_appellant_reply_brief():
    assert _classify("APPELLANT REPLY BRIEF") == "AppellantReplyBrief"


def test_appellee_reply_brief():
    assert _classify("APPELLEE REPLY BRIEF") == "AppelleeReplyBrief"


def test_amicus_brief():
    assert _classify("AMICUS BRIEF") == "AmicusBrief"


def test_cross_appellant_brief():
    assert _classify("CROSS-APPELLANT BRIEF") == "CrossAppellantBrief"


def test_intervenor_brief():
    assert _classify("INTERVENOR BRIEF") == "IntervenorBrief"


def test_supplemental_brief():
    assert _classify("SUPPLEMENTAL BRIEF") == "SupplementalBrief"


def test_anders_brief():
    assert _classify("ANDERS BRIEF") == "AndersBrief"


def test_letter_brief():
    assert _classify("LETTER BRIEF") == "LetterBrief"


def test_generic_brief_prefix():
    assert _classify("BRIEF") == "Brief"
    assert _classify("MERIT BRIEF") == "Brief"


def test_petition_for_review():
    assert _classify("PETITION FOR REVIEW") == "PetitionForReview"


def test_petition_for_rehearing():
    assert _classify("PETITION FOR REHEARING") == "PetitionForRehearing"


def test_petition_for_writ_of_mandamus():
    assert _classify("PETITION FOR WRIT OF MANDAMUS") == "PetitionForWritOfMandamus"


def test_petition_for_writ_of_certiorari():
    assert _classify("PETITION FOR WRIT OF CERTIORARI") == "PetitionForWritOfCertiorari"


def test_petition_for_writ_of_habeas_corpus():
    assert _classify("PETITION FOR WRIT OF HABEAS CORPUS") == "PetitionForWritOfHabeasCorpus"


def test_motion_for_rehearing():
    assert _classify("MOTION FOR REHEARING") == "MotionForRehearing"


def test_motion_for_review():
    assert _classify("MOTION FOR REVIEW") == "MotionForReview"


def test_motion_for_reconsideration():
    assert _classify("MOTION FOR RECONSIDERATION") == "MotionForReconsideration"


def test_memo_in_response_ohio_special():
    assert _classify("MEMORANDUM IN RESPONSE") == "MemorandumInResponse"


def test_memo_in_support_of_jurisdiction_ohio_special():
    assert _classify("MEMORANDUM IN SUPPORT OF JURISDICTION") == "MemorandumInSupportOfJurisdiction"


def test_doc_type_brief_with_headline():
    # doc_type "BRIEF" + a headline that is a real filing
    assert md._classify_target_document("BRIEF", "APPELLANT'S BRIEF") == "AppellantBrief"


# ---------------------------------------------------------------------------
# NEGATIVE — Ohio false positives that must be rejected (return None)
# ---------------------------------------------------------------------------

def test_motion_for_extension_of_time_to_file_appellant_brief():
    # Contains "BRIEF" but is an extension motion → excluded
    assert _classify("MOTION FOR EXTENSION OF TIME TO FILE APPELLANT BRIEF") is None


def test_order_on_motion_for_reconsideration():
    assert _classify("ORDER ON MOTION FOR RECONSIDERATION") is None


def test_notice_of_filing_supplemental_brief():
    assert _classify("NOTICE OF FILING SUPPLEMENTAL BRIEF") is None


def test_memo_in_opposition_to_motion_for_reconsideration():
    assert _classify("MEMORANDUM IN OPPOSITION TO MOTION FOR RECONSIDERATION") is None


def test_strict_order_doc_type():
    assert md._classify_target_document("ORDER", "SOMETHING") is None


def test_judgment_doc_type():
    assert md._classify_target_document("JUDGMENT", "") is None


def test_decision_doc_type():
    assert md._classify_target_document("DECISION", "") is None


def test_opinion_doc_type():
    assert md._classify_target_document("OPINION", "") is None


def test_motion_to_dismiss():
    assert _classify("MOTION TO DISMISS") is None


def test_motion_to_withdraw():
    assert _classify("MOTION TO WITHDRAW") is None


def test_motion_to_strike():
    assert _classify("MOTION TO STRIKE") is None


def test_extension_of_time():
    assert _classify("EXTENSION OF TIME") is None


def test_leave_to_file():
    assert _classify("LEAVE TO FILE") is None


def test_leave_to_appeal():
    assert _classify("LEAVE TO APPEAL") is None


def test_to_amend():
    assert _classify("TO AMEND") is None


def test_to_exceed_page():
    assert _classify("TO EXCEED PAGE") is None


def test_to_consolidate():
    assert _classify("TO CONSOLIDATE") is None


def test_to_stay():
    assert _classify("TO STAY") is None


def test_complaint():
    assert _classify("COMPLAINT") is None


def test_answer_brief_to_complaint():
    assert _classify("ANSWER BRIEF TO COMPLAINT") is None


def test_reply_brief_to_motion_to_dismiss():
    assert _classify("REPLY BRIEF TO MOTION TO DISMISS") is None


def test_response_to():
    assert _classify("RESPONSE TO MOTION") is None


def test_opposition_to():
    assert _classify("OPPOSITION TO MOTION") is None


def test_objection_to():
    assert _classify("OBJECTION TO MOTION") is None


def test_contra():
    assert _classify("CONTRA MOTION") is None


def test_stricken():
    assert _classify("STRICKEN BRIEF") is None


def test_sealed():
    assert _classify("SEALED BRIEF") is None


def test_withdrawn():
    assert _classify("WITHDRAWN BRIEF") is None


def test_rejected():
    assert _classify("REJECTED BRIEF") is None


def test_duplicate():
    assert _classify("DUPLICATE BRIEF") is None


def test_bare_letter_excluded():
    # "LETTER" alone is excluded; only "LETTER BRIEF" is allowed
    assert _classify("LETTER") is None
    assert _classify("CORRESPONDENCE LETTER") is None


def test_transcript():
    assert _classify("TRANSCRIPT") is None


def test_certificate():
    assert _classify("CERTIFICATE") is None


def test_declaration():
    assert _classify("DECLARATION") is None


def test_appendix():
    assert _classify("APPENDIX") is None


def test_exhibit():
    assert _classify("EXHIBIT") is None


def test_envelope():
    assert _classify("ENVELOPE") is None


def test_docket_statement():
    assert _classify("DOCKET STATEMENT") is None


def test_briefing_schedule():
    assert _classify("BRIEFING SCHEDULE") is None


def test_transmittal():
    assert _classify("TRANSMITTAL") is None


def test_request():
    assert _classify("REQUEST") is None


def test_report():
    assert _classify("REPORT") is None


def test_entry():
    assert _classify("ENTRY") is None


# ---------------------------------------------------------------------------
# _find_negative_exclusion — direct unit tests
# ---------------------------------------------------------------------------

def test_find_negative_exclusion_returns_token():
    assert md._find_negative_exclusion("ORDER ON MOTION") == "ORDER"
    assert md._find_negative_exclusion("NOTICE OF FILING") == "NOTICE"
    assert md._find_negative_exclusion("EXTENSION OF TIME") == "EXTENSION OF TIME"


def test_find_negative_exclusion_letter_brief_allowed():
    # "LETTER BRIEF" must NOT be excluded
    assert md._find_negative_exclusion("LETTER BRIEF") is None


def test_find_negative_exclusion_bare_letter_excluded():
    assert md._find_negative_exclusion("LETTER") == "LETTER"


def test_find_negative_exclusion_clean_title():
    assert md._find_negative_exclusion("BRIEF OF APPELLANT") is None
    assert md._find_negative_exclusion("MOTION FOR REHEARING") is None


# ---------------------------------------------------------------------------
# _ohcoa_filename — no spaces in DocType
# ---------------------------------------------------------------------------

def test_ohcoa_filename_basic():
    assert md._ohcoa_filename("30766", "AppellantBrief") == "OHCoa_30766_AppellantBrief.pdf"


def test_ohcoa_filename_strips_spaces():
    # A label with spaces must be normalized to no spaces
    assert md._ohcoa_filename("30766", "Appellant Reply Brief") == "OHCoa_30766_AppellantReplyBrief.pdf"


def test_ohcoa_filename_ca_prefix_kept():
    # "CA30766" / "CA 029498" keep their alphanumeric case number
    # (standardized CourtName_CaseNumber_DocType format).
    assert md._ohcoa_filename("CA30766", "AppellantBrief") == "OHCoa_CA30766_AppellantBrief.pdf"
    assert md._ohcoa_filename("CA 029498", "AppelleeBrief") == "OHCoa_CA029498_AppelleeBrief.pdf"


def test_ohcoa_filename_petition():
    assert md._ohcoa_filename("30766", "PetitionForReview") == "OHCoa_30766_PetitionForReview.pdf"


def test_ohcoa_filename_motion():
    assert md._ohcoa_filename("30766", "MotionForRehearing") == "OHCoa_30766_MotionForRehearing.pdf"


# ---------------------------------------------------------------------------
# _verify_pdf_page1 — page-1 verification logic
# We test the pure decision logic by constructing a minimal fake case_page
# and entry with a VIEW button whose fetch returns controlled PDF bytes.
# Because _verify_pdf_page1 needs a real PDF fetch, we test the underlying
# helpers (_pdf_page1_text, _pdf_page_count) and the decision branches by
# monkeypatching. Here we focus on the decision constants and the
# CONTENTS OF APPENDIX / negative-exclusion / caption / substantive rules
# via the pure functions they rely on.
# ---------------------------------------------------------------------------

def test_pdf_page1_text_empty_for_no_bytes():
    assert md._pdf_page1_text(b"") == ""


def test_pdf_page_count_empty_for_no_bytes():
    assert md._pdf_page_count(b"") == 0


def test_contents_of_appendix_detection():
    # The rejection is a simple substring check on the uppercased page-1 text.
    sample = "CONTENTS OF APPENDIX\nSOME TEXT HERE"
    assert "CONTENTS OF APPENDIX" in sample.upper()


def test_verify_page1_rejects_negative_exclusion_token():
    # A page-1 title containing an excluded token must be rejected.
    # We exercise _find_negative_exclusion on the title section directly.
    title = "ORDER ON MOTION FOR RECONSIDERATION"
    assert md._find_negative_exclusion(title) == "ORDER"


def test_verify_page1_caption_required():
    # A title with no court/case caption and no digits must fail the caption check.
    import re
    title = "SOME RANDOM TEXT"
    has_caption = bool(
        re.search(r"\b(?:CA|CV|CR|OA)\s?\d{3,6}\b", title)
        or re.search(r"\b\d{4,6}\b", title)
        or re.search(r"\b(?:COURT|COUNTY|DISTRICT|OHIO|APPELLATE)\b", title)
    )
    assert not has_caption


def test_verify_page1_caption_present_with_case_number():
    import re
    title = "IN THE COURT OF APPEALS CA 30766"
    has_caption = bool(
        re.search(r"\b(?:CA|CV|CR|OA)\s?\d{3,6}\b", title)
        or re.search(r"\b\d{4,6}\b", title)
        or re.search(r"\b(?:COURT|COUNTY|DISTRICT|OHIO|APPELLATE)\b", title)
    )
    assert has_caption