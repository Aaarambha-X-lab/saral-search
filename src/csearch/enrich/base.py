from typing import Protocol, runtime_checkable

from csearch.model.document import CPD


@runtime_checkable
class Enricher(Protocol):
    """One node in the enrichment DAG.

    `reads` and `writes` are dotted CPD paths. They document the dependency graph
    and let the orchestrator order nodes without hard-coding relationships.
    """

    name: str
    version: str
    reads: tuple[str, ...]
    writes: tuple[str, ...]

    def run(self, batch: list[CPD]) -> list[CPD]: ...


def _stamp_value(enricher: Enricher, doc: CPD) -> str:
    """Version and input-hash together. Either changing means rerun."""
    return f"{enricher.version}:{doc.meta.content_hash}"


def needs_enrichment(enricher: Enricher, doc: CPD) -> bool:
    """Skip when this exact enricher version already ran on this exact content.

    This is the cost control: a price or inventory update does not alter
    content_hash, so it triggers zero enrichment.
    """
    return doc.meta.enrichment.get(enricher.name) != _stamp_value(enricher, doc)


def stamp(enricher: Enricher, doc: CPD) -> None:
    doc.meta.enrichment[enricher.name] = _stamp_value(enricher, doc)
