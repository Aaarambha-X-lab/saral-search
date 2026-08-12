from typing import Any, Protocol, runtime_checkable

from pydantic import BaseModel, Field

from csearch.model.document import CPD
from csearch.model.plan import RetrievalPlan


class Hit(BaseModel):
    doc_id: str
    score: float
    fields: dict[str, Any] = Field(default_factory=dict)


class ResultSet(BaseModel):
    hits: list[Hit] = Field(default_factory=list)
    total: int = 0
    facets: dict[str, Any] = Field(default_factory=dict)


@runtime_checkable
class IndexAdapter(Protocol):
    """The engine boundary. The only interface that knows an engine exists.

    Every method is collection-scoped: one adapter instance serves many
    collections, which is what makes blue/green rebuilds possible (build
    catalog_v2 while catalog_v1 still serves).
    """

    def upsert(self, docs: list[CPD], collection: str) -> None:
        """Slow lane: full document write. Triggered by content changes."""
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

    def query(self, plan: RetrievalPlan, collection: str) -> ResultSet: ...
