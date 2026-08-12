import pytest

from csearch.enrich.orchestrator import EnrichmentOrchestrator
from csearch.model.document import CPD, Content, Identity, Scope
from csearch.model.enums import RecordType


class CountingEnricher:
    name = "counting"
    version = "v1"
    reads = ("content.title",)
    writes = ("derived.auto_tags",)

    def __init__(self) -> None:
        self.calls = 0
        self.docs_seen = 0

    def run(self, batch: list[CPD]) -> list[CPD]:
        self.calls += 1
        self.docs_seen += len(batch)
        for d in batch:
            d.derived.auto_tags = ["tagged"]
        return batch


def _doc(sku: str, content_hash: str = "h1") -> CPD:
    d = CPD(
        identity=Identity(record_type=RecordType.SIMPLE, product_id=sku, sku=sku),
        scope=Scope(tenant_id="acme", site_id="US", catalog_id="master", locale="en-US"),
        content=Content(title={"en-US": f"Product {sku}"}),
    )
    d.meta.content_hash = content_hash
    return d


def test_enriches_documents_that_need_it():
    e = CountingEnricher()
    docs = EnrichmentOrchestrator([e]).run([_doc("A"), _doc("B")])
    assert e.docs_seen == 2
    assert all(d.derived.auto_tags == ["tagged"] for d in docs)


def test_stamps_documents_after_running():
    e = CountingEnricher()
    docs = EnrichmentOrchestrator([e]).run([_doc("A")])
    assert docs[0].meta.enrichment["counting"] == "v1:h1"


def test_skips_already_enriched_documents():
    """The cost control. A price webhook must trigger zero model calls."""
    e = CountingEnricher()
    orch = EnrichmentOrchestrator([e])
    docs = orch.run([_doc("A")])
    orch.run(docs)
    assert e.docs_seen == 1, "second pass re-enriched an unchanged document"


def test_reenriches_only_the_changed_document():
    e = CountingEnricher()
    orch = EnrichmentOrchestrator([e])
    docs = orch.run([_doc("A"), _doc("B")])
    docs[1].meta.content_hash = "CHANGED"
    e.docs_seen = 0
    orch.run(docs)
    assert e.docs_seen == 1


def test_version_bump_reenriches_everything():
    """A model upgrade backfills exactly one node."""
    e = CountingEnricher()
    docs = EnrichmentOrchestrator([e]).run([_doc("A"), _doc("B")])
    e.version = "v2"
    e.docs_seen = 0
    EnrichmentOrchestrator([e]).run(docs)
    assert e.docs_seen == 2


def test_reports_what_it_did():
    e = CountingEnricher()
    report = EnrichmentOrchestrator([e]).run_with_report([_doc("A"), _doc("B")])
    assert report.enriched["counting"] == 2
    assert report.skipped["counting"] == 0


class ExplodingEnricher:
    name = "exploding"
    version = "v1"
    reads = ("content.title",)
    writes = ("derived.auto_tags",)

    def __init__(self, fail_on_call: int) -> None:
        self.calls = 0
        self._fail_on = fail_on_call

    def run(self, batch: list[CPD]) -> list[CPD]:
        self.calls += 1
        if self.calls == self._fail_on:
            raise RuntimeError("model server died")
        for d in batch:
            d.derived.auto_tags = ["tagged"]
        return batch


def test_run_in_batches_stamps_completed_batches_before_failing():
    """A crash mid-run must not discard completed work."""
    e = ExplodingEnricher(fail_on_call=2)
    docs = [_doc(str(i)) for i in range(4)]
    orch = EnrichmentOrchestrator([e])
    with pytest.raises(RuntimeError):
        orch.run_batched(docs, batch_size=2)
    assert docs[0].meta.enrichment.get("exploding") == "v1:h1"
    assert docs[1].meta.enrichment.get("exploding") == "v1:h1"
    assert "exploding" not in docs[2].meta.enrichment


def test_rerun_resumes_from_where_it_failed():
    e = ExplodingEnricher(fail_on_call=2)
    docs = [_doc(str(i)) for i in range(4)]
    orch = EnrichmentOrchestrator([e])
    with pytest.raises(RuntimeError):
        orch.run_batched(docs, batch_size=2)
    e2 = CountingEnricher()
    EnrichmentOrchestrator([e2]).run(docs)
    assert e2.docs_seen == 4, "counting enricher is a different node, must process all"
    e3 = ExplodingEnricher(fail_on_call=99)
    EnrichmentOrchestrator([e3]).run_batched(docs, batch_size=2)
    assert e3.calls == 1, "should only have had 2 unstamped docs left = 1 batch"
