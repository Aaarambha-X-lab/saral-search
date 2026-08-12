from typing import Any, Literal

from pydantic import BaseModel, Field


class LexicalStrategy(BaseModel):
    type: Literal["lexical"] = "lexical"
    fields: dict[str, float]
    query: str


class VectorStrategy(BaseModel):
    type: Literal["vector"] = "vector"
    field: str
    topk: int = 100
    weight: float = 0.4
    vector: list[float] = Field(default_factory=list)


class Filter(BaseModel):
    field: str
    eq: str | None = None
    any: list[str] | None = None
    gte: float | None = None
    lte: float | None = None


class Facet(BaseModel):
    field: str
    type: Literal["terms", "range", "hierarchical"] = "terms"
    limit: int = 20
    prefix: str | None = None


class Fusion(BaseModel):
    mode: Literal["weighted", "rrf"] = "weighted"
    lexical: float = 1.0
    vector: float = 0.4


class RetrievalPlan(BaseModel):
    """Engine-agnostic. Contains strategy and intent, never engine syntax."""

    strategies: list[LexicalStrategy | VectorStrategy] = Field(default_factory=list)
    filters: list[Filter] = Field(default_factory=list)
    facets: list[Facet] = Field(default_factory=list)
    collapse: str | None = None
    fusion: Fusion = Field(default_factory=Fusion)
    rerank: str | None = None
    start: int = 0
    rows: int = 24


class Hit(BaseModel):
    doc_id: str
    score: float
    fields: dict[str, Any] = Field(default_factory=dict)


class ResultSet(BaseModel):
    hits: list[Hit] = Field(default_factory=list)
    total: int = 0
    facets: dict[str, Any] = Field(default_factory=dict)
