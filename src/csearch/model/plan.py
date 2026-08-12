from typing import Any, Literal

from pydantic import BaseModel, Field, model_validator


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
    """How the lexical and vector branches are merged in the application layer.

    Default is RRF, not weighted. Weighted adds RAW scores from two branches on
    incomparable scales -- lexical scores are unbounded, cosine similarity is
    0-1 -- so whichever branch happens to have the larger scale dominates, and
    that scale shifts with the corpus. The failure therefore appears in
    production and not in tests. RRF ranks instead of scoring and is immune.

    This is an argument from mechanism, not from measurement: the seed judged
    set scored 1.000 under both and could not tell them apart (spec 3.5).
    Revisit with a real judged set.
    """

    mode: Literal["weighted", "rrf"] = "rrf"
    lexical: float = 1.0
    vector: float = 0.4


class Boost(BaseModel):
    """A multiplicative nudge on documents matching field:value.

    Multiplicative, not additive, so a boost cannot silently outweigh relevance
    entirely on a query where every score happens to be small.
    """

    field: str
    value: str
    factor: float = 1.0


MatchMode = Literal["all", "any", "partial", "all_partial"]


class SortClause(BaseModel):
    """One module in the Endeca ranking stack.

    Spec 3.2.1: this stack is a MIGRATION INSTRUMENT for proving parity, not the
    ranking we intend to ship. Modelling it as ordered data keeps that honest --
    a deployment carries its own stack instead of us hard-coding one.

    `nterms` and `exact` are computed from the query, so they carry no field.
    `static` sorts on an indexed value and is meaningless without one; a stack
    silently missing its tie-breaker is the failure this validator stops.
    """

    module: Literal["nterms", "exact", "static", "score"]
    field: str | None = None
    direction: Literal["asc", "desc"] = "desc"

    @model_validator(mode="after")
    def _static_needs_a_field(self) -> "SortClause":
        if self.module == "static" and not self.field:
            raise ValueError("a 'static' sort module requires a field")
        return self


class RetrievalPlan(BaseModel):
    """Engine-agnostic. Contains strategy and intent, never engine syntax."""

    strategies: list[LexicalStrategy | VectorStrategy] = Field(default_factory=list)
    filters: list[Filter] = Field(default_factory=list)
    facets: list[Facet] = Field(default_factory=list)
    collapse: str | None = None
    fusion: Fusion = Field(default_factory=Fusion)
    rerank: str | None = None
    match_mode: MatchMode = "all"
    sort_stack: list[SortClause] = Field(default_factory=list)
    # Merchandising INTENT. The adapter turns these into engine syntax; nothing
    # here knows that Solr calls them elevateIds/excludeIds.
    elevate_ids: list[str] = Field(default_factory=list)
    exclude_ids: list[str] = Field(default_factory=list)
    boosts: list[Boost] = Field(default_factory=list)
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
