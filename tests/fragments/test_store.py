import threading

import pytest
from sqlalchemy import inspect, text

from csearch.fragments.store import Fragment, FragmentStore, UnknownDomainError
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
    assert store.get("acme", "GTIN:001", "atg", Domain.CATALOG).payload["title"] == "Shoe"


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


def test_concurrent_puts_converge_on_the_highest_version(db):
    """The guard is a property of ON CONFLICT DO UPDATE ... WHERE, not of our Python.

    Postgres uses speculative insertion: the conflicting transaction blocks on the
    unique index until the first commits, then re-evaluates the WHERE clause against
    the committed row. So the higher source_version must win regardless of which
    thread's statement reaches the server first.
    """
    store = FragmentStore(db)
    for attempt in range(10):
        key = f"GTIN:conc:{attempt}"
        barrier = threading.Barrier(2)
        errors: list[Exception] = []

        def race(
            version: int, title: str, *, barrier=barrier, key=key, errors=errors
        ) -> None:
            try:
                barrier.wait(timeout=5)
                store.put(
                    Fragment(
                        tenant_id="acme", resolution_key=key, source_id="atg",
                        domain=Domain.CATALOG, payload={"title": title},
                        source_version=version,
                    )
                )
            except Exception as exc:  # noqa: BLE001
                errors.append(exc)

        threads = [
            threading.Thread(target=race, args=(100, "Stale")),
            threading.Thread(target=race, args=(200, "Fresh")),
        ]
        for t in threads:
            t.start()
        for t in threads:
            t.join(timeout=10)

        assert not errors, f"attempt {attempt} raised: {errors}"
        stored = store.get("acme", key, "atg", Domain.CATALOG)
        assert stored.source_version == 200, f"attempt {attempt} lost the update"
        assert stored.payload["title"] == "Fresh"


def test_fragments_for_record_is_deterministically_ordered(db):
    """Rebuild determinism depends on this. Insert out of order, read back sorted."""
    store = FragmentStore(db)
    for source in ("zeta", "alpha", "middle"):
        store.put(
            Fragment(
                tenant_id="acme", resolution_key="GTIN:ord", source_id=source,
                domain=Domain.CATALOG, payload={"s": source}, source_version=1,
            )
        )
    frags = store.fragments_for_record("acme", "GTIN:ord")
    assert [f.source_id for f in frags] == ["alpha", "middle", "zeta"]


def test_get_raises_unknown_domain_error_for_unrecognised_domain(db):
    with db.begin() as conn:
        conn.execute(
            text(
                "INSERT INTO fragments "
                "(tenant_id, resolution_key, source_id, domain, payload, source_version) "
                "VALUES (:tenant_id, :resolution_key, :source_id, :domain, :payload, :version)"
            ),
            {
                "tenant_id": "acme",
                "resolution_key": "GTIN:999",
                "source_id": "atg",
                "domain": "loyalty_points",
                "payload": '{"points": 10}',
                "version": 1,
            },
        )

    store = FragmentStore(db)
    with pytest.raises(UnknownDomainError, match="acme/GTIN:999/atg"):
        store.fragments_for_record("acme", "GTIN:999")
