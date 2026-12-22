"""Unit tests for month label parsing, date parsing, and docket extraction."""

from __future__ import annotations

from datetime import date

import pytest

from bpm_court_autoscan.motion_list import (
    extract_dockets_from_text,
    format_display_date,
    parse_decision_date,
    parse_month_label,
    parse_motion_list_date,
)


def test_parse_month_label_valid_and_case_variants() -> None:
    assert parse_month_label("DECEMBER 2026") == (2026, 12)
    assert parse_month_label("january 2025") == (2025, 1)
    assert parse_month_label("  March   2024 ") == (2024, 3)
    assert parse_month_label("Feb 2026") == (2026, 2)


@pytest.mark.parametrize(
    "bad_label",
    ["", "   ", "2026", "DECEMBER", "FOOBAR 2026", "DECEMBER 12", "12/2026", "DECEMBER 1800"],
)
def test_parse_month_label_invalid(bad_label: str) -> None:
    with pytest.raises(ValueError):
        parse_month_label(bad_label)


def test_parse_motion_list_date() -> None:
    parsed = parse_motion_list_date("12-11-2026_MOTION_LIST.pdf")
    assert parsed == date(2026, 12, 11)
    assert format_display_date(parsed) == "DECEMBER 11, 2026"

    parsed_path = parse_motion_list_date("C:/logs/motion_lists/01-05-2026_motion_list.pdf")
    assert parsed_path == date(2026, 1, 5)

    with pytest.raises(ValueError):
        parse_motion_list_date("not_a_motion_list.pdf")


def test_parse_decision_date() -> None:
    assert parse_decision_date("December 11, 2026 Decisions") == date(2026, 12, 11)
    assert parse_decision_date("Decision List", "https://example.invalid/12-04-2026.pdf") == date(
        2026, 12, 4
    )
    assert parse_decision_date("2026-11-19") == date(2026, 11, 19)

    with pytest.raises(ValueError):
        parse_decision_date("Decisions", "https://example.invalid/decision.pdf")


def test_extract_dockets_from_text_dedupe_and_empty() -> None:
    sample = """
    SUPREME COURT OF THE STATE OF NEW YORK
    APPELLATE DIVISION : SECOND JUDICIAL DEPARTMENT
    2023-01234  Smith v. Jones
    2024 - 05678  Matter of Doe
    2023-01234  Smith v. Jones (duplicate mention)
    2025-123456  Large Sequence Number
    """
    assert extract_dockets_from_text(sample) == [
        "2023-01234",
        "2024-05678",
        "2025-123456",
    ]
    assert extract_dockets_from_text("No docket numbers in scanned image text") == []
    assert extract_dockets_from_text("") == []
