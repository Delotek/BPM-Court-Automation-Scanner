"""Skeleton test for the BPM Job Aid rules engine.

Before any detector logic exists, assert the public interface exists and behaves
predictably: ``load_rules()`` returns a non-empty dict of section-tagged rule
IDs, and a fresh ``RuleEngine`` evaluates to the default record shape with
``decision == "REVIEW"`` until a rule fires.
"""

from __future__ import annotations


def test_load_rules_returns_section_tagged_rule_ids():
    from bpm_court_autoscan.include_exclude_process.rules_engine import load_rules

    rules = load_rules()
    assert isinstance(rules, dict)
    assert rules, "rules engine must define at least one rule ID"
    rule_map = rules.get("rules", rules)
    assert isinstance(rule_map, list) or isinstance(rule_map, dict)
    rule_ids = (
        [r.get("id") for r in rule_map if isinstance(r, dict)]
        if isinstance(rule_map, list)
        else list(rule_map.keys())
    )
    assert rule_ids, "rules config must define rule IDs"
    for rule_id in rule_ids:
        assert rule_id, "rule ID must not be empty"
        assert "_" in rule_id, f"rule ID missing section tag: {rule_id}"


def test_rule_engine_default_record_is_review():
    from bpm_court_autoscan.include_exclude_process.rules_engine import RuleEngine

    engine = RuleEngine({})
    record = engine.evaluate()
    assert isinstance(record, dict)
    assert record["decision"] == "REVIEW"
    assert record["rules"] == []
    assert record["sticky_notes"] == []
    assert record["page_deletions"] == []
    assert record["redactions"] == []
    assert record["rename_suffix"] is None


def test_rule_engine_uses_rules_from_load_rules():
    from bpm_court_autoscan.include_exclude_process.rules_engine import (
        RuleEngine,
        load_rules,
    )

    engine = RuleEngine(load_rules())
    record = engine.evaluate({"page1_text": ""})
    # Empty PDF has no court / no docket → cannot be proven INCLUDE yet.
    assert record["decision"] in ("REVIEW", "EXCLUDE")
    assert isinstance(record["rules"], list)


def test_rule_engine_rejects_missing_ctx_keys_gracefully():  # noqa: ARG001
    from bpm_court_autoscan.include_exclude_process.rules_engine import RuleEngine

    engine = RuleEngine({})
    # evaluate must never raise on an empty / partial context.
    record = engine.evaluate({})
    assert isinstance(record, dict)
