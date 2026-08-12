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


def test_plan_defaults_to_lexical_only_fusion():
    plan = RetrievalPlan(strategies=[LexicalStrategy(fields={"title_en": 1.0}, query="x")])
    assert plan.fusion.mode == "weighted"
    assert plan.rerank is None
