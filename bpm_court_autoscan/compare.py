"""Pure accuracy comparison between manual results CSV and month scan state."""

from __future__ import annotations

import csv
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from bpm_court_autoscan.docket_list import normalize_docket
from bpm_court_autoscan.store import DOWNLOADED, HIT, NO_BRIEF, NOT_FOUND

POSITIVE_STATUSES = {HIT, DOWNLOADED}
NEGATIVE_STATUSES = {NO_BRIEF, NOT_FOUND}
VALID_MANUAL_STATUSES = POSITIVE_STATUSES | NEGATIVE_STATUSES


@dataclass
class AccuracyReport:
    """Comparison summary between manual results and automated scan state."""

    total_manual: int = 0
    compared_count: int = 0
    matches: int = 0
    agreement_pct: float = 0.0
    false_positives: list[tuple[str, str, str]] = field(default_factory=list)
    misses: list[tuple[str, str, str]] = field(default_factory=list)
    missing_from_state: list[tuple[str, str]] = field(default_factory=list)
    invalid_rows: list[str] = field(default_factory=list)


def _is_positive(status: str) -> bool:
    return status.strip().upper() in POSITIVE_STATUSES


def compare_manual_to_state(
    manual_rows: list[tuple[str, str]],
    state: dict[str, Any],
) -> AccuracyReport:
    """Compare (docket, manual_result) pairs against month state results."""
    report = AccuracyReport()
    results = state.get("results", {})
    done_map = state.get("done", {})

    for raw_docket, raw_status in manual_rows:
        docket = normalize_docket(raw_docket)
        manual_status = (raw_status or "").strip().upper()
        if not docket or manual_status not in VALID_MANUAL_STATUSES:
            report.invalid_rows.append(f"{raw_docket!r},{raw_status!r}")
            continue

        report.total_manual += 1
        state_entry = results.get(docket)
        if state_entry is None:
            report.missing_from_state.append((docket, manual_status))
            continue

        report.compared_count += 1
        auto_status = str(state_entry.get("status", "")).upper()
        if auto_status == HIT and done_map.get(docket):
            auto_display = DOWNLOADED
        else:
            auto_display = auto_status

        manual_pos = _is_positive(manual_status)
        auto_pos = _is_positive(auto_status)

        if manual_pos == auto_pos:
            report.matches += 1
        elif auto_pos and not manual_pos:
            report.false_positives.append((docket, manual_status, auto_display))
        else:
            report.misses.append((docket, manual_status, auto_display))

    if report.compared_count > 0:
        report.agreement_pct = round((report.matches / report.compared_count) * 100.0, 2)
    else:
        report.agreement_pct = 0.0

    return report


def load_manual_results_csv(csv_path: Path | str) -> list[tuple[str, str]]:
    """Load (docket, manual_result) rows from a CSV file."""
    path = Path(csv_path)
    rows: list[tuple[str, str]] = []
    with path.open("r", encoding="utf-8-sig", newline="") as handle:
        reader = csv.reader(handle)
        for idx, row in enumerate(reader):
            if not row or len(row) < 2:
                continue
            col0 = row[0].strip()
            col1 = row[1].strip()
            if idx == 0 and col0.lower() in {"docket", "case", "case_number"}:
                continue
            rows.append((col0, col1))
    return rows
