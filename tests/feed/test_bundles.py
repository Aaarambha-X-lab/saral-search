"""Which bundles a component belongs to. Postgres, because Lane C is
dependency-driven and the dependencies outlive any process."""

import pytest

from csearch.feed.bundles import BundleDependencyStore


@pytest.fixture
def bundles(db):
    return BundleDependencyStore(db)


def test_a_component_with_no_bundles_returns_empty(bundles):
    assert bundles.bundles_for("acme", "comp-1") == []


def test_a_dependency_round_trips(bundles):
    bundles.link("acme", "comp-1", "bundle-1")
    assert bundles.bundles_for("acme", "comp-1") == ["bundle-1"]


def test_a_component_can_belong_to_several_bundles(bundles):
    bundles.link("acme", "comp-1", "bundle-2")
    bundles.link("acme", "comp-1", "bundle-1")
    assert bundles.bundles_for("acme", "comp-1") == ["bundle-1", "bundle-2"]


def test_linking_twice_does_not_duplicate(bundles):
    bundles.link("acme", "comp-1", "bundle-1")
    bundles.link("acme", "comp-1", "bundle-1")
    assert bundles.bundles_for("acme", "comp-1") == ["bundle-1"]


def test_dependencies_are_scoped_per_tenant(bundles):
    bundles.link("acme", "comp-1", "bundle-1")
    assert bundles.bundles_for("globex", "comp-1") == []
