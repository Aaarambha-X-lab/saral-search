"""Did-You-Mean.

Deliberately built on the INDEX's own vocabulary rather than a dictionary: a
catalogue is full of brand names and model codes that no dictionary contains,
and a speller that "corrects" Asics to Basics is worse than no speller.
"""

import pytest

from csearch.query.spell import Vocabulary, suggest


@pytest.fixture()
def vocab() -> Vocabulary:
    # NOTE: "shoes" is deliberately MORE frequent than "shoe". Both are one edit
    # from "shoez", and "shoe" would win on alphabetical order -- so expecting
    # "shoes" is what proves frequency, not alphabet, breaks the tie.
    return Vocabulary.from_terms(
        {"running": 40, "shoes": 35, "shoe": 30, "sandal": 8, "headphones": 12, "asics": 5}
    )


def test_an_exact_term_is_never_corrected(vocab):
    assert suggest("running", vocab) is None


def test_a_single_character_typo_is_corrected(vocab):
    assert suggest("runing", vocab) == "running"


def test_a_transposition_is_corrected(vocab):
    assert suggest("shoe", vocab) is None
    assert suggest("hsoe", vocab) == "shoe"


def test_the_more_frequent_term_wins_a_tie(vocab):
    """'shoe' and 'shoes' are both one edit from 'shoez'. Frequency breaks the
    tie, because the popular spelling is the likelier intent."""
    assert suggest("shoez", vocab) == "shoes"


def test_a_distant_word_is_not_corrected(vocab):
    """Correcting anything to something is how a speller destroys trust."""
    assert suggest("xylophone", vocab) is None


def test_a_short_word_gets_a_tighter_edit_budget(vocab):
    """At distance 2, 'cat' is one hop from half the dictionary. Short words
    must be treated more strictly or the suggestions become nonsense."""
    assert suggest("abc", vocab) is None


def test_a_rare_index_term_is_still_a_valid_target(vocab):
    """Brand names are rare by nature. 'asics' appears 5 times and must still
    be reachable -- this is why the vocabulary comes from the index."""
    assert suggest("asicss", vocab) == "asics"


def test_a_rare_term_is_not_corrected_to_a_common_one(vocab):
    """'asics' is in the index. A frequency-only speller would rewrite it to a
    popular term and silently lose the brand."""
    assert suggest("asics", vocab) is None


def test_multi_word_queries_correct_only_the_wrong_token(vocab):
    from csearch.query.spell import suggest_query

    assert suggest_query("runing shoe", vocab) == "running shoe"


def test_a_query_with_nothing_to_fix_returns_none(vocab):
    from csearch.query.spell import suggest_query

    assert suggest_query("running shoe", vocab) is None
