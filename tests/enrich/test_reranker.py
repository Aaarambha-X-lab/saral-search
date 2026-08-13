"""Cross-encoder reranker.

A BI-encoder (the e5 embedder we already run) compresses a product into 384
numbers BEFORE the query exists, then compares vectors. A CROSS-encoder reads
the query and the document together in one forward pass, so attention can
compare "red" against "blue" directly.

The trade is reusability: a bi-encoder emits a vector that is precomputable and
comparable to anything; a cross-encoder emits ONE NUMBER that is meaningless
without that exact query. That is why it cannot do retrieval and must sit after
it -- 4,998 forward passes per query is ~10s, 50 is not.
"""

import math
import pathlib

import pytest

MODEL_DIR = pathlib.Path("models/ms-marco-MiniLM-L6-v2-onnx")
pytestmark = pytest.mark.skipif(
    not (MODEL_DIR / "model.onnx").exists(),
    reason="run ./ops/bin/fetch-reranker.sh first",
)


def _r():
    from csearch.enrich.reranker import CrossEncoderReranker

    return CrossEncoderReranker(MODEL_DIR)


def test_it_scores_a_query_document_pair():
    scores = _r().score("running shoes", ["Nike Air Zoom Running Shoe"])
    assert len(scores) == 1 and isinstance(scores[0], float)


def test_a_relevant_document_outscores_an_irrelevant_one():
    """The whole point. If this fails the model is not doing its job."""
    s = _r().score("running shoes", [
        "Nike Air Zoom Pegasus Mens Road Running Shoe",
        "Stainless Steel Cookware Set 10 Piece",
    ])
    assert s[0] > s[1]


def test_the_score_depends_on_the_QUERY_not_just_the_document():
    """A bi-encoder cannot do this: its document vector is fixed before the
    query exists. Here the same document must score differently for different
    queries, or we have gained nothing over what we already run."""
    r = _r()
    doc = ["Nike Air Zoom Pegasus Mens Road Running Shoe"]
    assert r.score("running shoes", doc)[0] > r.score("cookware set", doc)[0]


def test_it_discriminates_on_an_attribute_the_bi_encoder_blurs():
    """The case that motivates a cross-encoder: colour contradiction. Both
    documents are running shoes; only one is red."""
    s = _r().score("red running shoes", [
        "Nike Air Zoom Running Shoe Red Crimson",
        "Nike Air Zoom Running Shoe Blue Navy",
    ])
    assert s[0] > s[1]


def test_batching_gives_the_same_scores_as_one_at_a_time():
    """Batch size must not change relevance -- a silent batching bug would show
    up as ranking that shifts with page size."""
    r = _r()
    docs = ["Running Shoe", "Coffee Mug", "Trail Sandal", "Kayak Paddle"]
    together = r.score("running shoe", docs)
    apart = [r.score("running shoe", [d])[0] for d in docs]
    assert all(math.isclose(a, b, abs_tol=1e-3) for a, b in zip(together, apart, strict=True))


def test_an_empty_document_list_returns_an_empty_list():
    assert _r().score("anything", []) == []


def test_rerank_returns_indices_ordered_best_first():
    order = _r().rerank("running shoes", [
        "Stainless Steel Cookware Set",
        "Nike Air Zoom Running Shoe",
        "Ceramic Coffee Mug",
    ])
    assert order[0] == 1


def test_rerank_keeps_every_document_it_was_given():
    """It REORDERS. A reranker that drops documents is a filter, and would
    silently shrink a results page."""
    docs = ["a", "b", "c", "d"]
    assert sorted(_r().rerank("q", docs)) == [0, 1, 2, 3]
