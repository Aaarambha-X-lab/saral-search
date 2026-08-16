import pytest

from csearch.index.solr import SolrAdapter
from csearch.model.document import CPD, Content, Identity, Price, Scope
from csearch.model.enums import RecordType
from csearch.model.plan import (
    Facet,
    Filter,
    LexicalStrategy,
    RetrievalPlan,
    VectorStrategy,
)

pytestmark = pytest.mark.live

COLLECTION = "catalog_test_v1"


def _doc(sku: str, title: str, brand: str = "Nike") -> CPD:
    return CPD(
        identity=Identity(record_type=RecordType.SIMPLE, product_id=sku, sku=sku),
        scope=Scope(tenant_id="acme", site_id="US", catalog_id="master", locale="en-US"),
        content=Content(title={"en-US": title}, brand=brand),
        prices=[Price(price_group="default", currency="USD", list_price=100.0)],
    )


@pytest.fixture()
def adapter(solr_url):
    a = SolrAdapter(solr_url)
    a.delete_by_query(COLLECTION, "*:*")
    yield a
    a.delete_by_query(COLLECTION, "*:*")


def test_upsert_then_query_returns_the_document(adapter):
    adapter.upsert([_doc("S1", "Running Shoe")], COLLECTION)
    adapter.commit(COLLECTION)
    plan = RetrievalPlan(
        strategies=[LexicalStrategy(fields={"title_en": 3.0}, query="running")]
    )
    rs = adapter.query(plan, COLLECTION)
    assert rs.total == 1
    assert rs.hits[0].doc_id == "acme!US!S1"


def test_filter_narrows_results(adapter):
    adapter.upsert([_doc("S1", "Running Shoe"), _doc("S2", "Trail Shoe", "Asics")], COLLECTION)
    adapter.commit(COLLECTION)
    plan = RetrievalPlan(
        strategies=[LexicalStrategy(fields={"title_en": 1.0}, query="shoe")],
        filters=[Filter(field="brand_exact", eq="Asics")],
    )
    assert adapter.query(plan, COLLECTION).total == 1


def test_entitlement_filter_uses_any(adapter):
    d = _doc("S3", "Restricted Item")
    d.eligibility.entitlement_tokens = ["segA"]
    adapter.upsert([_doc("S1", "Public Shoe"), d], COLLECTION)
    adapter.commit(COLLECTION)
    plan = RetrievalPlan(
        strategies=[LexicalStrategy(fields={"title_en": 1.0}, query="*")],
        filters=[Filter(field="entitlement_tokens", any=["public"])],
    )
    rs = adapter.query(plan, COLLECTION)
    assert all(h.doc_id != "acme!US!S3" for h in rs.hits)


def test_facets_are_returned(adapter):
    adapter.upsert([_doc("S1", "Running Shoe"), _doc("S2", "Trail Shoe", "Asics")], COLLECTION)
    adapter.commit(COLLECTION)
    plan = RetrievalPlan(
        strategies=[LexicalStrategy(fields={"title_en": 1.0}, query="shoe")],
        facets=[Facet(field="brand_exact", type="terms")],
    )
    rs = adapter.query(plan, COLLECTION)
    assert set(rs.facets["brand_exact"]) == {"Nike", "Asics"}


def test_query_carries_a_full_size_vector(adapter):
    """A real embedding must survive the wire.

    REGRESSION: the adapter used to GET /select, so the vector rode in the URL
    as `rqq`. Measured against this Solr: a real e5-small query vector produces
    a 8,934-8,974 char URL, over Jetty's 8192-byte requestHeaderSize (which
    covers the request line AND every header). Every such query returned
    414 URI Too Long. The suite stayed green anyway because the only test that
    built a VectorStrategy used vector=[0.1, 0.2] -- two dimensions fit in a
    URL, and two dimensions are not the path production runs.

    This test asserts nothing about ranking. It asserts the request is
    deliverable at all.

    The fixture's SERIALISED SIZE is the point, not its dimension. Measured:
      [0.05] * 384                    -> 2,733 char URL -> HTTP 200 (proves nothing)
      [i / 384 * 0.1 ...]             -> 7,962 char URL -> HTTP 200 (proves nothing)
      [((-1) ** i) * (i+1) / 3847 ..] -> 8,940 char URL -> HTTP 414 (matches real)
    Real embedding components are ~20 chars each and about half are negative;
    a rounded or same-sign fixture is 25% shorter and sails under the limit.
    The length assertion below exists so this can never silently stop
    reproducing -- if the model's dimension changes, keep the URL over 8192.
    """
    vector = [((-1) ** i) * (i + 1) / 3847.0 for i in range(384)]
    assert len(str(vector)) > 8300, (
        "fixture serialises too small to exceed Jetty's 8192-byte limit; "
        "it would pass against the broken GET and prove nothing"
    )

    adapter.upsert([_doc("S1", "Running Shoe")], COLLECTION)
    adapter.commit(COLLECTION)
    plan = RetrievalPlan(
        strategies=[
            LexicalStrategy(fields={"title_en": 1.0}, query="shoe"),
            VectorStrategy(field="text_vector", topk=10, vector=vector),
        ]
    )
    rs = adapter.query(plan, COLLECTION)  # must not raise 414
    assert rs.total == 1


def test_delete_removes_the_document(adapter):
    adapter.upsert([_doc("S1", "Running Shoe")], COLLECTION)
    adapter.commit(COLLECTION)
    adapter.delete(["acme!US!S1"], COLLECTION)
    adapter.commit(COLLECTION)
    plan = RetrievalPlan(
        strategies=[LexicalStrategy(fields={"title_en": 1.0}, query="running")]
    )
    assert adapter.query(plan, COLLECTION).total == 0


def test_blue_green_alias_swap(adapter):
    """Zero-downtime reindex: build v2, verify, repoint alias, drop v1.

    NOTE: Solr refuses DELETE on a collection that is still referenced by an
    alias ("Collection : X is part of aliases: [...], remove or modify the
    aliases before removing this collection" — HTTP 400, confirmed live).
    So the alias must be removed via adapter.delete_alias() before the final
    drop_collection, and a try/finally guarantees no stray alias or
    catalog_bg_v* collection survives a failed run.
    """
    alias = "catalog_bg_test"
    v1, v2 = "catalog_bg_v1", "catalog_bg_v2"

    try:
        adapter.delete_alias(alias)
    except Exception:
        pass
    for c in (v1, v2):
        try:
            adapter.drop_collection(c)
        except Exception:
            pass

    try:
        adapter.build_projection(v1, "catalog")
        adapter.upsert([_doc("OLD", "Old Shoe")], v1)
        adapter.commit(v1)
        adapter.swap_alias(alias, v1)

        plan = RetrievalPlan(strategies=[LexicalStrategy(fields={"title_en": 1.0}, query="shoe")])
        assert adapter.query(plan, alias).hits[0].doc_id == "acme!US!OLD"

        adapter.build_projection(v2, "catalog")
        adapter.upsert([_doc("NEW", "New Shoe")], v2)
        adapter.commit(v2)
        adapter.swap_alias(alias, v2)

        assert adapter.query(plan, alias).hits[0].doc_id == "acme!US!NEW"

        adapter.drop_collection(v1)
        assert adapter.query(plan, alias).total == 1

        adapter.delete_alias(alias)
        adapter.drop_collection(v2)
    finally:
        try:
            adapter.delete_alias(alias)
        except Exception:
            pass
        for c in (v1, v2):
            try:
                adapter.drop_collection(c)
            except Exception:
                pass


def test_match_all_and_match_any_disagree_on_the_same_query(adapter):
    """The ONE query where the two modes must give different answers.

    No document contains both "running" and "sandal", so:
      all -> 0 hits   (every term required)
      any -> 2 hits   (one term is enough)

    A weaker fixture hides the bug. "running shoe" against these two documents
    returns S1 under BOTH modes, because "Trail Sandal" shares no term with the
    query at all -- so it passes whether or not `mm` is sent, and proves nothing.
    """
    adapter.upsert([_doc("S1", "Running Shoe"), _doc("S2", "Trail Sandal")], COLLECTION)
    adapter.commit(COLLECTION)

    def total(mode: str) -> int:
        return adapter.query(
            RetrievalPlan(
                strategies=[
                    LexicalStrategy(fields={"title_en": 1.0}, query="running sandal")
                ],
                match_mode=mode,
            ),
            COLLECTION,
        ).total

    assert total("all") == 0, "MatchAll returned a document missing one of the terms"
    assert total("any") == 2, "MatchAny failed to return single-term matches"


def test_match_partial_needs_all_but_one_term(adapter):
    """Endeca MatchPartial -> mm=2<-1: with 2+ terms, one may be missing."""
    adapter.upsert([_doc("S1", "Running Shoe"), _doc("S2", "Trail Sandal")], COLLECTION)
    adapter.commit(COLLECTION)
    plan = RetrievalPlan(
        strategies=[
            LexicalStrategy(fields={"title_en": 1.0}, query="running shoe sandal")
        ],
        match_mode="partial",
    )
    assert adapter.query(plan, COLLECTION).total == 1


def test_match_mode_is_not_sent_without_a_lexical_strategy(adapter):
    """mm is an edismax parameter. Sending it on a pure *:* query is noise."""
    plan = RetrievalPlan(match_mode="any")
    assert adapter._params_for(plan).get("mm") is None


def test_sort_stack_becomes_a_comma_joined_sort(adapter):
    from csearch.model.plan import SortClause

    plan = RetrievalPlan(
        strategies=[LexicalStrategy(fields={"title_en": 1.0}, query="shoe")],
        sort_stack=[
            SortClause(module="exact"),
            SortClause(module="static", field="rating_bayes_f"),
            SortClause(module="score"),
        ],
    )
    # The uniqueKey is appended as a final tie-break. Without it Lucene orders
    # equal-scoring documents by internal docid, which depends on the order they
    # were INDEXED -- so two nodes each rebuilt from Postgres rank identically
    # scored products differently. Measured across two live nodes 2026-08-16.
    assert adapter._params_for(plan)["sort"] == (
        "exact_match_i desc,rating_bayes_f desc,score desc,id asc"
    )


def test_a_plan_with_no_sort_stack_still_gets_a_deterministic_tie_break(adapter):
    """The case that actually diverged between nodes: an ordinary relevance
    query, where Solr's default `score desc` leaves ties to internal docid."""
    plan = RetrievalPlan(
        strategies=[LexicalStrategy(fields={"title_en": 1.0}, query="shoe")])
    assert adapter._params_for(plan)["sort"] == "score desc,id asc"


def test_a_kNN_rerank_gets_NO_sort(adapter):
    """Solr keeps the rerank and silently DISCARDS the sort, so adding a
    tie-break there would buy nothing and hide the conflict that
    SortRerankConflictError exists to surface."""
    plan = RetrievalPlan(
        strategies=[
            LexicalStrategy(fields={"title_en": 1.0}, query="shoe"),
            VectorStrategy(field="text_vector", topk=10, vector=[0.1] * 384),
        ])
    assert "sort" not in adapter._params_for(plan)


def test_sort_stack_actually_reorders_results(adapter):
    """Ranking is measured, not asserted -- so assert on real Solr order."""
    from csearch.model.plan import SortClause

    low = _doc("S1", "Running Shoe")
    high = _doc("S2", "Running Shoe Pro")
    # NOTE: the model field is `rating_bayesian`; the Solr field is
    # `rating_bayes_f`. Verified in mapping.py:70-71 -- they are NOT the same name.
    low.signals.rating_bayesian = 1.0
    high.signals.rating_bayesian = 5.0
    adapter.upsert([low, high], COLLECTION)
    adapter.commit(COLLECTION)

    plan = RetrievalPlan(
        strategies=[LexicalStrategy(fields={"title_en": 1.0}, query="running")],
        sort_stack=[SortClause(module="static", field="rating_bayes_f")],
    )
    assert [h.doc_id for h in adapter.query(plan, COLLECTION).hits] == [
        "acme!US!S2",
        "acme!US!S1",
    ]


def test_sort_stack_with_a_vector_is_refused_not_silently_dropped(adapter):
    """Solr lets rq={!rerank} win and DISCARDS sort, with no error.

    Measured in spec 3.5: sort=views asc alone -> A,C,B; with rerank -> B,C,A.
    A caller asking for both has a bug, and the only safe answer until
    application-layer fusion lands (Phase 2) is to refuse.
    """
    from csearch.index.solr import SortRerankConflictError
    from csearch.model.plan import SortClause

    plan = RetrievalPlan(
        strategies=[
            LexicalStrategy(fields={"title_en": 1.0}, query="shoe"),
            VectorStrategy(field="text_vector", topk=10, vector=[0.1] * 384),
        ],
        sort_stack=[SortClause(module="static", field="rating_bayes_f")],
    )
    with pytest.raises(SortRerankConflictError):
        adapter._params_for(plan)


def test_pin_lifts_a_document_to_the_top(adapter):
    """The Phase 2 exit criterion, at the adapter level."""
    from csearch.model.plan import SortClause

    adapter.upsert(
        [_doc("S1", "Running Shoe"), _doc("S2", "Running Shoe Pro")], COLLECTION
    )
    adapter.commit(COLLECTION)

    plan = RetrievalPlan(
        strategies=[LexicalStrategy(fields={"title_en": 1.0}, query="running")],
        elevate_ids=["acme!US!S2"],
    )
    assert adapter.query(plan, COLLECTION).hits[0].doc_id == "acme!US!S2"

    # and it must survive an explicit sort, which is what forceElevation buys
    plan = plan.model_copy(
        update={"sort_stack": [SortClause(module="static", field="rating_bayes_f")]}
    )
    assert adapter.query(plan, COLLECTION).hits[0].doc_id == "acme!US!S2"


def test_bury_removes_a_document(adapter):
    adapter.upsert(
        [_doc("S1", "Running Shoe"), _doc("S2", "Running Shoe Pro")], COLLECTION
    )
    adapter.commit(COLLECTION)
    plan = RetrievalPlan(
        strategies=[LexicalStrategy(fields={"title_en": 1.0}, query="running")],
        exclude_ids=["acme!US!S2"],
    )
    ids = [h.doc_id for h in adapter.query(plan, COLLECTION).hits]
    assert ids == ["acme!US!S1"]


def test_boost_becomes_a_multiplicative_boost_param(adapter):
    from csearch.model.plan import Boost

    plan = RetrievalPlan(
        strategies=[LexicalStrategy(fields={"title_en": 1.0}, query="shoe")],
        boosts=[Boost(field="brand_exact", value="Nike", factor=2.0)],
    )
    assert adapter._params_for(plan)["boost"] == 'if(query({!v="brand_exact:Nike"}),2.0,1)'


def test_terms_returns_the_indexed_vocabulary(adapter):
    """The speller must learn from the index, not a dictionary. A catalogue is
    full of brand names no dictionary has."""
    adapter.upsert([_doc("S1", "Running Shoe"), _doc("S2", "Running Sandal")], COLLECTION)
    adapter.commit(COLLECTION)
    terms = adapter.terms("title_en", COLLECTION)
    assert terms.get("running") == 2
    assert terms.get("shoe") == 1
    assert "sandal" in terms


def test_a_vector_only_plan_makes_knn_the_MAIN_query(adapter):
    """A kNN RERANKER only reorders the first reRankDocs of whatever q returned.
    With no lexical query that q is `*:*`, so it reorders an arbitrary slice of
    the index and calls the result semantic search.

    MEASURED on a 4,998-product corpus, query "bathroom fan":
      as reranker   -> "The Skyrim Library", "sword frog belt", "pocket knife"
      as main query -> three bathroom fans
    Vector-only nDCG@10 was 0.009 against human judgements. It hid completely on
    a 40-product corpus, because 40 < reRankDocs=50 meant `*:*` returned
    everything and the rerank happened to order the whole index correctly.
    """
    plan = RetrievalPlan(
        strategies=[VectorStrategy(field="text_vector", topk=10, vector=[0.1] * 384)]
    )
    params = adapter._params_for(plan)
    assert params["q"].startswith("{!knn f=text_vector topK=10}")
    assert "rq" not in params, "a reranker with no base query reranks noise"


def test_a_hybrid_plan_still_uses_the_vector_as_a_reranker(adapter):
    """With a lexical query there IS a meaningful match set to rerank, and the
    lexical branch must keep defining the facet domain."""
    plan = RetrievalPlan(
        strategies=[
            LexicalStrategy(fields={"title_en": 1.0}, query="shoe"),
            VectorStrategy(field="text_vector", topk=10, vector=[0.1] * 384),
        ]
    )
    params = adapter._params_for(plan)
    assert params["q"] == "shoe"
    assert params["rq"].startswith("{!rerank")
