"""Pure docket normalization and manual CSV/TXT list loading."""

from __future__ import annotations

import csv
import re
from dataclasses import dataclass, field
from pathlib import Path

DOCKET_PATTERN = re.compile(r"(\d{4})\s*-\s*(\d{4,6})")


@dataclass
class DocketLoadResult:
    """Normalized dockets and rejected lines from a manual docket file."""

    dockets: list[str] = field(default_factory=list)
    rejected: list[tuple[int, str]] = field(default_factory=list)


def normalize_docket(raw: str | None) -> str | None:
    """Extract and normalize a docket number (YYYY-NNNN..) from text, or return None."""
    if raw is None or not isinstance(raw, str):
        return None
    text = raw.strip()
    if not text:
        return None
    match = DOCKET_PATTERN.search(text)
    if not match:
        return None
    year, number = match.group(1), match.group(2)
    return f"{year}-{number}"


def load_docket_list(path: Path | str) -> DocketLoadResult:
    """Load and normalize dockets from a plain TXT or CSV file."""
    file_path = Path(path)
    result = DocketLoadResult()
    seen: set[str] = set()

    suffix = file_path.suffix.lower()
    if suffix == ".csv":
        with file_path.open("r", encoding="utf-8-sig", newline="") as handle:
            reader = csv.reader(handle)
            for row_idx, row in enumerate(reader, start=1):
                if not row:
                    continue
                joined = " ".join(cell.strip() for cell in row if cell is not None).strip()
                if not joined:
                    continue
                first_cell = (row[0] or "").strip()
                if row_idx == 1 and first_cell.lower() in {
                    "docket",
                    "dockets",
                    "case",
                    "case #",
                    "case_number",
                    "docket_number",
                } and normalize_docket(joined) is None:
                    continue
                docket = normalize_docket(first_cell) or normalize_docket(joined)
                if docket is None:
                    result.rejected.append((row_idx, joined))
                elif docket not in seen:
                    seen.add(docket)
                    result.dockets.append(docket)
        return result

    with file_path.open("r", encoding="utf-8-sig") as handle:
        for line_idx, raw_line in enumerate(handle, start=1):
            stripped = raw_line.strip()
            if not stripped or stripped.startswith("#"):
                continue
            docket = normalize_docket(stripped)
            if docket is None:
                result.rejected.append((line_idx, stripped))
            elif docket not in seen:
                seen.add(docket)
                result.dockets.append(docket)
    return result
