from typing import Any, Protocol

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


class IndexAdapter(Protocol):
    """The engine boundary. The only interface that knows an engine exists."""

    def upsert(self, docs: list[CPD]) -> None:
        """Slow lane: full document write. Triggered by content changes."""
        ...

    def patch(self, doc_id: str, fields: dict[str, Any]) -> None:
        """Fast lane: in-place docValues update. Never re-enriches."""
        ...

    def delete(self, doc_ids: list[str]) -> None: ...

    def build_projection(self, collection: str, configset: str) -> None:
        """Create a new collection for a blue/green rebuild."""
        ...

    def swap_alias(self, alias: str, target_collection: str) -> None:
        """Atomically repoint an alias. The zero-downtime reindex mechanism."""
        ...

    def query(self, plan: RetrievalPlan, collection: str) -> ResultSet: ...
