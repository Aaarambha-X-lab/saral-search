"""Impression capture at the composition root, gated by the `signals` capability.

The privacy gate and the training substrate meet here. A tenant who has not
bought `signals` -- or whose DPIA has not been acknowledged -- must produce no
impression rows at all. A tenant who has must produce exactly one row per
search, with the per-document features intact.

⚠️ Fixture note: `client` is tenant `acme`, which the api conftest DOES
provision with `signals` plus a DPIA acknowledgement. `unprovisioned_client` is
a tenant with no capability rows at all -- that is the one that shows the gate
withholding rather than granting.
"""

import pytest
from sqlalchemy import func, select

from csearch.events.impressions import query_impressions

pytestmark = pytest.mark.live


def _rows(engine, tenant_id: str) -> int:
    with engine.connect() as conn:
        return conn.execute(
            select(func.count())
            .select_from(query_impressions)
            .where(query_impressions.c.tenant_id == tenant_id)
        ).scalar_one()


def _search(cl, **over):
    body = {"q": "ceiling fan", "rows": 5}
    body.update(over)
    resp = cl.post("/search", json=body)
    assert resp.status_code == 200, resp.text
    return resp.json()


# ── the gate ──────────────────────────────────────────────────────────────────


def test_NO_impression_is_written_when_signals_is_off(unprovisioned_client, services):
    """The default, and the one that must never regress. A tenant who has not
    bought behavioural capture must leave no behavioural trace whatsoever."""
    before = _rows(services.engine, "unprovisioned")
    _search(unprovisioned_client)
    assert _rows(services.engine, "unprovisioned") == before, (
        "an impression was written for a tenant without the signals capability"
    )


def test_an_impression_IS_written_when_signals_is_on(client, services):
    """The other half. A gate that never grants is indistinguishable from a
    feature that does not work, and only the pair of tests tells them apart."""
    before = _rows(services.engine, "acme")
    _search(client)
    assert _rows(services.engine, "acme") == before + 1


# ── the query_id contract ─────────────────────────────────────────────────────


def test_the_response_carries_a_query_id_even_when_capture_is_off(
    unprovisioned_client,
):
    """Issued unconditionally, on purpose.

    The storefront attaches this to click events. If it appeared only once a
    capability was enabled, an integrator would wire it during a pilot and
    discover its absence in production -- so it is always present, and it is the
    IMPRESSION that is gated, not the identifier.
    """
    assert len(_search(unprovisioned_client)["query_id"]) >= 32


def test_every_search_gets_a_DIFFERENT_query_id(client):
    """Two searches sharing an id would merge two rendered sets into a single
    training example."""
    ids = {_search(client)["query_id"] for _ in range(3)}
    assert len(ids) == 3


def test_the_query_id_in_the_response_is_the_one_that_was_STORED(client, services):
    """The join key has to be the same on both sides. If the response returned
    one id and the row carried another, every click would reference an
    impression that does not exist -- and it would look like it was working."""
    body = _search(client)
    stored = services.impressions.get("acme", body["query_id"])
    assert stored is not None, "the id the client was handed matches no row"


# ── what actually lands in the row ────────────────────────────────────────────


def test_the_stored_impression_carries_the_rendered_set_IN_ORDER(
    client, services, seeded
):
    """`seeded` indexes three real products. Without it the collection is empty,
    the impression is written with docs=() and the test passes vacuously -- an
    assertion that cannot discriminate is not a test (repo trap 9)."""
    body = _search(client, q="running shoe", rows=5)
    stored = services.impressions.get("acme", body["query_id"])

    assert stored.docs, "no documents were recorded for a search that returned some"
    assert [d.position for d in stored.docs] == list(
        range(1, len(stored.docs) + 1)
    ), "positions must be 1-based and contiguous"


def test_the_stored_impression_carries_the_LEXICAL_feature(client, services, seeded):
    """The feature that must survive from Solr, through fusion, to the row."""
    body = _search(client, q="running shoe")
    stored = services.impressions.get("acme", body["query_id"])
    assert any(d.lexical_score is not None for d in stored.docs)


def test_the_stored_impression_records_the_match_mode_and_fallback(client, services):
    """A fallback result set is a different population. Training on it as though
    it were a strict match learns from 207 loosely-matched documents that a
    nonsense query returned -- measured on production."""
    body = _search(client, q="qwertyuiop asdfghjkl zxcvbnm")
    stored = services.impressions.get("acme", body["query_id"])
    assert stored.match_mode
    assert stored.fell_back is True


def test_the_stored_query_is_REDACTED(client, services):
    """Same protection as query_log, asserted on the stored value."""
    body = _search(client, q="fan for user@example.com")
    stored = services.impressions.get("acme", body["query_id"])
    assert "example.com" not in stored.query
    assert "[EMAIL]" in stored.query


def test_a_zero_result_search_still_writes_an_impression(client, services):
    """Skipping them would bias the log toward successful searches, and the
    failures are what Query Health exists to show."""
    body = _search(client, q="zzzqqqxxx nothing matches this", rows=5)
    assert services.impressions.get("acme", body["query_id"]) is not None


def test_capture_failure_does_NOT_fail_the_shopper_search(client, services, monkeypatch):
    """The durability contract. An impression must never cost a shopper their
    search -- but the drop is counted, so it cannot pass unnoticed."""
    def boom(*_a, **_k):
        raise RuntimeError("disk full")

    monkeypatch.setattr(services.impressions, "_insert", boom)
    before = services.impressions.dropped

    resp = client.post("/search", json={"q": "ceiling fan", "rows": 5})

    assert resp.status_code == 200
    assert services.impressions.dropped == before + 1
