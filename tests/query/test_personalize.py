from csearch.query.personalize import PersonalizationEngine


def test_personalization_empty_context():
    engine = PersonalizationEngine()
    assert engine.get_session_boosts(None) == []
    assert engine.get_session_boosts({}) == []


def test_personalization_boosts_recent_categories_and_brands():
    engine = PersonalizationEngine(category_boost=1.3, brand_boost=1.2)
    context = {
        "recent_categories": ["mens>shoes", "sports"],
        "recent_brands": ["Nike"],
    }
    boosts = engine.get_session_boosts(context)

    assert len(boosts) == 3
    # Categories
    assert boosts[0].field == "primary_category"
    assert boosts[0].value == "mens>shoes"
    assert boosts[0].factor == 1.3
    assert boosts[1].field == "primary_category"
    assert boosts[1].value == "sports"
    assert boosts[1].factor == 1.3

    # Brands
    assert boosts[2].field == "brand_exact"
    assert boosts[2].value == "Nike"
    assert boosts[2].factor == 1.2


def test_personalization_caps_number_of_boosts():
    engine = PersonalizationEngine(max_boosts_per_type=2)
    context = {"recent_categories": ["c1", "c2", "c3", "c4"]}
    boosts = engine.get_session_boosts(context)

    assert len(boosts) == 2
    assert [b.value for b in boosts] == ["c1", "c2"]
