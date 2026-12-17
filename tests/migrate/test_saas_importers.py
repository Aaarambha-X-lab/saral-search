"""Tests for Algolia & Coveo SaaS migration importers and item-level coverage reports."""

from __future__ import annotations

import json

import pytest
from tests.evidence import spec_assertion

from csearch.migrate.algolia import AlgoliaImporter
from csearch.migrate.coveo import CoveoImporter

ALGOLIA_RULES = json.dumps(
    [
        {
            "objectID": "rule-pin-fan",
            "conditions": [{"pattern": "ceiling fan", "anchoring": "is"}],
            "consequence": {
                "promote": [{"objectID": "acme!US!B07DK4XR2J", "position": 0}],
                "hide": [{"objectID": "acme!US!B096W1Q216"}],
                "params": {"optionalFilters": ["brand:Broan<score=2.2>"]},
            },
        },
        {
            "objectID": "rule-redirect-sale",
            "conditions": [{"pattern": "clearance", "anchoring": "contains"}],
            "consequence": {"userData": {"redirect": "/deals/clearance"}},
        },
        {
            "objectID": "rule-unmapped-rewrite",
            "conditions": [{"pattern": "cheap fan", "anchoring": "is"}],
            "consequence": {
                "params": {"query": {"edits": [{"type": "remove", "delete": "cheap"}]}}
            },
        },
    ]
)

ALGOLIA_SYNONYMS = json.dumps(
    [
        {
            "objectID": "syn-equiv-1",
            "type": "synonym",
            "synonyms": ["exhaust fan", "extractor fan", "ventilation fan"],
        },
        {
            "objectID": "syn-oneway-1",
            "type": "oneWaySynonym",
            "input": "hob",
            "synonyms": ["cooktop", "range"],
        },
        {
            "objectID": "syn-altcorr-1",
            "type": "altCorrection1",
            "word": "dewalt",
            "corrections": ["de-walt"],
        },
    ]
)

COVEO_PIPELINE = json.dumps(
    {
        "statements": [
            {
                "id": "coveo-top-1",
                "feature": "top",
                "match": "is",
                "query": "bathroom fan",
                "doc_ids": ["acme!US!B07DK4XR2J"],
            },
            {
                "id": "coveo-rank-1",
                "feature": "ranking",
                "match": "contains",
                "query": "drill",
                "field": "@brand",
                "value": "DEWALT",
                "weight": 50,
            },
            {
                "id": "coveo-syn-1",
                "feature": "thesaurus",
                "kind": "expand_any",
                "terms": ["sneakers", "trainers"],
            },
            {
                "id": "coveo-redir-1",
                "feature": "redirect",
                "match": "is",
                "query": "warranty",
                "redirect_to": "/support/warranty",
            },
            {
                "id": "coveo-neg-qre",
                "feature": "ranking",
                "match": "always",
                "field": "@brand",
                "value": "LegacyCo",
                "weight": -40,
            },
        ]
    }
)


@spec_assertion(
    requirement="MIG-ALG-1",
    assertion="Algolia rules & synonyms map to Anvi models with honest unmapped coverage",
)
def test_given_algolia_exports_when_imported_then_rules_synonyms_and_coverage_are_computed():
    report = AlgoliaImporter(tenant_id="acme").load(ALGOLIA_RULES, ALGOLIA_SYNONYMS)
    assert len(report.rules) == 2
    assert len(report.synonyms) == 2
    assert len(report.unmapped) == 2
    assert report.coverage == pytest.approx(4 / 6, abs=1e-4)

    pin_rule = next(r for r in report.rules if r.rule_id == "rule-pin-fan")
    kinds = {e.kind for e in pin_rule.effects}
    assert kinds == {"pin", "bury", "boost"}

    unmapped_sources = {u.source for u in report.unmapped}
    assert unmapped_sources == {"rule-unmapped-rewrite", "syn-altcorr-1"}
    assert all(u.reason for u in report.unmapped)


@spec_assertion(
    requirement="MIG-COV-1",
    assertion="Coveo QPL featured, positive QREs, thesaurus & redirects map with unmapped report",
)
def test_given_coveo_qpl_when_imported_then_statements_map_and_negative_qre_is_flagged():
    report = CoveoImporter(tenant_id="acme").load(COVEO_PIPELINE)
    assert len(report.rules) == 3
    assert len(report.synonyms) == 1
    assert len(report.unmapped) == 1
    assert report.unmapped[0].source == "coveo-neg-qre"
    assert report.coverage == pytest.approx(4 / 5, abs=1e-4)
