from typing import Any

from pydantic import BaseModel, Field

from csearch.index.adapter import ResultSet
from csearch.model.plan import RetrievalPlan


class QueryInput(BaseModel):
    raw: str
    modality: str = "text"
    tenant_id: str
    site_id: str
    locale: str
    channel: str = "web"
    entitlement_tokens: list[str] = Field(default_factory=lambda: ["public"])


class QueryDerived(BaseModel):
    corrected: str | None = None
    language: str | None = None
    intent: str | None = None
    entities: dict[str, str] = Field(default_factory=dict)


class QueryOutput(BaseModel):
    results: ResultSet | None = None
    layout: list[dict[str, Any]] = Field(default_factory=list)
    redirect: str | None = None


class Diagnostics(BaseModel):
    """Not a debug afterthought — this is the explainability payload."""

    stages: list[dict[str, Any]] = Field(default_factory=list)
    rules_fired: list[str] = Field(default_factory=list)


class QueryContext(BaseModel):
    input: QueryInput
    derived: QueryDerived = Field(default_factory=QueryDerived)
    plan: RetrievalPlan | None = None
    output: QueryOutput = Field(default_factory=QueryOutput)
    diag: Diagnostics = Field(default_factory=Diagnostics)

    @classmethod
    def new(cls, raw: str, tenant_id: str, site_id: str, locale: str) -> "QueryContext":
        return cls(
            input=QueryInput(raw=raw, tenant_id=tenant_id, site_id=site_id, locale=locale)
        )
