from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, Field

from csearch.experience.trigger import PageType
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
    # The page trigger. The system resolves WHICH page renders; the client only
    # says where the shopper is (design §4).
    page_type: PageType = "search"
    nav_state: list[str] = Field(default_factory=list)
    # Guided-navigation refinements sent BACK. Facets were returned from day one
    # with no way to select one, so a shopper could see "Brand: Nike (42)" and
    # not click it. Field names are whatever GET /capabilities advertises as
    # filterable; anything else is ignored rather than erroring, because a
    # storefront should not break when a field is retired.
    filters: dict[str, str] = Field(default_factory=dict)
    profile: str | None = None
    context: dict[str, Any] = Field(default_factory=dict)
    # all_partial, not all. Measured: `all` (mm=100%) returned ZERO documents
    # for 133 of 191 real shopper queries, because long natural-language queries
    # never contain only title terms. See tests/query/test_match_mode_default.py
    # for the numbers and why `any` was not chosen instead.
    match_mode: MatchMode = "all_partial"
    semantic: bool = False
    # Cross-encoder reranking. Measured at +0.035 nDCG@10 for ~9x the latency,
    # so the caller opts in per request.
    rerank: bool = False
    sort_stack: list[SortClause] = Field(default_factory=list)
    entitlement_tokens: list[str] = Field(default_factory=lambda: ["public"])
    start: int = Field(default=0, ge=0)
    rows: int = Field(default=24, ge=1, le=200)
    # None = the standard navigation set. [] = no faceting at all.
    facet_fields: list[str] | None = None


class SearchResponse(BaseModel):
    # The join key a storefront attaches to click events, so a click can be tied
    # back to the result set that produced it. Issued for EVERY search, even when
    # behavioural capture is off: if it appeared only once a capability were
    # enabled, an integrator would wire it during a pilot and find it missing in
    # production. What is gated is the IMPRESSION ROW, not the identifier.
    query_id: str
    total: int
    layout: list[dict[str, Any]]
    refinements: list[dict[str, Any]] = Field(default_factory=list)
    did_you_mean: str | None = None
    redirect: str | None = None
    # Diagnostics are part of the contract, not a debug flag. A merchandiser
    # must be able to ask "why is this product first" and get an answer.
    diag: dict[str, Any] = Field(default_factory=dict)


class PageRequest(BaseModel):
    """An authored page, identified by its TRIGGER rather than by an id.

    `tenant_id` is absent on purpose: a client that can name its own tenant can
    write another tenant's merchandising.

    Status defaults to draft, so POSTing a page never publishes it.
    """

    model_config = {"extra": "forbid"}

    site_id: str
    page_type: PageType = "search"
    nav_state: list[str] = Field(default_factory=list)
    # Guided-navigation refinements sent BACK. Facets were returned from day one
    # with no way to select one, so a shopper could see "Brand: Nike (42)" and
    # not click it. Field names are whatever GET /capabilities advertises as
    # filterable; anything else is ignored rather than erroring, because a
    # storefront should not break when a field is retired.
    filters: dict[str, str] = Field(default_factory=dict)
    profile: str | None = None
    context: dict[str, Any] = Field(default_factory=dict)
    zones: dict[str, list[dict]] = Field(default_factory=dict)
    status: Literal["draft", "active", "archived"] = "draft"
    start_time: datetime | None = None
    end_time: datetime | None = None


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


class SuggestItem(BaseModel):
    text: str
    doc_id: str


class SuggestResponse(BaseModel):
    """`suggestions` is always present, even when empty. A storefront that has
    to distinguish "no key" from "no matches" will get it wrong."""

    suggestions: list[SuggestItem]


class PriceRecord(BaseModel):
    """One fast-lane update.

    Two layers, checking different things and deliberately not duplicating.
    HERE: the value must be numeric, because every fast-lane field is a
    quantity, a price or a score. IN FastLane: WHICH fields may be written,
    because that rule follows the schema's in-place updatability and would drift
    if the API kept its own copy.
    """

    model_config = {"extra": "forbid"}

    doc_id: str
    source_version: int
    fields: dict[str, float | int]


class PriceBatch(BaseModel):
    """`tenant_id` is absent on purpose, exactly as on FeedBatch: it comes from
    the authenticated caller. A price feed that can name its own tenant can
    reprice another tenant's catalogue."""

    model_config = {"extra": "forbid"}

    source_id: str
    batch_id: str
    records: list[PriceRecord]


class RelationEvent(BaseModel):
    """A component's stock changed. Lane C decides whether that CROSSED the zero
    boundary; the caller does not, because the caller cannot know the previous
    side."""

    model_config = {"extra": "forbid"}

    component_id: str
    quantity: int


class ReindexRequest(BaseModel):
    model_config = {"extra": "forbid"}

    alias: str
    configset: str = "catalog"
    max_drop_ratio: float = Field(default=0.15, ge=0.0, le=1.0)
    allow_shrink: bool = False


class HealthResponse(BaseModel):
    postgres: bool
    solr: bool
    semantic: bool
    collection: str
    license_edition: str = "demo-evaluation"
    license_id: str | None = None
    # Named explicitly rather than folded into `postgres: false`, because
    # "cannot connect" and "connected but the schema was never created" need
    # completely different fixes.
    missing_tables: list[str] = Field(default_factory=list)


class EventRequest(BaseModel):
    """One behavioural event from a storefront.

    `consent` has NO DEFAULT. A default of "granted" would collect without
    permission; a default of "denied" would silently discard real data and look
    like a bug. The storefront holds the consent banner and must say.
    """

    site_id: str = "US"
    subject: str = Field(min_length=1, description="the storefront's own user or session id")
    consent: str = Field(description="granted | denied | unknown")
    event_type: str = Field(description="search | impression | click | add_to_cart")
    query: str = ""
    doc_id: str = ""
    position: int | None = None


class SubjectRequest(BaseModel):
    """A DSAR, naming the person by the identifier the STOREFRONT knows.

    In the BODY, never the URL. A path parameter lands in the proxy's access log,
    the application log and any APM trace -- so answering a privacy request would
    itself scatter the identifier across systems with their own retention.
    """

    subject: str = Field(min_length=1)
