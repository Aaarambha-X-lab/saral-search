"""Suggestions obey every rule search obeys.

A suggester that queries the index its own way is a second retrieval path with
its own bugs. The three that matter:

  tenant isolation      trap #8 was two tenants sharing a site_id
  entitlements          applied during retrieval, never after
  exclude_from_search   FOUND MISSING FROM SEARCH ITSELF on 2026-08-16, so this
                        is not a theoretical boundary
"""

import pytest

from csearch.index.solr import SolrAdapter
from csearch.model.document import (
    CPD,
    Content,
    Eligibility,
    Identity,
    Merchandising,
    Scope,
)
from csearch.model.enums import RecordType
from csearch.query.suggest import Suggester

pytestmark = pytest.mark.live

COLLECTION = "catalog_test_v1"


def product(tenant: str, sku: str, title: str, excluded: bool = False,
            tokens: list[str] | None = None) -> CPD:
    return CPD(
        identity=Identity(record_type=RecordType.SIMPLE, product_id=sku, sku=sku),
        scope=Scope(tenant_id=tenant, site_id="US", catalog_id="master",
                    locale="en-US"),
        content=Content(title={"en-US": title}, brand="Acme"),
        merchandising=Merchandising(exclude_from_search=excluded),
        eligibility=Eligibility(entitlement_tokens=tokens or ["public"]),
    )


@pytest.fixture
def suggester(solr_url):
    adapter = SolrAdapter(solr_url)
    try:
        adapter.build_projection(COLLECTION, "catalog")
    except Exception:
        pass
    adapter.upsert([
        product("sug_a", "SA1", "Zephyr Bathroom Fan"),
        product("sug_a", "SA2", "Zephyr Secret Prototype", excluded=True),
        product("sug_a", "SA3", "Zephyr Trade Only", tokens=["trade"]),
        product("sug_b", "SB1", "Zephyr Rival Product"),
    ], COLLECTION)
    adapter.commit(COLLECTION)
    yield Suggester(adapter, COLLECTION)
    for t in ("sug_a", "sug_b"):
        adapter.delete_by_query(COLLECTION, f"tenant_id:{t}")


def _titles(results) -> list[str]:
    return [r.text for r in results]


def test_a_prefix_returns_a_matching_product(suggester):
    out = suggester.suggest("zephyr bath", tenant_id="sug_a",
                            entitlement_tokens=["public"])
    assert any("Bathroom Fan" in t for t in _titles(out)), _titles(out)


def test_an_excluded_product_never_appears(suggester):
    """THE discriminator. 'Secret Prototype' is in the index and matches the
    prefix; a suggester with its own query path would offer it."""
    out = suggester.suggest("zephyr", tenant_id="sug_a",
                            entitlement_tokens=["public"])
    assert not any("Secret Prototype" in t for t in _titles(out)), (
        "an excluded product was suggested -- the exclusion applies to search "
        "and not to autocomplete, which is the same leak through a second door"
    )


def test_a_product_the_caller_is_not_entitled_to_never_appears(suggester):
    out = suggester.suggest("zephyr", tenant_id="sug_a",
                            entitlement_tokens=["public"])
    assert not any("Trade Only" in t for t in _titles(out))


def test_an_entitled_caller_DOES_see_it(suggester):
    """The guard on the guard: without this, the previous test would pass on a
    suggester that returns nothing at all."""
    out = suggester.suggest("zephyr", tenant_id="sug_a",
                            entitlement_tokens=["public", "trade"])
    assert any("Trade Only" in t for t in _titles(out))


def test_another_tenants_product_never_appears(suggester):
    out = suggester.suggest("zephyr", tenant_id="sug_a",
                            entitlement_tokens=["public"])
    assert not any("Rival Product" in t for t in _titles(out))


def test_an_empty_prefix_returns_nothing_rather_than_the_catalogue(suggester):
    assert suggester.suggest("", tenant_id="sug_a",
                             entitlement_tokens=["public"]) == []


def test_a_single_character_is_refused(suggester):
    assert suggester.suggest("z", tenant_id="sug_a",
                             entitlement_tokens=["public"]) == []


def test_results_are_capped(suggester):
    out = suggester.suggest("zephyr", tenant_id="sug_a",
                            entitlement_tokens=["public"], limit=1)
    assert len(out) <= 1


def test_every_suggestion_carries_the_doc_id_that_produced_it(suggester):
    """Without it a storefront cannot navigate straight to the product, which is
    the reason for suggesting products rather than terms."""
    out = suggester.suggest("zephyr", tenant_id="sug_a",
                            entitlement_tokens=["public"])
    assert out and all(s.doc_id for s in out)
