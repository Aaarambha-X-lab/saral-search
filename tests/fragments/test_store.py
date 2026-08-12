import pytest
from sqlalchemy import inspect

from csearch.fragments.store import Fragment, FragmentStore
from csearch.model.enums import Domain

pytestmark = pytest.mark.live


def test_fragments_table_has_composite_primary_key(db):
    insp = inspect(db)
    pk = insp.get_pk_constraint("fragments")
    assert pk["constrained_columns"] == [
        "tenant_id", "resolution_key", "source_id", "domain",
    ]


def test_fragments_table_has_expected_columns(db):
    insp = inspect(db)
    cols = {c["name"] for c in insp.get_columns("fragments")}
    assert {
        "tenant_id", "resolution_key", "source_id", "domain",
        "payload", "source_version", "content_hash", "received_at",
    } <= cols


def _frag(version: int, title: str) -> Fragment:
    return Fragment(
        tenant_id="acme",
        resolution_key="GTIN:001",
        source_id="atg",
        domain=Domain.CATALOG,
        payload={"title": title},
        source_version=version,
    )


def test_put_stores_a_fragment(db):
    store = FragmentStore(db)
    assert store.put(_frag(100, "Shoe")) is True
    got = store.get("acme", "GTIN:001", "atg", Domain.CATALOG)
    assert got.payload["title"] == "Shoe"


def test_newer_version_overwrites(db):
    store = FragmentStore(db)
    store.put(_frag(100, "Shoe"))
    assert store.put(_frag(200, "Trail Shoe")) is True
    assert store.get("acme", "GTIN:001", "atg", Domain.CATALOG).payload["title"] == "Trail Shoe"


def test_older_version_is_rejected(db):
    """Out-of-order delivery must not resurrect stale data."""
    store = FragmentStore(db)
    store.put(_frag(200, "Trail Shoe"))
    assert store.put(_frag(100, "Shoe")) is False
    assert store.get("acme", "GTIN:001", "atg", Domain.CATALOG).payload["title"] == "Trail Shoe"


def test_equal_version_is_rejected(db):
    store = FragmentStore(db)
    store.put(_frag(100, "Shoe"))
    assert store.put(_frag(100, "Shoe Again")) is False


def test_get_returns_none_when_absent(db):
    store = FragmentStore(db)
    assert store.get("acme", "NOPE", "atg", Domain.CATALOG) is None


def test_fragments_for_record_returns_all_domains(db):
    store = FragmentStore(db)
    store.put(_frag(1, "Shoe"))
    store.put(
        Fragment(
            tenant_id="acme", resolution_key="GTIN:001", source_id="erp",
            domain=Domain.PRICE, payload={"list_price": 99.0}, source_version=1,
        )
    )
    frags = store.fragments_for_record("acme", "GTIN:001")
    assert {f.domain for f in frags} == {Domain.CATALOG, Domain.PRICE}
