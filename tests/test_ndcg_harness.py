import math

import pytest
from tools.eval_ndcg import dcg, ndcg_at_k


def test_dcg_of_an_empty_ranking_is_zero():
    assert dcg([]) == 0.0


def test_dcg_discounts_by_log2_of_rank():
    """A gain at rank 2 is worth 1/log2(3) of its face value."""
    assert math.isclose(dcg([0.0, 3.0]), 3.0 / math.log2(3))


def test_perfect_ranking_scores_one():
    assert math.isclose(ndcg_at_k({"a": 3, "b": 2, "c": 1}, ["a", "b", "c"], 10), 1.0)


def test_reversed_ranking_scores_less_than_one():
    assert ndcg_at_k({"a": 3, "b": 2, "c": 1}, ["c", "b", "a"], 10) < 1.0


def test_no_judged_document_retrieved_scores_zero():
    assert ndcg_at_k({"a": 3}, ["x", "y"], 10) == 0.0


def test_k_truncates_the_ranking():
    """A relevant document at rank 11 must not count towards nDCG@10."""
    ranking = ["x"] * 10 + ["a"]
    assert ndcg_at_k({"a": 3}, ranking, 10) == 0.0


def test_unjudged_documents_count_as_zero_gain_not_as_missing():
    assert 0.0 < ndcg_at_k({"a": 3}, ["x", "a"], 10) < 1.0


def test_empty_judgements_raise_rather_than_return_a_meaningless_one():
    with pytest.raises(ValueError):
        ndcg_at_k({}, ["a"], 10)
