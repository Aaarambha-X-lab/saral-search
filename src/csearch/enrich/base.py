from typing import Protocol, runtime_checkable

from csearch.model.document import CPD


class UnhashedDocumentError(ValueError):
    """A document reached enrichment without a content_hash."""


# NOTE: @runtime_checkable here supports isinstance() but NOT issubclass() --
# Python raises "Protocols with non-method members don't support issubclass()"
# because this protocol declares attributes, not just methods. isinstance() also
# only checks attribute PRESENCE, not type: an object with name=123 and
# reads="not-a-tuple" still passes. Do not rely on it as a real contract check.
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
    """Record that this enricher version ran on this content.

    Refuses to stamp a document with no content_hash. Stamping one would write
    the literal string "<version>:None", which (a) collides across every
    unhashed document and (b) marks them permanently enriched — so they would be
    indexed with no vector and silently never returned by semantic search.
    The Assembler always sets content_hash; a document without one means it
    bypassed the Assembler or hashing failed.
    """
    if doc.meta.content_hash is None:
        raise UnhashedDocumentError(
            f"{doc.doc_id} has no content_hash; cannot stamp {enricher.name!r}. "
            "Documents must be assembled (which computes the hash) before enrichment."
        )
    doc.meta.enrichment[enricher.name] = _stamp_value(enricher, doc)
