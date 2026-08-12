from dataclasses import dataclass, field

from csearch.enrich.base import Enricher, needs_enrichment, stamp
from csearch.model.document import CPD


@dataclass
class EnrichmentReport:
    enriched: dict[str, int] = field(default_factory=dict)
    skipped: dict[str, int] = field(default_factory=dict)


class EnrichmentOrchestrator:
    """Runs enrichers in order, skipping work whose inputs are unchanged.

    Enrichers are supplied in dependency order. `reads`/`writes` document the
    graph; ordering is the caller's responsibility until a node genuinely
    depends on another's output (YAGNI -- there is one node today).
    """

    def __init__(self, enrichers: list[Enricher]) -> None:
        self._enrichers = enrichers

    def run(self, docs: list[CPD]) -> list[CPD]:
        return self.run_with_report(docs).docs

    def run_with_report(self, docs: list[CPD]) -> "EnrichmentRun":
        report = EnrichmentReport()
        for enricher in self._enrichers:
            todo = [d for d in docs if needs_enrichment(enricher, d)]
            report.enriched[enricher.name] = len(todo)
            report.skipped[enricher.name] = len(docs) - len(todo)
            if todo:
                enricher.run(todo)
                for doc in todo:
                    stamp(enricher, doc)
        return EnrichmentRun(docs=docs, enriched=report.enriched, skipped=report.skipped)

    def run_batched(self, docs: list[CPD], batch_size: int = 256) -> list[CPD]:
        """Stamp each batch as it completes so a crash loses at most one batch.

        Measured throughput is ~1000 docs/sec, so a 1M-SKU catalog is ~18 minutes.
        This is deliberately a resumable cursor, not a job framework.
        """
        for enricher in self._enrichers:
            todo = [d for d in docs if needs_enrichment(enricher, d)]
            for start in range(0, len(todo), batch_size):
                chunk = todo[start : start + batch_size]
                enricher.run(chunk)
                for doc in chunk:
                    stamp(enricher, doc)
        return docs


@dataclass
class EnrichmentRun:
    docs: list[CPD]
    enriched: dict[str, int]
    skipped: dict[str, int]
