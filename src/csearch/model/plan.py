import re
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


# A Solr field name and nothing else. Deliberately narrow: this string is
# interpolated into a query parameter, so the safe set is the one that cannot
# express a function, a second clause or a direction.
_SORT_FIELD_RE = re.compile(r"[A-Za-z0-9_]+")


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
        # `field` is interpolated directly into Solr's `sort` parameter by
        # SolrAdapter, so it must be a plain field name and nothing else.
        # Measured 2026-08-15 against the running API, all HTTP 200 before this
        # guard existed: `div(1,0)` (a function query evaluated per document),
        # `id desc,score` (comma injection adding a sort clause nobody granted),
        # and `sum(inv_total_i,...)`. Tenant isolation held throughout and Solr
        # function queries cannot execute code, so this is not a breach -- the
        # exposure is compute denial of service and sort behaviour the operator
        # never authorised.
        #
        # The check lives HERE rather than on the API schema so that internal
        # callers and merchandiser rules are covered by the same rule.
        if self.field is not None and not _SORT_FIELD_RE.fullmatch(self.field):
            raise ValueError(
                f"sort field {self.field!r} is not a plain field name. It is "
                "interpolated into Solr's sort parameter, so function queries, "
                "spaces and commas are refused."
            )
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
    # 🔴 A merchandiser's exclusion. Default False means EXCLUDED, so a plan
    # built without thinking about it is safe -- the same shape as
    # PageResolver.resolve(include_drafts=False), and for the same reason: a
    # shopper must never reach what a merchandiser hid, and exactly one caller
    # (the workbench preview) is allowed to opt in.
    include_excluded: bool = False
    # 🔴 Product-level scheduling. Default False means the window is ENFORCED,
    # so a plan built without thinking about it is still correct.
    #
    # Separate from include_excluded on purpose: one is a merchandiser's manual
    # hide and the other is a clock. Collapsing them would mean a preview asking
    # to see a scheduled campaign also surfaced everything somebody deliberately
    # hid.
    include_out_of_window: bool = False
    start: int = 0
    rows: int = 24


class Hit(BaseModel):
    doc_id: str
    score: float
    fields: dict[str, Any] = Field(default_factory=dict)

    # Where this document came from, before fusion collapsed the branches into
    # one `score`. Carried because an impression logged for LTR training needs
    # them and they cannot be recovered afterwards: re-running the search hits a
    # catalogue whose prices and rules have moved, and re-embedding history is
    # out of reach: the embedder measures 158 docs/s on VPS3, so re-deriving
    # features for millions of historical (query, document) pairs is hours of
    # compute against a catalogue that has since moved.
    # ⚠️ The 29.4 docs/s once cited here was never actually measured.
    #
    # 🔴 None, never 0.0. Zero is a real score and rank 0 would be a real rank,
    # so a default would make "the vector branch scored this 0.0" and "the
    # vector branch never returned this" indistinguishable -- and an LTR feature
    # that conflates them teaches the model something false. The same reasoning
    # as parent_rep_score above.
    lexical_score: float | None = None
    lexical_rank: int | None = None
    vector_score: float | None = None
    vector_rank: int | None = None

    # The cross-encoder's score, set by RerankStage for the documents it
    # actually scored. None means "never shown to the model" -- either beyond
    # the rerank depth, or PINNED and deliberately held out. 0.0 would claim the
    # model judged it worst, which is a different and false statement.
    rerank_score: float | None = None


class ResultSet(BaseModel):
    hits: list[Hit] = Field(default_factory=list)
    total: int = 0
    facets: dict[str, Any] = Field(default_factory=dict)
