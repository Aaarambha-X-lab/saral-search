from typing import Any

from pydantic import BaseModel, Field

from csearch.model.enums import PageType
from csearch.model.plan import (
    Filter,
    Fusion,
    MatchMode,
    ResultSet,
    RetrievalPlan,
    SortClause,
)
from csearch.nav.model import Refinement


class QueryInput(BaseModel):
    raw: str
    modality: str = "text"
    tenant_id: str
    site_id: str
    locale: str
    channel: str = "web"
    # Resolved BEFORE the pipeline runs. page_type and nav_state will come from
    # SEO URL resolution once that exists; until then the storefront supplies
    # them (design §5). `profile` is a user segment RECEIVED from the commerce
    # platform -- never computed here (behaviour model §5).
    page_type: PageType = "search"
    nav_state: tuple[str, ...] = ()
    profile: str | None = None
    context: dict[str, Any] = Field(default_factory=dict)
    entitlement_tokens: list[str] = Field(default_factory=lambda: ["public"])
    # all_partial, not all: `all` is mm=100% and answered NOTHING for 133 of 191
    # real shopper queries. Two passes -- strict, then loosened only on zero
    # results -- keeps MatchAll semantics while still returning something.
    match_mode: MatchMode = "all_partial"
    # Cross-encoder reranking. Off by default: measured at +0.035 nDCG@10 for
    # ~9x the latency, so a deployment should choose to pay for it.
    rerank: bool = False
    # An embedded query. Present means "also run the vector branch and fuse";
    # absent means a single lexical branch, which is the cheap default.
    query_vector: list[float] = Field(default_factory=list)
    # The Endeca ranking stack rides the LEXICAL branch only (spec 3.5).
    sort_stack: list[SortClause] = Field(default_factory=list)
    fusion: Fusion = Field(default_factory=Fusion)
    # Which dimensions to facet. Defaults to the standard navigation set; an
    # empty list turns faceting OFF, because faceting is not free and an
    # autocomplete call has no refinement panel to fill.
    facet_fields: list[str] = Field(
        default_factory=lambda: ["brand_exact", "primary_category", "attr_s_color"]
    )
    # Which fields the lexical pass should search, and at what weight.
    # Resolved by the composition root from the tenant's attribute registry --
    # the SAME arrangement as facet_fields above, and for the same reason: a
    # merchandiser's declaration must reach the query without query/ importing
    # the registry.
    #
    # 🔴 None means "the tenant has declared nothing", which is NOT the same as
    # an empty dict. Empty would mean "search no fields", and every query would
    # return nothing.
    search_fields: dict[str, float] | None = None
    # Client-supplied refinements: the OTHER half of guided navigation. Facets
    # were returned from the first day and there was no way to send one back, so
    # a shopper could see "Brand: Nike (42)" and not click it, and the capability
    # contract advertised 35 filterable fields the API could not receive.
    #
    # 🔴 Never tenant_id, site_id or entitlement_tokens. Those are injected
    # server-side from the credential, and a client that could name them could
    # widen its own scope. RetrieveStage refuses them rather than trusting that
    # AND-ing happens to be safe.
    filters: list[Filter] = Field(default_factory=list)
    rows: int = 24
    start: int = 0


class QueryDerived(BaseModel):
    corrected: str | None = None
    # Synonym-expanded form of `corrected`. Kept separate so diagnostics can
    # still show what the shopper typed after normalisation.
    expanded: str | None = None
    language: str | None = None
    intent: str | None = None
    entities: dict[str, str] = Field(default_factory=dict)


class QueryOutput(BaseModel):
    results: ResultSet | None = None
    layout: list[dict[str, Any]] = Field(default_factory=list)
    redirect: str | None = None
    refinements: list[Refinement] = Field(default_factory=list)
    # A suggested correction. NEVER applied automatically -- see SpellStage.
    did_you_mean: str | None = None
    # Named page regions merchandiser rules can place content into.
    zones: dict[str, list[dict[str, Any]]] = Field(default_factory=dict)


class Diagnostics(BaseModel):
    """Not a debug afterthought — this is the explainability payload."""

    stages: list[dict[str, Any]] = Field(default_factory=list)
    rules_fired: list[str] = Field(default_factory=list)
    # Facts a stage wants the response to carry, e.g. that MatchAllPartial had
    # to loosen. A user seeing results for a query that strictly matched nothing
    # deserves to know why, and so does anyone reading a latency trace with two
    # Solr round trips in it.
    notes: dict[str, Any] = Field(default_factory=dict)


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
