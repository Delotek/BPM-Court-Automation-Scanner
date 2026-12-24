"""§8 — Sensitive & restricted case type tests.

Adoption / TPR / juvenile delinquency → EXCLUDE any jurisdiction.
Criminal sexual assault naming victim's full name and/or minor's name → EXCLUDE.
Georgia ONLY: any criminal case mentioning victim's full name OR initials → EXCLUDE.
Graphic sexual-abuse descriptions → REVIEW (human sign-off).
Full address with house number → EXCLUDE; partial address (street + city, no
house number) allowed.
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


def test_s8_adoption_exclude():
    ctx = {
        "page1_text": "In the Matter of the ADOPTION of Baby Girl Doe",
    }
    record = _engine(ctx)
    assert "S8_ADOPTION" in record["rules"]
    assert record["decision"] == "EXCLUDE"


def test_s8_tpr_exclude():
    ctx = {
        "page1_text": "PETITION FOR TERMINATION OF PARENTAL RIGHTS",
    }
    record = _engine(ctx)
    assert "S8_TPR" in record["rules"]
    assert record["decision"] == "EXCLUDE"


def test_s8_juvenile_delinquency_exclude():
    ctx = {
        "page1_text": "In the Matter of J.D., a JUVENILE DELINQUENCY proceeding",
    }
    record = _engine(ctx)
    assert "S8_JUVENILE" in record["rules"]
    assert record["decision"] == "EXCLUDE"


def test_s8_sexual_assault_victim_full_name_exclude():
    ctx = {
        "page1_text": (
            "CRIMINAL SEXUAL ASSAULT case. The victim, Jane Martinez, testified "
            "before the grand jury regarding the assault."
        ),
    }
    record = _engine(ctx)
    assert "S8_SEXUAL_VICTIM_NAME" in record["rules"]
    assert record["decision"] == "EXCLUDE"


def test_s8_sexual_assault_minor_name_exclude():
    ctx = {
        "page1_text": (
            "Criminal sexual abuse case involving a minor, eight-year-old Tommy R., "
            "who disclosed the abuse to his teacher."
        ),
    }
    record = _engine(ctx)
    assert "S8_SEXUAL_VICTIM_NAME" in record["rules"]
    assert record["decision"] == "EXCLUDE"


def test_s8_georgia_victim_full_name_exclude():
    ctx = {
        "page1_text": (
            "State of Georgia, criminal case. The State called victim Alicia "
            "Crawford to testify about the events of the night in question."
        ),
        "jurisdiction": "georgia",
    }
    record = _engine(ctx)
    assert "S8_GA_VICTIM" in record["rules"]
    assert record["decision"] == "EXCLUDE"


def test_s8_georgia_victim_initials_exclude():
    # Georgia: initials alone count as a victim mention in criminal cases.
    ctx = {
        "page1_text": (
            "GEORGIA criminal appeal. The trial court erred in admitting the "
            "statement of the victim, identified as A.C., at trial."
        ),
        "jurisdiction": "georgia",
    }
    record = _engine(ctx)
    assert "S8_GA_VICTIM" in record["rules"]
    assert record["decision"] == "EXCLUDE"


def test_s8_georgia_non_criminal_victim_mention_ok():
    # Civil case in Georgia mentioning a person is not a victim-mention.
    ctx = {
        "page1_text": (
            "Supreme Court of Georgia. Civil appeal regarding a contract "
            "dispute between Alicia Crawford and the City of Atlanta."
        ),
        "jurisdiction": "georgia",
    }
    record = _engine(ctx)
    assert "S8_GA_VICTIM" not in record["rules"]


def test_s8_non_georgia_criminal_victim_mention_needs_full_name():
    # Outside Georgia, a bare name in a civil brief is not §8 flag.
    ctx = {
        "page1_text": (
            "New York civil appeal. The witness, Jane Smith, executed an "
            "affidavit in support of the motion."
        ),
        "jurisdiction": "ny",
    }
    record = _engine(ctx)
    assert "S8_GA_VICTIM" not in record["rules"]
    assert "S8_SEXUAL_VICTIM_NAME" not in record["rules"]


def test_s8_graphic_abuse_review():
    ctx = {
        "page1_text": (
            "CRIMINAL SEXUAL ABUSE appeal. The testimony described in graphic "
            "detail the sexual assault, including explicit descriptions of the "
            "acts committed against the victim."
        ),
    }
    record = _engine(ctx)
    assert "S8_GRAPHIC_ABUSE" in record["rules"]
    assert record["decision"] in ("REVIEW", "EXCLUDE")


def test_s8_full_address_exclude():
    ctx = {
        "page1_text": (
            "The appellant resides at 1234 Maple Street, Springfield, IL 62704, "
            "as stated in the record below."
        ),
    }
    record = _engine(ctx)
    assert "S8_FULL_ADDRESS" in record["rules"]
    assert record["decision"] == "EXCLUDE"


def test_s8_partial_address_allowed():
    # Street + city WITHOUT a house number is allowed per the Job Aid.
    ctx = {
        "page1_text": (
            "The events occurred near Maple Street in Springfield, as described "
            "by the witnesses."
        ),
    }
    record = _engine(ctx)
    assert "S8_FULL_ADDRESS" not in record["rules"]
