"""The tree builder is pure, so it is tested without Django or a database."""

from datetime import UTC, datetime

from csearch.experience.model import Page, PageStatus
from csearch.experience.trigger import PageTrigger
from csearch.workbench.tree import build_tree, filter_tree, flatten, search_tree


def _page(nav, page_type="category", **over):
    base = dict(
        tenant_id="acme",
        site_id="US",
        status=PageStatus.ACTIVE,
        zones={},
        trigger=PageTrigger(
            page_type=page_type, nav_state=nav, profile=over.pop("profile", None)
        ),
    )
    base.update(over)
    return Page(**base)


def _paths(nodes):
    return [n.path for n in flatten(nodes)]


def test_ancestors_are_synthesised_so_a_deep_page_is_not_an_orphan():
    nodes = build_tree([_page(("mens", "shoes", "running"))], "category")
    assert _paths(nodes) == [("mens",), ("mens", "shoes"), ("mens", "shoes", "running")]
    assert [n.configured for n in flatten(nodes)] == [False, False, True]


def test_an_unconfigured_node_names_the_ancestor_it_inherits_from():
    nodes = build_tree([_page(("mens",)), _page(("mens", "shoes", "running"))], "category")
    by_path = {n.path: n for n in flatten(nodes)}
    assert by_path[("mens", "shoes")].inherits_from == ("mens",)
    assert by_path[("mens",)].inherits_from is None


def test_inheritance_skips_past_unconfigured_ancestors():
    """The nearest CONFIGURED ancestor, not merely the parent -- otherwise the
    tree would claim a node inherits from something that has no page."""
    nodes = build_tree([_page(("mens",)), _page(("mens", "a", "b", "c"))], "category")
    by_path = {n.path: n for n in flatten(nodes)}
    assert by_path[("mens", "a", "b")].inherits_from == ("mens",)


def test_widget_count_sums_across_zones():
    page = _page(
        ("mens",),
        zones={
            "main": [
                {"type": "banner", "headline": "a"},
                {"type": "rich_text", "html": "b"},
            ],
            "rail": [{"type": "banner", "headline": "c"}],
        },
    )
    assert flatten(build_tree([page], "category"))[0].widget_count == 3


def test_profile_variants_are_counted_on_the_node_not_shown_as_siblings():
    """mens@test_a is the SAME navigation path as mens, seen by a different
    segment. A sibling row would imply a second path that does not exist."""
    nodes = build_tree([_page(("mens",)), _page(("mens",), profile="test_a")], "category")
    flat = flatten(nodes)
    assert len(flat) == 1
    assert flat[0].variant_count == 1
    assert flat[0].configured


def test_a_segment_only_page_still_creates_its_node():
    """Otherwise a page that exists would be invisible in the screen whose job
    is to list every configured page."""
    nodes = build_tree([_page(("mens",), profile="test_a")], "category")
    assert _paths(nodes) == [("mens",)]
    assert flatten(nodes)[0].variant_count == 1


def test_other_page_types_are_excluded():
    """A search page and a category page at the same nav_state are different
    pages; merging them would hide one."""
    assert build_tree([_page(("mens",), page_type="search")], "category") == []


def test_never_published_is_draft_and_configured():
    nodes = build_tree([_page(("mens",), status=PageStatus.DRAFT)], "category")
    node = flatten(nodes)[0]
    assert node.never_published
    # A synthesised ancestor is not a draft -- it is not a page at all.
    parent = flatten(build_tree([_page(("a", "b"), status=PageStatus.DRAFT)], "category"))[0]
    assert not parent.never_published


def test_scheduled_is_flagged_from_either_bound():
    end = _page(("mens",), end_time=datetime(2026, 12, 31, tzinfo=UTC))
    assert flatten(build_tree([end], "category"))[0].scheduled
    assert not flatten(build_tree([_page(("womens",))], "category"))[0].scheduled


def test_children_and_roots_are_ordered_so_two_requests_never_disagree():
    nodes = build_tree(
        [_page(("mens", "shoes")), _page(("mens", "belts")), _page(("kids",))], "category"
    )
    assert [n.path for n in nodes] == [("kids",), ("mens",)]
    assert [c.path for c in nodes[1].children] == [("mens", "belts"), ("mens", "shoes")]


def test_filter_configured_keeps_unconfigured_ANCESTORS_of_a_match():
    """Dropping an unconfigured ancestor would orphan everything beneath it."""
    nodes = build_tree([_page(("mens", "shoes", "running"))], "category")
    assert _paths(filter_tree(nodes, "configured")) == [
        ("mens",),
        ("mens", "shoes"),
        ("mens", "shoes", "running"),
    ]


def test_filter_drafts_hides_a_live_page():
    nodes = build_tree(
        [_page(("mens",)), _page(("kids",), status=PageStatus.DRAFT)], "category"
    )
    assert _paths(filter_tree(nodes, "drafts")) == [("kids",)]


def test_filter_all_returns_everything_untouched():
    nodes = build_tree([_page(("mens", "shoes"))], "category")
    assert _paths(filter_tree(nodes, "all")) == _paths(nodes)


def test_filter_does_not_mutate_the_tree_it_was_given():
    """It returns clones. A filter that pruned in place would leave the caller's
    tree wrong for any later use in the same request."""
    nodes = build_tree([_page(("mens",)), _page(("kids",), status=PageStatus.DRAFT)], "category")
    filter_tree(nodes, "drafts")
    assert _paths(nodes) == [("kids",), ("mens",)]


def test_search_keeps_matches_and_their_ancestors():
    nodes = build_tree(
        [_page(("mens", "shoes", "running")), _page(("kids", "hats"))], "category"
    )
    assert _paths(search_tree(nodes, "running")) == [
        ("mens",),
        ("mens", "shoes"),
        ("mens", "shoes", "running"),
    ]


def test_search_matches_across_the_separator():
    nodes = build_tree([_page(("mens", "shoes"))], "category")
    assert _paths(search_tree(nodes, "mens>sh")) == [("mens",), ("mens", "shoes")]


def test_search_with_an_empty_term_is_a_no_op():
    nodes = build_tree([_page(("mens",))], "category")
    assert _paths(search_tree(nodes, "  ")) == [("mens",)]
