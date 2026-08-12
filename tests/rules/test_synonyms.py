import pytest
from pydantic import ValidationError

from csearch.rules.model import SynonymSet
from csearch.rules.synonyms import expand_query


def _equiv(*terms: str) -> SynonymSet:
    return SynonymSet(set_id="s", tenant_id="acme", terms=list(terms))


def test_a_synonym_set_needs_at_least_two_terms():
    """A one-term 'synonym' expands to itself and only costs query time."""
    with pytest.raises(ValidationError):
        SynonymSet(set_id="s", tenant_id="acme", terms=["shoe"])


def test_one_way_requires_a_source():
    with pytest.raises(ValidationError):
        SynonymSet(set_id="s", tenant_id="acme", terms=["a", "b"], expansion="one_way")


def test_equivalent_expansion_is_symmetric():
    sets = [_equiv("sneakers", "trainers", "shoes")]
    # alphabetical, not declaration order -- see the determinism test below
    assert expand_query("trainers", sets) == "(shoes OR sneakers OR trainers)"


def test_expansion_leaves_unrelated_terms_alone():
    sets = [_equiv("sneakers", "trainers")]
    assert expand_query("red trainers", sets) == "red (sneakers OR trainers)"


def test_a_query_with_no_synonyms_is_returned_unchanged():
    assert expand_query("leather chair", [_equiv("sneakers", "trainers")]) == "leather chair"


def test_one_way_expands_the_source_but_not_the_target():
    """'sale' should find clearance items; searching 'clearance' should NOT
    suddenly return everything tagged sale."""
    one_way = SynonymSet(
        set_id="s", tenant_id="acme", source="sale", terms=["clearance"], expansion="one_way"
    )
    assert expand_query("sale", [one_way]) == "(clearance OR sale)"
    assert expand_query("clearance", [one_way]) == "clearance"


def test_multi_word_source_is_matched_as_a_phrase():
    sets = [SynonymSet(set_id="s", tenant_id="acme", terms=["running shoe", "sneaker"])]
    assert expand_query("running shoe", sets) == '("running shoe" OR sneaker)'


def test_multi_word_expansion_is_quoted_so_it_stays_a_phrase():
    """Unquoted, 'running shoe' would become two loose terms and mm would then
    count them separately -- quietly changing what MatchAll means."""
    sets = [SynonymSet(set_id="s", tenant_id="acme", terms=["sneaker", "running shoe"])]
    assert '"running shoe"' in expand_query("sneaker", sets)


def test_disabled_sets_are_ignored():
    s = _equiv("sneakers", "trainers")
    s.enabled = False
    assert expand_query("trainers", [s]) == "trainers"


def test_expansion_is_deterministic_across_calls():
    """Terms come back sorted, so the same query never produces two different
    strings -- otherwise Solr's query cache would miss on every request."""
    sets = [_equiv("zeta", "alpha", "mid")]
    assert expand_query("mid", sets) == expand_query("mid", sets)
    assert expand_query("mid", sets) == "(alpha OR mid OR zeta)"


def test_overlapping_sets_do_not_expand_recursively():
    """a->b and b->c must not turn a query for 'a' into a, b and c. Chained
    expansion is how a synonym file quietly matches the entire catalogue."""
    sets = [_equiv("a", "b"), _equiv("b", "c")]
    out = expand_query("a", sets)
    assert out == "(a OR b)"


# --- explicit operators: the unit tests above all passed while the feature
# --- returned ZERO results through the real pipeline. See test_expansion_live.

def test_require_all_emits_explicit_required_operators():
    """MEASURED against Solr: `(shoe OR sneakers)` with mm=100% returns 0,
    because edismax applies mm to the OR'd clauses and demands both. The same
    query as `+(shoe OR sneakers)` returns 2 whatever mm says.

    So when every term is required, expansion must emit explicit `+` and let mm
    become irrelevant. Without this, turning on a synonym silently returns
    nothing under the DEFAULT match mode.
    """
    sets = [_equiv("sneakers", "shoe")]
    assert expand_query("sneakers", sets, require_all=True) == "+(shoe OR sneakers)"


def test_require_all_marks_unexpanded_terms_as_required_too():
    """+running +(shoe OR sneakers) -- measured: 2 hits, and `+running +(sandal)`
    still correctly returns 0, so MatchAll semantics survive."""
    sets = [_equiv("sneakers", "shoe")]
    assert (
        expand_query("running sneakers", sets, require_all=True)
        == "+running +(shoe OR sneakers)"
    )


def test_require_all_is_off_by_default():
    sets = [_equiv("sneakers", "shoe")]
    assert expand_query("sneakers", sets) == "(shoe OR sneakers)"


def test_an_unexpanded_query_is_untouched_even_when_requiring_all():
    """No expansion means no reason to rewrite the query at all."""
    assert expand_query("leather chair", [_equiv("a", "b")], require_all=True) == (
        "leather chair"
    )
