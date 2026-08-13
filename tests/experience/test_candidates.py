from csearch.experience.trigger import PageTrigger, candidates


def _keys(page_type, nav_state, profile=None):
    return [
        c.key()
        for c in candidates(
            PageTrigger(page_type=page_type, nav_state=nav_state, profile=profile)
        )
    ]


def test_walk_is_deepest_first_then_up_to_default():
    assert _keys("category", ("mens", "shoes", "running")) == [
        "category:mens>shoes>running@",
        "category:mens>shoes@",
        "category:mens@",
        "category:@",
    ]


def test_profile_specific_beats_generic_at_the_same_depth():
    """This ordering is what makes A/B and personalisation the same mechanism
    (behaviour model §5.1)."""
    assert _keys("category", ("mens", "shoes"), profile="test_a") == [
        "category:mens>shoes@test_a",
        "category:mens>shoes@",
        "category:mens@test_a",
        "category:mens@",
        "category:@test_a",
        "category:@",
    ]


def test_depth_beats_profile_across_levels():
    got = _keys("category", ("mens", "shoes"), profile="test_a")
    assert got.index("category:mens>shoes@") < got.index("category:mens@test_a")


def test_default_page_always_terminates_the_walk():
    for nav in [(), ("a",), ("a", "b", "c", "d")]:
        assert _keys("search", nav)[-1] == "search:@"


def test_no_profile_produces_no_profile_candidates():
    assert all(k.endswith("@") for k in _keys("plp", ("x",)))


def test_page_type_never_varies_within_a_walk():
    assert {k.split(":")[0] for k in _keys("pdp", ("a", "b"), "seg")} == {"pdp"}


def test_candidates_are_unique():
    """A duplicate candidate would query the store twice for the same key and
    make diag misleading about what was considered."""
    keys = _keys("category", ("mens", "shoes"), "test_a")
    assert len(keys) == len(set(keys))
