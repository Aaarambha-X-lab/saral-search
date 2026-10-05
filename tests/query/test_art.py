from csearch.query.art import ARTEngine, compute_bayesian_ctr


def test_bayesian_ctr_smooths_low_impression_spikes():
    # 1 click on 1 impression (100% raw) with prior (alpha=5, beta=100) -> 6/101 = 0.0594
    ctr_small = compute_bayesian_ctr(clicks=1, impressions=1)
    # 500 clicks on 1000 impressions (50% raw) -> 505/1100 = 0.459
    ctr_large = compute_bayesian_ctr(clicks=500, impressions=1000)

    assert ctr_large > ctr_small
    assert 0.0 < ctr_small < 0.10
    assert 0.40 < ctr_large < 0.50


def test_art_engine_returns_boosts_for_matching_query():
    rules = {
        "running shoes": [
            ("acme!US!shoe_1", 2.5),
            ("acme!US!shoe_2", 1.8),
        ]
    }
    art = ARTEngine(rules=rules)
    boosts = art.get_boosts("Running Shoes")

    assert len(boosts) == 2
    assert boosts[0].field == "doc_id"
    assert boosts[0].value == "acme!US!shoe_1"
    assert boosts[0].factor == 2.5
    assert boosts[1].value == "acme!US!shoe_2"
    assert boosts[1].factor == 1.8


def test_art_engine_caps_maximum_boost_factor():
    rules = {"jacket": [("acme!US!item_99", 10.0)]}
    art = ARTEngine(rules=rules, max_boost=3.0)
    boosts = art.get_boosts("jacket")

    assert boosts[0].factor == 3.0


def test_art_engine_strictly_respects_pinned_products_exclusion():
    rules = {
        "shoes": [
            ("acme!US!pinned_item", 2.9),
            ("acme!US!normal_item", 1.5),
        ]
    }
    art = ARTEngine(rules=rules)
    # Merchandiser pinned 'acme!US!pinned_item'
    boosts = art.get_boosts("shoes", exclude_doc_ids={"acme!US!pinned_item"})

    assert len(boosts) == 1
    assert boosts[0].value == "acme!US!normal_item"


def test_art_engine_returns_empty_on_cold_query():
    art = ARTEngine(rules={"shoes": [("doc_1", 1.5)]})
    assert art.get_boosts("unknown cold query") == []
