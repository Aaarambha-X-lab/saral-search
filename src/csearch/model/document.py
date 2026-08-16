from datetime import datetime

from pydantic import BaseModel, Field

from csearch.model.enums import Availability, RecordType


class Identity(BaseModel):
    record_type: RecordType
    product_id: str
    variant_id: str | None = None
    sku: str
    rollup_key: str | None = None
    gtin: str | None = None
    upc: str | None = None
    mpn: str | None = None
    legacy_id: str | None = None


class Scope(BaseModel):
    tenant_id: str
    site_id: str
    catalog_id: str
    locale: str
    channel: str = "web"
    market: str = "US"
    effective_from: datetime | None = None
    effective_to: datetime | None = None


class Content(BaseModel):
    """Locale-keyed. Keys are locale codes such as 'en-US', 'es-US'."""

    title: dict[str, str]
    short_desc: dict[str, str] = Field(default_factory=dict)
    long_desc: dict[str, str] = Field(default_factory=dict)
    brand: str | None = None
    manufacturer: str | None = None
    features: list[str] = Field(default_factory=list)


class Attribute(BaseModel):
    key: str
    value: str | int | float | bool
    is_variant_axis: bool = False
    facetable: bool = True
    searchable: bool = False


class Taxonomy(BaseModel):
    primary_category: str | None = None
    category_paths: list[str] = Field(default_factory=list)
    position_in_category: dict[str, int] = Field(default_factory=dict)


class Price(BaseModel):
    price_group: str
    currency: str
    list_price: float
    sale_price: float | None = None

    @property
    def discount_pct(self) -> float:
        if self.sale_price is None or self.list_price <= 0:
            return 0.0
        return round((1 - self.sale_price / self.list_price) * 100, 2)


class AvailabilityBlock(BaseModel):
    status: Availability = Availability.IN_STOCK
    inventory_total: int = 0
    inventory_by_location: dict[str, int] = Field(default_factory=dict)
    lead_time_days: int | None = None


class Eligibility(BaseModel):
    entitlement_tokens: list[str] = Field(default_factory=lambda: ["public"])
    channel_visibility: list[str] = Field(default_factory=list)
    embargo_until: datetime | None = None
    state_restrictions: list[str] = Field(default_factory=list)
    country_of_origin: str | None = None


class Image(BaseModel):
    url: str
    role: str = "hero"
    variant_axis_value: str | None = None
    alt_text: str | None = None


class Merchandising(BaseModel):
    badges: list[str] = Field(default_factory=list)
    manual_boost: float = 1.0
    pinned_for_queries: list[str] = Field(default_factory=list)
    buried_for_queries: list[str] = Field(default_factory=list)
    exclude_from_search: bool = False


class Signals(BaseModel):
    views_30d: int = 0
    purchases_30d: int = 0
    rating_avg: float | None = None
    rating_bayesian: float | None = None
    rating_count: int = 0


class Relationships(BaseModel):
    parent_id: str | None = None
    children: list[str] = Field(default_factory=list)
    bundle_components: list[str] = Field(default_factory=list)
    accessories: list[str] = Field(default_factory=list)
    substitutes: list[str] = Field(default_factory=list)
    replaced_by: str | None = None

    # Variant-as-document needs both of these, and neither existed when the
    # decision was taken. variant_rank orders variants within a product for a
    # collapse-sort; parent_rep_score is the BEST variant's score, carried
    # identically on every variant so a collapsed group ranks by its best member
    # rather than by whichever variant happens to sort first.
    #
    # No defaults. 0 is a real rank and a real score, so a default would make an
    # unranked document indistinguishable from a first-ranked one.
    variant_rank: int | None = None
    parent_rep_score: float | None = None


class Derived(BaseModel):
    text_vector: list[float] | None = None
    image_vector: list[float] | None = None
    auto_tags: list[str] = Field(default_factory=list)
    completeness_score: float = 0.0


class Meta(BaseModel):
    content_hash: str | None = None
    media_hash: str | None = None
    enrichment: dict[str, str] = Field(default_factory=dict)
    provenance: dict[str, str] = Field(default_factory=dict)


class CPD(BaseModel):
    """Canonical Product Document — the contract every module speaks."""

    identity: Identity
    scope: Scope
    content: Content
    attributes: list[Attribute] = Field(default_factory=list)
    taxonomy: Taxonomy = Field(default_factory=Taxonomy)
    prices: list[Price] = Field(default_factory=list)
    availability: AvailabilityBlock = Field(default_factory=AvailabilityBlock)
    eligibility: Eligibility = Field(default_factory=Eligibility)
    images: list[Image] = Field(default_factory=list)
    merchandising: Merchandising = Field(default_factory=Merchandising)
    signals: Signals = Field(default_factory=Signals)
    relationships: Relationships = Field(default_factory=Relationships)
    derived: Derived = Field(default_factory=Derived)
    meta: Meta = Field(default_factory=Meta)

    @property
    def doc_id(self) -> str:
        """Composite route key: {tenant}!{site}!{record}. The '!' enables Solr composite routing."""
        record = self.identity.variant_id or self.identity.product_id
        return f"{self.scope.tenant_id}!{self.scope.site_id}!{record}"
