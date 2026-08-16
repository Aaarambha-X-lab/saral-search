from typing import Any, Protocol, runtime_checkable

from csearch.model.document import CPD
from csearch.model.plan import Hit, ResultSet, RetrievalPlan

__all__ = ["Hit", "IndexAdapter", "ResultSet"]


@runtime_checkable
class IndexAdapter(Protocol):
    """The engine boundary. The only interface that knows an engine exists.

    Every method is collection-scoped: one adapter instance serves many
    collections, which is what makes blue/green rebuilds possible (build
    catalog_v2 while catalog_v1 still serves).
    """

    def upsert(self, docs: list[CPD], collection: str,
               policies: dict[str, Any] | None = None) -> None:
        """Slow lane: full document write. Triggered by content changes.

        `policies` carries Lane A step 11 -- the registry's answer per document,
        keyed by doc_id. Typed loosely here so the protocol does not drag the
        registry into every implementation; a document with no entry projects by
        value type, which is the pre-registry path.
        """
        ...

    def patch(self, doc_id: str, fields: dict[str, Any], collection: str) -> None:
        """Fast lane: in-place docValues update. Never re-enriches."""
        ...

    def delete(self, doc_ids: list[str], collection: str) -> None: ...

    def commit(self, collection: str) -> None: ...

    def build_projection(self, collection: str, configset: str) -> None:
        """Create a new collection for a blue/green rebuild."""
        ...

    def swap_alias(self, alias: str, target_collection: str) -> None:
        """Atomically repoint an alias. The zero-downtime reindex mechanism."""
        ...

    def delete_alias(self, alias: str) -> None:
        """Remove an alias. Required before dropping the collection it points at."""
        ...

    def drop_collection(self, collection: str) -> None:
        """Remove a collection. The teardown half of a blue/green rebuild."""
        ...

    def delete_by_query(self, collection: str, query: str) -> None:
        """Bulk delete. Used for tenant purges and test teardown."""
        ...

    def query(self, plan: RetrievalPlan, collection: str) -> ResultSet: ...
