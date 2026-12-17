"""Tests for Phase 4 backlog closures: Rule audit rollback, ART trainer & A/B spec wiring."""

from __future__ import annotations

import pytest
from tests.evidence import spec_assertion

from csearch.audit.log import PostgresAuditLog
from csearch.audit.model import Actor
from csearch.query.art import ARTEngine, train_art_boost_map
from csearch.query.experiment_engine import parse_experiment_spec
from csearch.rules.model import Condition, Effect, Rule
from csearch.rules.store import RuleStore


@spec_assertion(
    requirement="ART-TRAIN-1",
    assertion="Bayesian ART trainer promotes high-CTR docs and respects min_impressions & pins",
)
def test_given_click_aggregates_when_art_trained_then_smoothed_boosts_are_capped_and_pin_safe():
    aggregates = [
        {"query_norm": "ceiling fan", "doc_id": "acme!US!D1", "impressions": 40, "clicks": 16},
        {"query_norm": "ceiling fan", "doc_id": "acme!US!D2", "impressions": 2, "clicks": 2},
        {"query_norm": "ceiling fan", "doc_id": "acme!US!D3", "impressions": 50, "clicks": 1},
    ]
    trained = train_art_boost_map(aggregates, min_impressions=5, max_boost=2.8)
    assert "ceiling fan" in trained
    docs = dict(trained["ceiling fan"])
    assert "acme!US!D1" in docs
    assert docs["acme!US!D1"] > 1.5
    # D2 rejected by min_impressions=5; D3 below prior lift
    assert "acme!US!D2" not in docs
    assert "acme!US!D3" not in docs

    engine = ARTEngine(rules=trained)
    # Pin sovereignty: pinned doc_id excluded from ART boost mutation
    assert engine.get_boosts("ceiling fan", exclude_doc_ids={"acme!US!D1"}) == []


@spec_assertion(
    requirement="AB-SPEC-1",
    assertion="Experiment spec parser validates 100% traffic sum and rejects malformed arms",
)
def test_given_experiment_spec_string_when_parsed_then_arms_and_salt_validate_strictly():
    exp_id, arms, salt = parse_experiment_spec("hybrid_v1:default=50,treatment=50:s1")
    assert exp_id == "hybrid_v1"
    assert arms == [("default", 50), ("treatment", 50)]
    assert salt == "s1"

    with pytest.raises(ValueError, match="sum to 100"):
        parse_experiment_spec("bad:default=40,treatment=40")


@pytest.mark.live
@spec_assertion(
    requirement="R29-ROLLBACK",
    assertion="RuleStore.rollback restores the previous audited snapshot atomically",
)
def test_given_modified_rule_when_rolled_back_then_previous_revision_is_restored_and_audited(db):
    audit = PostgresAuditLog(db)
    store = RuleStore(db, audit=audit)
    actor = Actor.workbench("merchandiser_jane")

    v1 = Rule(
        rule_id="summer-fan-pin",
        tenant_id="acme",
        priority=10,
        conditions=[Condition(kind="query_contains", value="fan")],
        effects=[Effect(kind="pin", doc_ids=["acme!US!B07DK4XR2J"])],
    )
    store.put(v1, actor=actor)

    v2 = Rule(
        rule_id="summer-fan-pin",
        tenant_id="acme",
        priority=95,
        conditions=[Condition(kind="query_contains", value="fan")],
        effects=[Effect(kind="pin", doc_ids=["acme!US!WRONG_SKU"])],
    )
    store.put(v2, actor=actor)
    assert store.get("acme", "summer-fan-pin").priority == 95

    restored = store.rollback("acme", "summer-fan-pin", actor=actor)
    assert restored.priority == 10
    assert restored.effects[0].doc_ids == ["acme!US!B07DK4XR2J"]

    trail = audit.history("acme", object_type="rule", object_id="summer-fan-pin")
    assert trail[0].note == "rollback"
