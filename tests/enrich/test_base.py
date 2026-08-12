import pytest

from csearch.enrich.base import Enricher, needs_enrichment
from csearch.model.document import CPD, Content, Identity, Scope
from csearch.model.enums import RecordType


class DummyEnricher:
    name = "dummy"
    version = "v1"
    reads = ("content.title",)
    writes = ("derived.auto_tags",)

    def run(self, batch: list[CPD]) -> list[CPD]:
        for d in batch:
            d.derived.auto_tags = ["dummy"]
        return batch


def _doc(title: str = "Running Shoe") -> CPD:
    return CPD(
        identity=Identity(record_type=RecordType.SIMPLE, product_id="p1", sku="S1"),
        scope=Scope(tenant_id="acme", site_id="US", catalog_id="master", locale="en-US"),
        content=Content(title={"en-US": title}),
    )


def test_dummy_satisfies_the_protocol():
    e: Enricher = DummyEnricher()
    assert e.name == "dummy"
    assert e.run([_doc()])[0].derived.auto_tags == ["dummy"]


def test_needs_enrichment_when_never_run():
    assert needs_enrichment(DummyEnricher(), _doc()) is True


def test_skipped_when_version_and_hash_match():
    doc = _doc()
    doc.meta.content_hash = "abc"
    doc.meta.enrichment = {"dummy": "v1:abc"}
    assert needs_enrichment(DummyEnricher(), doc) is False


def test_rerun_when_content_hash_changes():
    doc = _doc()
    doc.meta.content_hash = "DIFFERENT"
    doc.meta.enrichment = {"dummy": "v1:abc"}
    assert needs_enrichment(DummyEnricher(), doc) is True


def test_rerun_when_enricher_version_bumps():
    """A model upgrade is a version bump + backfill of ONE node."""
    doc = _doc()
    doc.meta.content_hash = "abc"
    doc.meta.enrichment = {"dummy": "v0:abc"}
    assert needs_enrichment(DummyEnricher(), doc) is True


def test_stamp_records_version_and_hash():
    from csearch.enrich.base import stamp

    doc = _doc()
    doc.meta.content_hash = "abc"
    stamp(DummyEnricher(), doc)
    assert doc.meta.enrichment["dummy"] == "v1:abc"
    assert needs_enrichment(DummyEnricher(), doc) is False


def test_stamping_an_unhashed_document_raises():
    """Guards a silent failure: "v1:None" would collide across every unhashed
    document AND mark them permanently enriched, so they would be indexed with
    no vector and never returned by semantic search."""
    from csearch.enrich.base import UnhashedDocumentError, stamp

    doc = _doc()
    assert doc.meta.content_hash is None
    with pytest.raises(UnhashedDocumentError, match="no content_hash"):
        stamp(DummyEnricher(), doc)


def test_unhashed_document_always_needs_enrichment():
    """It must never be silently considered done."""
    doc = _doc()
    assert doc.meta.content_hash is None
    assert needs_enrichment(DummyEnricher(), doc) is True
