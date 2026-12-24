"""BPM Job Aid v2.20.2025 — Auto-Process rules engine.

Pure module: imports only the standard library and PyYAML at module level
(CLAUDE.md rule 10). pymupdf / pypdf are imported lazily inside the detector
functions that need them (Tasks 3, 5, 6, 7, 10).

Every rule carries a section-tagged ID (§1–§12) from the Job Aid rule spec,
defined in ``config/bpm_rules.yaml``. ``RuleEngine.evaluate(ctx)`` returns a
structured record::

    {
        "decision": "INCLUDE" | "EXCLUDE" | "REVIEW",
        "rules": [...fired rule IDs...],
        "sticky_notes": [...strings for PDF annotations / UI...],
        "page_deletions": [...1-based page numbers...],
        "redactions": [...redaction targets...],
        "rename_suffix": str | None,
    }

Decisions compose strictly: EXCLUDE beats REVIEW beats INCLUDE. Section-5
exceptions (X5_*) intentionally override §4 EXCLUDE decisions.

Context keys consumed by ``evaluate`` (all optional — evaluate never raises on
missing keys):

    page1_text          str   visible text of page 1
    page1_text_blocks   list  pymupdf block dicts (rect + text) — body vs stamp
    page_texts          list  per-page text (pypdf) — appendix / TOC / quality
    filename            str   original file name
    jurisdiction        str   detected court jurisdiction (ny/oh/in/hawaii/ga/me/...)
    docket / court / parties / title / date   from Stage [2/5] audit
    existing_decision   str   decision already reached by an earlier grouping pass
"""

from __future__ import annotations

import yaml
from pathlib import Path
from typing import Any

# Default config location mirrors court_registry.py: project root /config/.
_CONFIG_PATH = (
    Path(__file__).resolve().parent.parent.parent / "config" / "bpm_rules.yaml"
)

# Strict decision composition order: EXCLUDE beats REVIEW beats INCLUDE.
_DECISION_RANK = {"EXCLUDE": 3, "REVIEW": 2, "INCLUDE": 1, None: 0}

# Default decision when no rule fires (Job Aid: ambiguous items go to REVIEW).
_DEFAULT_DECISION = "REVIEW"


def load_rules(config_path: str | Path | None = None) -> dict[str, Any]:
    """Load rule definitions from ``config/bpm_rules.yaml``.

    Returns the raw YAML mapping (has ``version``, ``allowed_courts``,
    ``default_decision``, ``rules``). Raises ``FileNotFoundError`` when the
    config file is missing — the caller decides whether to degrade.
    """
    path = Path(config_path) if config_path is not None else _CONFIG_PATH
    with path.open("r", encoding="utf-8") as handle:
        data = yaml.safe_load(handle) or {}
    if not isinstance(data, dict):
        raise ValueError(f"rules config is not a mapping: {path}")
    return data


def _decision_rank(decision: str | None) -> int:
    return _DECISION_RANK.get(decision, 0)


def _strict_decision(current: str | None, candidate: str) -> str:
    """Return the stricter of two decisions."""
    if _decision_rank(candidate) > _decision_rank(current or _DEFAULT_DECISION):
        return candidate
    return current or _DEFAULT_DECISION


class RuleEngine:
    """Evaluate Job Aid rules against one PDF's context."""

    def __init__(self, rules: dict[str, Any], *, ctx: dict[str, Any] | None = None) -> None:
        self.rules = rules or {}
        self.ctx = dict(ctx or {})

    # -- detector registration ------------------------------------------------
    # Detectors are plain callables: ``detector(ctx) -> list[dict]`` where each
    # dict has ``id``, ``decision``, ``reason``, and optional
    # ``sticky_note`` / ``page_deletions`` / ``redactions`` / ``rename_suffix``.
    # Tasks 2–8 register detectors here.

    def evaluate(self, ctx: dict[str, Any] | None = None) -> dict[str, Any]:
        """Run every registered detector against *ctx* and compose one record."""
        merged_ctx = dict(self.ctx)
        merged_ctx.update(ctx or {})

        decision: str | None = None
        fired: list[str] = []
        sticky_notes: list[str] = []
        page_deletions: list[int] = []
        redactions: list[dict[str, Any]] = []
        rename_suffix: str | None = None

        # No detectors registered yet (skeleton). Tasks 2–8 add them here.
        _detectors: list[Any] = []

        for detector in _detectors:
            try:
                hits = detector(merged_ctx) or []
            except Exception:  # noqa: BLE001 — one bad detector never kills a run
                hits = []
            for hit in hits:
                hit_id = str(hit.get("id", ""))
                hit_decision = str(hit.get("decision", _DEFAULT_DECISION))
                decision = _strict_decision(decision, hit_decision)
                fired.append(hit_id)
                if hit.get("sticky_note"):
                    sticky_notes.append(str(hit["sticky_note"]))
                if hit.get("page_deletions"):
                    page_deletions.extend(int(p) for p in hit["page_deletions"])
                if hit.get("redactions"):
                    redactions.extend(hit["redactions"])
                if hit.get("rename_suffix") and rename_suffix is None:
                    rename_suffix = str(hit["rename_suffix"])

        if decision is None:
            decision = self.rules.get("default_decision", _DEFAULT_DECISION)

        # De-duplicate fired rule IDs while preserving order.
        seen: set[str] = set()
        fired = [rid for rid in fired if not (rid in seen or seen.add(rid))]
        page_deletions = sorted(set(page_deletions))

        return {
            "decision": decision,
            "rules": fired,
            "sticky_notes": sticky_notes,
            "page_deletions": page_deletions,
            "redactions": redactions,
            "rename_suffix": rename_suffix,
        }


__all__ = [
    "RuleEngine",
    "load_rules",
    "_strict_decision",
    "_DEFAULT_DECISION",
]
