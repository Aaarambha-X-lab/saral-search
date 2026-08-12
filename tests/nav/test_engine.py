from csearch.nav.engine import NavigationEngine
from csearch.nav.model import PrecedenceRule


def test_a_single_value_dimension_is_implicitly_selected():
    """Every document is Nike, so 'brand' is a click that changes nothing."""
    refs = NavigationEngine().refine({"brand_exact": {"Nike": 5}}, total=5)
    assert refs[0].implicitly_selected is True


def test_a_multi_value_dimension_is_not_implicitly_selected():
    refs = NavigationEngine().refine({"brand_exact": {"Nike": 3, "Asics": 2}}, total=5)
    assert refs[0].implicitly_selected is False


def test_a_value_matching_every_document_is_implicit_even_beside_others():
    """A value with count == total cannot narrow, whatever else is listed."""
    facets = {"availability_s": {"in_stock": 5}, "brand_exact": {"Nike": 3, "Asics": 2}}
    refs = {r.dimension: r for r in NavigationEngine().refine(facets, total=5)}
    assert refs["availability_s"].implicitly_selected is True
    assert refs["brand_exact"].implicitly_selected is False


def test_values_are_ranked_by_count_descending():
    """Dynamic refinement ranking: the most useful narrowing goes first."""
    refs = NavigationEngine().refine({"brand_exact": {"Asics": 1, "Nike": 9, "Puma": 5}}, total=15)
    assert [v.value for v in refs[0].values] == ["Nike", "Puma", "Asics"]


def test_equal_counts_fall_back_to_alphabetical_for_stability():
    """Two values with the same count must not swap order between requests."""
    refs = NavigationEngine().refine({"brand_exact": {"Zeta": 3, "Alpha": 3}}, total=6)
    assert [v.value for v in refs[0].values] == ["Alpha", "Zeta"]


def test_zero_count_values_are_dropped():
    """A refinement leading to no results is a dead end."""
    refs = NavigationEngine().refine({"brand_exact": {"Nike": 3, "Gone": 0}}, total=3)
    assert [v.value for v in refs[0].values] == ["Nike"]


def test_a_gated_dimension_is_hidden_until_its_trigger_is_selected():
    engine = NavigationEngine(
        precedence=[PrecedenceRule(when_selected="primary_category", reveal="size_exact")]
    )
    facets = {"size_exact": {"9": 2, "10": 1}, "brand_exact": {"Nike": 3}}
    shown = [r.dimension for r in engine.refine(facets, total=3, selected=[])]
    assert "size_exact" not in shown
    assert "brand_exact" in shown


def test_a_gated_dimension_appears_once_its_trigger_is_selected():
    engine = NavigationEngine(
        precedence=[PrecedenceRule(when_selected="primary_category", reveal="size_exact")]
    )
    shown = [
        r.dimension
        for r in engine.refine({"size_exact": {"9": 2, "10": 1}}, total=3,
                               selected=["primary_category"])
    ]
    assert "size_exact" in shown


def test_an_ungated_dimension_is_always_shown():
    engine = NavigationEngine(
        precedence=[PrecedenceRule(when_selected="primary_category", reveal="size_exact")]
    )
    refs = engine.refine({"brand_exact": {"Nike": 3}}, total=3, selected=[])
    assert [r.dimension for r in refs] == ["brand_exact"]


def test_dimensions_come_back_in_a_stable_order():
    refs = NavigationEngine().refine({"z_dim": {"a": 1}, "a_dim": {"b": 1}}, total=2)
    assert [r.dimension for r in refs] == ["a_dim", "z_dim"]
