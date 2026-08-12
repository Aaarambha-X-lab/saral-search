from csearch.model.plan import Facet, Filter, LexicalStrategy, RetrievalPlan, VectorStrategy


def test_plan_carries_no_engine_syntax():
    """The engine boundary: strategies and weights, never Solr query strings."""
    plan = RetrievalPlan(
        strategies=[
            LexicalStrategy(fields={"title_en": 3.0, "brand_text": 1.5}, query="running shoe"),
            VectorStrategy(field="text_vector", topk=100, weight=0.4, vector=[0.1, 0.2]),
        ],
        filters=[Filter(field="site_id", eq="US")],
        facets=[Facet(field="category_paths", type="hierarchical", prefix="1/")],
        collapse="rollup_key",
    )
    serialized = plan.model_dump_json()
    assert "{!" not in serialized       # no Solr local params
    assert "fq=" not in serialized      # no Solr parameter names
    assert plan.strategies[0].type == "lexical"
    assert plan.strategies[1].type == "vector"


def test_filter_supports_any_for_entitlement_tokens():
    f = Filter(field="entitlement_tokens", any=["public", "segA"])
    assert f.any == ["public", "segA"]
    assert f.eq is None


def test_plan_defaults_to_lexical_only_rrf_fusion():
    """The default fusion mode is RRF, CHANGED from weighted on 2026-08-12.

    Weighted adds raw scores from two branches on incomparable scales -- lexical
    scores are unbounded, cosine is 0-1 -- so the branch with the larger scale
    dominates, and that scale moves with the corpus. RRF ranks instead of
    scoring and is immune. This is a mechanism argument: the judged set scores
    both at 0.899 and cannot separate them (spec 3.7.1).
    """
    plan = RetrievalPlan(strategies=[LexicalStrategy(fields={"title_en": 1.0}, query="x")])
    assert plan.fusion.mode == "rrf"
    assert plan.rerank is None


def test_plan_defaults_to_match_all():
    from csearch.model.plan import RetrievalPlan

    assert RetrievalPlan().match_mode == "all"


def test_plan_accepts_every_endeca_match_mode():
    from csearch.model.plan import RetrievalPlan

    for mode in ("all", "any", "partial", "all_partial"):
        assert RetrievalPlan(match_mode=mode).match_mode == mode


def test_plan_rejects_an_unknown_match_mode():
    import pytest
    from pydantic import ValidationError

    from csearch.model.plan import RetrievalPlan

    with pytest.raises(ValidationError):
        RetrievalPlan(match_mode="fuzzy")


def test_sort_clause_defaults_to_descending():
    from csearch.model.plan import SortClause

    assert SortClause(module="static", field="rating_bayes_f").direction == "desc"


def test_sort_stack_is_ordered_and_defaults_empty():
    from csearch.model.plan import RetrievalPlan, SortClause

    assert RetrievalPlan().sort_stack == []
    plan = RetrievalPlan(
        sort_stack=[
            SortClause(module="exact"),
            SortClause(module="static", field="rating_bayes_f"),
        ]
    )
    assert [c.module for c in plan.sort_stack] == ["exact", "static"]


def test_static_module_requires_a_field():
    import pytest
    from pydantic import ValidationError

    from csearch.model.plan import SortClause

    with pytest.raises(ValidationError):
        SortClause(module="static")


def test_plan_carries_merchandising_intent():
    from csearch.model.plan import Boost, RetrievalPlan

    plan = RetrievalPlan(
        elevate_ids=["acme!US!S1"],
        exclude_ids=["acme!US!S9"],
        boosts=[Boost(field="brand_exact", value="Nike", factor=2.0)],
    )
    assert plan.elevate_ids == ["acme!US!S1"]
    assert plan.exclude_ids == ["acme!US!S9"]
    assert plan.boosts[0].factor == 2.0


def test_merchandising_intent_defaults_to_empty():
    from csearch.model.plan import RetrievalPlan

    plan = RetrievalPlan()
    assert plan.elevate_ids == [] and plan.exclude_ids == [] and plan.boosts == []
