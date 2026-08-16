"""Lane C, against live Solr.

The boundary rule is the whole design: a bundle is patched when a component
CROSSES zero, not on every stock tick. Getting that wrong turns a relation lane
into a catalogue rewrite, and puts document reconstruction on the hot path.
"""

import httpx
import pytest

from csearch.feed.relations import RelationLane
from csearch.index.solr import NotInPlaceUpdatableError, SolrAdapter
from csearch.model.document import CPD, Content, Identity, Scope
from csearch.model.enums import RecordType

pytestmark = pytest.mark.live

COLLECTION = "catalog_test_v1"


def doc(sku: str) -> CPD:
    return CPD(
        identity=Identity(record_type=RecordType.BUNDLE, product_id=f"P-{sku}",
                          sku=sku),
        scope=Scope(tenant_id="relations", site_id="US", catalog_id="master",
                    locale="en-US"),
        content=Content(title={"en-US": f"Bundle {sku}"}, brand="Acme"),
    )


@pytest.fixture
def lane(solr_url, db):
    adapter = SolrAdapter(solr_url)
    try:
        adapter.build_projection(COLLECTION, "catalog")
    except Exception:
        pass
    bundle = doc("BUNDLE1")
    adapter.upsert([bundle], COLLECTION)
    adapter.commit(COLLECTION)
    from csearch.feed.bundles import BundleDependencyStore

    deps = BundleDependencyStore(db)
    deps.link("relations", "comp-1", bundle.doc_id)
    rl = RelationLane(adapter, COLLECTION, deps, "relations")
    yield rl, adapter, bundle
    adapter.delete_by_query(COLLECTION, "tenant_id:relations")


def _availability(solr_url, doc_id: str) -> str | None:
    r = httpx.get(f"{solr_url}/{COLLECTION}/select", params={
        "q": f'id:"{doc_id}"', "fl": "availability_s,title_en", "wt": "json",
    }, timeout=30.0)
    r.raise_for_status()
    docs = r.json()["response"]["docs"]
    return docs[0].get("availability_s") if docs else None


def test_a_component_going_out_of_stock_makes_its_bundle_unbuyable(lane, solr_url):
    rl, adapter, bundle = lane
    rl.seed("comp-1", in_stock=True)

    report = rl.on_stock_change("comp-1", 0)
    adapter.commit(COLLECTION)

    assert report.boundary_crossings == 1
    assert report.bundles_patched == 1
    assert _availability(solr_url, bundle.doc_id) == "out_of_stock"


def test_a_component_returning_to_stock_restores_the_bundle(lane, solr_url):
    rl, adapter, bundle = lane
    rl.seed("comp-1", in_stock=False)

    rl.on_stock_change("comp-1", 5)
    adapter.commit(COLLECTION)

    assert _availability(solr_url, bundle.doc_id) == "in_stock"


def test_a_tick_that_does_not_cross_the_boundary_patches_NOTHING(lane):
    """🔴 The boundary rule. Stock moves constantly; buyability rarely. Patching
    per tick would put document reconstruction on the hot path."""
    rl, _, _ = lane
    rl.seed("comp-1", in_stock=True)

    for quantity in (900, 800, 700, 12, 3, 1):
        report = rl.on_stock_change("comp-1", quantity)
        assert report.bundles_patched == 0
        assert report.ticks_ignored == 1


def test_the_first_event_for_an_unseeded_component_does_not_patch(lane):
    """A cold start must not look like every component crossing at once, or the
    first tick after a restart rewrites the whole bundle catalogue."""
    rl, _, _ = lane
    report = rl.on_stock_change("comp-1", 0)
    assert report.bundles_patched == 0
    assert report.boundary_crossings == 0


def test_a_component_with_no_bundles_crosses_without_writing(lane):
    rl, _, _ = lane
    rl.seed("orphan", in_stock=True)
    report = rl.on_stock_change("orphan", 0)
    assert report.boundary_crossings == 1
    assert report.bundles_patched == 0


def test_the_atomic_update_does_not_destroy_the_rest_of_the_document(lane, solr_url):
    """Lane C reconstructs documents by design. That is only safe because the
    field audit made every schema field readable back -- before 2026-08-16 four
    were not, and this update would have silently dropped them."""
    rl, adapter, bundle = lane
    rl.seed("comp-1", in_stock=True)
    rl.on_stock_change("comp-1", 0)
    adapter.commit(COLLECTION)

    r = httpx.get(f"{solr_url}/{COLLECTION}/select", params={
        "q": f'id:"{bundle.doc_id}"', "fl": "title_en,brand_exact,availability_s",
        "wt": "json",
    }, timeout=30.0)
    after = r.json()["response"]["docs"][0]
    assert after["availability_s"] == "out_of_stock"
    assert after.get("title_en") == "Bundle BUNDLE1", (
        "the title did not survive the reconstruction"
    )
    assert after.get("brand_exact") == "Acme"


def test_atomic_update_refuses_when_a_field_would_be_destroyed(solr_url, monkeypatch):
    """The guard that makes Lane C safe, proven by making the schema unsafe.

    A field indexed with neither stored nor docValues cannot be read back, so
    an atomic update drops it from every document it touches.
    """
    adapter = SolrAdapter(solr_url)
    adapter._flags = (
        {"landmine": {"name": "landmine", "type": "text_en",
                      "indexed": True, "stored": False, "docValues": False}},
        {},
        {"text_en": {"name": "text_en"}},
    )
    with pytest.raises(NotInPlaceUpdatableError, match="landmine"):
        adapter.atomic_update("x", {"availability_s": "in_stock"}, COLLECTION)


def test_a_failed_bundle_patch_is_reported_not_swallowed(lane):
    """A relation lane that silently drops a write leaves a bundle buyable when
    its component is gone -- an oversell nobody can trace."""
    rl, adapter, _ = lane
    rl.seed("comp-1", in_stock=True)

    def boom(*args, **kwargs):
        raise RuntimeError("solr said no")

    adapter.atomic_update = boom
    report = rl.on_stock_change("comp-1", 0)

    assert report.bundles_patched == 0
    assert report.rejected and "solr said no" in report.rejected[0]["reason"]
