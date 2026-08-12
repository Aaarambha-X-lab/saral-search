from typing import Any, Literal

from pydantic import BaseModel, Field

from csearch.model.plan import MatchMode, SortClause
from csearch.rules.model import Condition, Effect


class SearchRequest(BaseModel):
    """The public request shape.

    NOTE what is NOT here: `tenant_id`. A client that can name its own tenant
    can read another tenant's catalogue and write another tenant's merchandising
    rules. Tenancy comes from a header a gateway sets, never from the body --
    and pydantic rejects unknown fields so sending one is an error, not a
    silently ignored field that looks like it worked.
    """

    model_config = {"extra": "forbid"}

    q: str
    site_id: str = "US"
    locale: str = "en-US"
    match_mode: MatchMode = "all"
    semantic: bool = False
    sort_stack: list[SortClause] = Field(default_factory=list)
    entitlement_tokens: list[str] = Field(default_factory=lambda: ["public"])
    start: int = Field(default=0, ge=0)
    rows: int = Field(default=24, ge=1, le=200)
    # None = the standard navigation set. [] = no faceting at all.
    facet_fields: list[str] | None = None


class SearchResponse(BaseModel):
    total: int
    layout: list[dict[str, Any]]
    refinements: list[dict[str, Any]] = Field(default_factory=list)
    did_you_mean: str | None = None
    redirect: str | None = None
    # Diagnostics are part of the contract, not a debug flag. A merchandiser
    # must be able to ask "why is this product first" and get an answer.
    diag: dict[str, Any] = Field(default_factory=dict)


class RuleRequest(BaseModel):
    """A merchandiser rule. `rule_id` and `tenant_id` come from the path and
    header respectively, so they are absent here on purpose."""

    model_config = {"extra": "forbid"}

    conditions: list[Condition] = Field(default_factory=list)
    effects: list[Effect] = Field(default_factory=list)
    priority: int = 100
    enabled: bool = True
    group: str | None = None
    exclusive: bool = False


class SynonymRequest(BaseModel):
    model_config = {"extra": "forbid"}

    terms: list[str]
    expansion: Literal["equivalent", "one_way"] = "equivalent"
    source: str | None = None
    enabled: bool = True


class FeedRecord(BaseModel):
    model_config = {"extra": "forbid"}

    resolution_key: str
    source_version: int
    payload: dict[str, Any]


class FeedBatch(BaseModel):
    """Per the feed spec. `tenant_id` is absent on purpose -- it comes from the
    authenticated caller, exactly as it does for search. A feed that can name
    its own tenant can overwrite another tenant's catalogue."""

    model_config = {"extra": "forbid"}

    source_id: str
    batch_id: str
    records: list[FeedRecord]


class ReindexRequest(BaseModel):
    model_config = {"extra": "forbid"}

    alias: str
    configset: str = "catalog"


class HealthResponse(BaseModel):
    postgres: bool
    solr: bool
    semantic: bool
    collection: str
    # Named explicitly rather than folded into `postgres: false`, because
    # "cannot connect" and "connected but the schema was never created" need
    # completely different fixes.
    missing_tables: list[str] = Field(default_factory=list)
