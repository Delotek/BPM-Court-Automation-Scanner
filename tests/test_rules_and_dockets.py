"""Unit tests for brief rules, docket normalization, store helpers, and accuracy comparison."""

from __future__ import annotations

import csv
from pathlib import Path

from bpm_court_autoscan.compare import compare_manual_to_state, load_manual_results_csv
from bpm_court_autoscan.docket_list import load_docket_list, normalize_docket
from bpm_court_autoscan.rules import (
    is_brief_title,
    is_deleted_title,
    is_target_category_phrase,
)
from bpm_court_autoscan.store import (
    COLLISION,
    DOWNLOADED,
    HIT,
    NO_BRIEF,
    NOT_FOUND,
    append_download_log,
    append_later_check,
    read_later_check,
    unique_target,
)


def test_is_deleted_title_matches_deleted_marker() -> None:
    assert is_deleted_title("Appellant's Brief *** DELETED ***") is True
    assert is_deleted_title("  reply brief *** deleted ***  ") is True
    assert is_deleted_title("Appellant's Brief") is False
    assert is_deleted_title("") is False
    assert is_deleted_title(None) is False


def test_is_target_category_phrase_matches_job_aid_phrases() -> None:
    assert is_target_category_phrase("Motion for Rehearing") is True
    assert is_target_category_phrase("MOTION FOR REVIEW") is True
    assert is_target_category_phrase("Motion for Reconsideration") is True
    assert is_target_category_phrase("Writ of Mandamus") is True
    assert is_target_category_phrase("Petition for Review") is True
    assert is_target_category_phrase("Writ of Habeas Corpus") is True
    assert is_target_category_phrase("Notice of Motion") is False
    assert is_target_category_phrase("Appellant's Brief") is False
    assert is_target_category_phrase("") is False
    assert is_target_category_phrase(None) is False


def test_is_brief_title_carve_out_for_target_categories() -> None:
    # Target category phrases win over the generic "motion" exclude word.
    assert is_brief_title("Motion for Rehearing") is True
    assert is_brief_title("Motion for Review") is True
    assert is_brief_title("Motion for Reconsideration") is True
    assert is_brief_title("Writ of Mandamus") is True
    assert is_brief_title("Petition for Rehearing") is True
    # Non-carved-out titles still honor the exclude words.
    assert is_brief_title("Notice of Motion") is False
    assert is_brief_title("Affirmation in Opposition") is False
    # Plain briefs still match.
    assert is_brief_title("Appellant's Brief") is True
    assert is_brief_title("Reply Brief") is True


def test_brief_matching_include_exclude_and_empty() -> None:
    assert is_brief_title("Appellant's Brief") is True
    assert is_brief_title("Brief for Respondent") is True
    assert is_brief_title("BRIEF FOR DEFENDANT-APPELLANT") is True

    # Exclude wins
    assert is_brief_title("Notice of Brief Filing") is False
    assert is_brief_title("Motion to File Oversized Brief") is False
    assert is_brief_title("Order Regarding Brief") is False
    assert is_brief_title("Stipulation Extending Brief Time") is False
    assert is_brief_title("Affirmation in Support of Brief") is False

    # Non-brief
    assert is_brief_title("Record on Appeal") is False
    assert is_brief_title("") is False
    assert is_brief_title("   ") is False
    assert is_brief_title(None) is False

    # Custom words
    assert is_brief_title("Supplemental Memo", include_any=["memo"], exclude_any=["reply"]) is True
    assert is_brief_title("Reply Memo", include_any=["memo"], exclude_any=["reply"]) is False


def test_docket_normalization() -> None:
    assert normalize_docket("2023-01234") == "2023-01234"
    assert normalize_docket(" 2024 - 12345 ") == "2024-12345"
    assert normalize_docket("2025-123456") == "2025-123456"
    assert normalize_docket("Matter of Smith v Jones, 2023 - 09876, Decided") == "2023-09876"

    # Rejected / None
    assert normalize_docket("2023-123") is None
    assert normalize_docket("no docket here") is None
    assert normalize_docket("") is None
    assert normalize_docket(None) is None


def test_load_docket_list_txt_and_csv(tmp_path: Path) -> None:
    txt_file = tmp_path / "dockets.txt"
    txt_file.write_text(
        "# comment line\n"
        "2023-01234\n"
        "2023 - 01234\n"
        "bad line without number\n"
        "\n"
        "Case 2024-56789 (Doe v Roe)\n",
        encoding="utf-8",
    )
    res_txt = load_docket_list(txt_file)
    assert res_txt.dockets == ["2023-01234", "2024-56789"]
    assert res_txt.rejected == [(4, "bad line without number")]

    csv_file = tmp_path / "dockets.csv"
    csv_file.write_text(
        "docket,note\n"
        "2025-00011,first\n"
        "not a docket,bad\n"
        "2025 - 00011,dup\n"
        "2025-00022,second\n",
        encoding="utf-8",
    )
    res_csv = load_docket_list(csv_file)
    assert res_csv.dockets == ["2025-00011", "2025-00022"]
    assert len(res_csv.rejected) == 1
    assert res_csv.rejected[0][0] == 3


def test_unique_target_and_logs(tmp_path: Path) -> None:
    out_dir = tmp_path / "out"
    out_dir.mkdir()
    target = unique_target(out_dir, "Brief.pdf")
    assert target == out_dir / "Brief.pdf"
    target.write_bytes(b"%PDF-1.4")

    # Existing file triggers collision: append (1) instead of returning None
    target2 = unique_target(out_dir, "Brief.pdf")
    assert target2 == out_dir / "Brief (1).pdf"
    target2.write_bytes(b"%PDF-1.4")

    # Second collision appends (2)
    target3 = unique_target(out_dir, "Brief.pdf")
    assert target3 == out_dir / "Brief (2).pdf"

    log_dir = tmp_path / "logs"
    dl_log = append_download_log(
        log_dir, "run1", "2023-01234", DOWNLOADED, files=["Brief.pdf"], note="ok"
    )
    assert dl_log.exists()
    with dl_log.open("r", encoding="utf-8") as f:
        rows = list(csv.reader(f))
    assert rows[0] == ["timestamp", "run_id", "docket", "status", "files", "note"]
    assert rows[1][2] == "2023-01234"
    assert rows[1][3] == DOWNLOADED
    assert rows[1][4] == "Brief.pdf"

    append_later_check(log_dir, "run1", "2023-01235", NO_BRIEF, note="none")
    append_later_check(log_dir, "run1", "2023-01236", COLLISION, files=["a.pdf"], note="exists")
    lc_rows = read_later_check(log_dir)
    assert len(lc_rows) == 2
    assert lc_rows[0]["status"] == NO_BRIEF
    assert lc_rows[1]["status"] == COLLISION


def test_compare_manual_to_state(tmp_path: Path) -> None:
    csv_path = tmp_path / "manual.csv"
    csv_path.write_text(
        "docket,manual_result\n"
        "2023-0001,HIT\n"
        "2023-0002,DOWNLOADED\n"
        "2023-0003,NO_BRIEF\n"
        "2023-0004,NOT_FOUND\n"
        "2023-0005,HIT\n",
        encoding="utf-8",
    )
    manual = load_manual_results_csv(csv_path)
    state = {
        "results": {
            "2023-0001": {"status": HIT},
            "2023-0002": {"status": NO_BRIEF},  # miss
            "2023-0003": {"status": HIT},       # false positive
            "2023-0004": {"status": NOT_FOUND},
            # 2023-0005 missing from state
        },
        "done": {},
    }
    report = compare_manual_to_state(manual, state)
    assert report.total_manual == 5
    assert report.compared_count == 4
    assert report.matches == 2
    assert report.agreement_pct == 50.0
    assert len(report.false_positives) == 1
    assert report.false_positives[0][0] == "2023-0003"
    assert len(report.misses) == 1
    assert report.misses[0][0] == "2023-0002"
    assert report.missing_from_state == [("2023-0005", "HIT")]
