"""Two nodes, one answer.

The claim HA makes is not "there are two boxes". It is: a query returns the same
thing from either, so a shopper cannot tell which one served them and losing one
changes nothing they see. That is what this asserts.

Skips unless CSEARCH_SOLR_URL_B names a second node, so a single-node dev machine
does not turn the suite red for an infrastructure gap. 🔴 A skipped test proves
nothing -- stand the node up with ops/bin/add-search-node.sh before trusting it.
"""

import os

import pytest

from csearch.index.solr import SolrAdapter
from csearch.model.plan import LexicalStrategy, RetrievalPlan, VectorStrategy

pytestmark = pytest.mark.live

NODE_B = os.environ.get("CSEARCH_SOLR_URL_B")
COLLECTION = os.environ.get("CSEARCH_COLLECTION", "catalog_esci_v1")

# Verified to match under all_partial on the ESCI corpus. A query that returns
# nothing compares two empty lists and proves nothing, which is why
# test_the_comparison_can_actually_fail exists.
QUERIES = ["bathroom fan", "ceiling light", "ceiling fan", "shower head",
           "bath mat"]


@pytest.fixture
def nodes(solr_url):
    if not NODE_B:
        pytest.skip("CSEARCH_SOLR_URL_B is not set; single-node environment")
    return SolrAdapter(solr_url), SolrAdapter(NODE_B)


def _hits(adapter, q, rows=20):
    plan = RetrievalPlan(
        strategies=[LexicalStrategy(fields={"title_en": 3.0}, query=q)],
        match_mode="all_partial", rows=rows)
    return [h.doc_id for h in adapter.query(plan, COLLECTION).hits]


def test_both_nodes_hold_the_same_document_count(nodes):
    a, b = nodes
    ca = a.query(RetrievalPlan(rows=0), COLLECTION).total
    cb = b.query(RetrievalPlan(rows=0), COLLECTION).total
    assert ca == cb, f"node A has {ca} documents, node B has {cb}"
    assert ca > 0, "both nodes are empty, so this comparison proves nothing"


@pytest.mark.parametrize("q", QUERIES)
def test_both_nodes_return_the_same_results_in_the_same_ORDER(nodes, q):
    """The same SET is not enough.

    Two nodes with different IDF return the same products in a different order,
    and a shopper paging through sees duplicates on page 2 and gaps on page 3 --
    a defect that only appears under a load balancer and never in a single-node
    test.
    """
    a, b = nodes
    ha, hb = _hits(a, q), _hits(b, q)
    assert ha, f"query {q!r} matched nothing on node A, so this proves nothing"
    assert ha == hb, f"ranking diverged for {q!r}\\n  A: {ha[:5]}\\n  B: {hb[:5]}"


def test_the_comparison_can_actually_fail(nodes):
    """A guard on the guard: if every query matched nothing, each assertion
    above would be comparing two empty lists and passing."""
    a, _ = nodes
    matched = [q for q in QUERIES if _hits(a, q)]
    assert len(matched) >= 3, (
        f"only {len(matched)} of {len(QUERIES)} queries matched anything"
    )


def test_the_two_nodes_are_genuinely_different_processes(nodes, solr_url):
    """Otherwise this whole file compares a node with itself and always passes."""
    _, b = nodes
    assert NODE_B.rstrip("/") != solr_url.rstrip("/")


@pytest.mark.parametrize("q", QUERIES[:2])
def test_semantic_retrieval_also_agrees(nodes, q):
    """Vectors are rebuilt per node, not copied. A hash-gated embedder that
    re-encoded differently -- or skipped -- would leave node B ranking by lexical
    alone while reporting the same document count."""
    pytest.importorskip("onnxruntime")
    import pathlib

    model_dir = pathlib.Path("models/multilingual-e5-small-onnx")
    if not (model_dir / "model.onnx").exists():
        pytest.skip("e5 model not present")

    from csearch.enrich.embedder import TextEmbedder

    vector = TextEmbedder(model_dir).embed_query(q)
    plan = RetrievalPlan(
        strategies=[VectorStrategy(field="text_vector", topk=10, vector=vector)],
        rows=10)
    a, b = nodes
    assert [h.doc_id for h in a.query(plan, COLLECTION).hits] == \
           [h.doc_id for h in b.query(plan, COLLECTION).hits]
