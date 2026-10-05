import math

from csearch.nav.dne import DNEEngine, calculate_entropy


def test_entropy_zero_for_single_or_empty_values():
    assert calculate_entropy({}) == 0.0
    assert calculate_entropy({"only_one": 50}) == 0.0
    assert calculate_entropy({"zero": 0, "also_zero": 0}) == 0.0


def test_entropy_maximum_for_uniform_split():
    # 50/50 split -> log2(2) = 1.0
    h_even = calculate_entropy({"red": 50, "blue": 50})
    assert math.isclose(h_even, 1.0, abs_tol=1e-3)

    # 4-way even split -> log2(4) = 2.0
    h_4way = calculate_entropy({"a": 25, "b": 25, "c": 25, "d": 25})
    assert math.isclose(h_4way, 2.0, abs_tol=1e-3)


def test_entropy_lower_for_skewed_split():
    h_even = calculate_entropy({"red": 50, "blue": 50})
    h_skewed = calculate_entropy({"red": 99, "blue": 1})
    assert h_even > h_skewed > 0.0


def test_dne_ranks_high_information_gain_dimensions_first_for_cold_queries():
    engine = DNEEngine()
    facets = {
        "material": {"wool": 99, "silk": 1},   # skewed: low entropy
        "size": {"S": 25, "M": 25, "L": 25, "XL": 25}, # 4-way even: highest entropy (2.0)
        "color": {"red": 50, "blue": 50},      # 2-way even: medium entropy (1.0)
    }

    ranked = engine.rank_dimensions(facets, query="sneakers")
    # size (2.0) -> color (1.0) -> material (~0.08)
    assert ranked == ["size", "color", "material"]


def test_dne_merchandiser_pinned_dimensions_strictly_win():
    engine = DNEEngine()
    facets = {
        "material": {"wool": 99, "silk": 1},   # skewed
        "size": {"S": 25, "M": 25, "L": 25, "XL": 25}, # high entropy
    }

    # Merchandiser pinned 'material'
    ranked = engine.rank_dimensions(facets, query="shoes", pinned_dimensions=["material"])
    assert ranked[0] == "material"
    assert ranked[1] == "size"


def test_dne_click_graph_affinity_prioritizes_dimension():
    # User query has historical high CTR for 'color' even if 'size' has higher theoretical entropy
    affinity_map = {
        "nike running shoes": {"color": 0.85, "size": 0.10}
    }
    engine = DNEEngine(affinity_map=affinity_map)
    facets = {
        "size": {"S": 25, "M": 25, "L": 25, "XL": 25}, # entropy 2.0
        "color": {"red": 50, "blue": 50},                  # entropy 1.0, but affinity 0.85
    }

    ranked = engine.rank_dimensions(facets, query="nike running shoes")
    assert ranked[0] == "color"
    assert ranked[1] == "size"


def test_dne_tie_breaker_is_deterministic_alphabetical():
    engine = DNEEngine()
    # Identical entropy and counts
    facets = {
        "zebra_facet": {"yes": 50, "no": 50},
        "alpha_facet": {"yes": 50, "no": 50},
    }

    ranked = engine.rank_dimensions(facets)
    assert ranked == ["alpha_facet", "zebra_facet"]
