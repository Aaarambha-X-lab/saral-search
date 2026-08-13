import pytest
from pydantic import ValidationError

from csearch.experience.trigger import PageTrigger


def test_trigger_carries_three_dimensions():
    t = PageTrigger(page_type="category", nav_state=("mens", "shoes"), profile="test_a")
    assert t.depth == 2


def test_default_trigger_has_depth_zero():
    assert PageTrigger(page_type="search").depth == 0


def test_nav_state_is_a_tuple_so_a_trigger_is_hashable():
    """Triggers are dict keys and set members during resolution. A list would
    make them unhashable and the walk would fail at runtime, not at author time."""
    assert hash(PageTrigger(page_type="category", nav_state=("mens",))) is not None


def test_page_type_is_constrained():
    with pytest.raises(ValidationError):
        PageTrigger(page_type="not_a_surface")


def test_key_is_stable_and_readable():
    """The key goes into diag and into the database. It must be human-readable,
    because a merchandiser reads it when asking why a page rendered."""
    t = PageTrigger(page_type="category", nav_state=("mens", "shoes"), profile="test_a")
    assert t.key() == "category:mens>shoes@test_a"
    assert PageTrigger(page_type="search").key() == "search:@"
