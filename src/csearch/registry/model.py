"""Attribute definitions, governed, separate from the documents carrying values.

Why a registry and not per-document booleans
--------------------------------------------
`Attribute` on the canonical document already carries `facetable`, `searchable`
and `is_variant_axis`. **Nothing read any of them** -- a merchandiser could mark
an attribute non-facetable and watch it keep faceting. The capability manifest
reported all three as reaching the index, which was itself wrong: a boolean
cannot be traced by value, and the manifest was matching values.

Per-document flags are the wrong shape anyway. Attribute policy is a property of
the CATALOGUE, not of one product: `colour` is either facetable for this tenant's
apparel category or it is not, and answering that per document means 4,998
answers that can disagree. The catalogue puts a real commerce SKU at ~110
universal attributes plus 20-45 per vertical, so five verticals is 250-400
definitions. That is a registry.

The scale rule
--------------
🔴 An attribute may not be projected until its behaviour at 1M SKUs is decided.
`max_cardinality` and `projection` exist to make that decision data rather than
a code review: `inventory_by_location` projected naively is one dynamic field
per store, which at 1,000 stores and 1M SKUs is a billion docValues fields.
"""

from __future__ import annotations

from enum import StrEnum

from pydantic import BaseModel, Field, model_validator


class AttrType(StrEnum):
    STRING = "string"
    INT = "int"
    FLOAT = "float"
    BOOL = "bool"
    TEXT = "text"


class FacetKind(StrEnum):
    NONE = "none"
    TERMS = "terms"
    RANGE = "range"
    HIERARCHICAL = "hierarchical"
    SWATCH = "swatch"


class FacetOrder(StrEnum):
    COUNT = "count"
    ALPHA = "alpha"
    MANUAL = "manual"


# Solr dynamic-field prefix per type. The mapper used to pick this inline, which
# meant the registry and the projection could disagree about where a value lands.
_PREFIX = {
    AttrType.STRING: "attr_s_",
    AttrType.INT: "attr_i_",
    AttrType.FLOAT: "attr_f_",
    AttrType.BOOL: "attr_b_",
    AttrType.TEXT: "attr_t_",
}


class AttributeDef(BaseModel):
    """One governed attribute, for one tenant."""

    tenant_id: str
    key: str

    display_name: dict[str, str] = Field(default_factory=dict)
    data_type: AttrType = AttrType.STRING
    unit: str | None = None

    # Applicability. Empty means "everywhere" -- a deliberate default, because a
    # registry that requires every attribute to enumerate its categories is a
    # registry nobody fills in.
    product_types: list[str] = Field(default_factory=list)
    category_paths: list[str] = Field(default_factory=list)

    # Behaviour. THESE ARE THE FLAGS THAT NOTHING USED TO READ.
    searchable: bool = False
    search_weight: float = 1.0
    filterable: bool = True
    facetable: bool = False
    sortable: bool = False
    displayable: bool = True

    facet_kind: FacetKind = FacetKind.NONE
    facet_order: FacetOrder = FacetOrder.COUNT
    facet_limit: int = 10

    is_variant_axis: bool = False

    # 🔴 The scale rule. `projection` is how an attribute says it must NOT be
    # projected one-field-per-value.
    projection: str = "direct"  # direct | aggregated | excluded
    max_cardinality: int | None = None

    enabled: bool = True

    @model_validator(mode="after")
    def _refuse_silently_broken_policy(self) -> AttributeDef:
        """The workbench refuses configuration that looks set and does nothing;
        so does this. Each of these renders as a working attribute and behaves
        as an absent one, which is the failure nobody reports."""
        if self.facetable and self.facet_kind is FacetKind.NONE:
            raise ValueError(
                f"attribute {self.key!r} is facetable with facet_kind=none, so it "
                "would be offered as a facet and render nothing"
            )
        if self.searchable and self.search_weight <= 0:
            raise ValueError(
                f"attribute {self.key!r} is searchable with weight "
                f"{self.search_weight}, which excludes it from the query it was "
                "marked searchable for"
            )
        if self.facetable and self.facet_limit <= 0:
            raise ValueError(
                f"attribute {self.key!r} has facet_limit={self.facet_limit}, so "
                "the facet renders zero values"
            )
        if self.data_type is AttrType.TEXT and (self.facetable or self.sortable):
            raise ValueError(
                f"attribute {self.key!r} is analysed text; faceting or sorting on "
                "it groups by TOKEN, not by value, which is never what was meant"
            )
        return self

    @property
    def solr_field(self) -> str:
        return f"{_PREFIX[self.data_type]}{self.key}"

    def applies_to(self, product_type: str | None,
                   category_paths: list[str] | None = None) -> bool:
        """Empty applicability means universal. Anything else is an allow-list."""
        if not self.enabled:
            return False
        if self.product_types and product_type not in self.product_types:
            return False
        if self.category_paths:
            if not set(self.category_paths) & set(category_paths or []):
                return False
        return True


class AttributePolicy(BaseModel):
    """The resolved answer for one product: which attributes apply, and how.

    Lane A step 8. Built once per product from the registry, then consumed by
    step 11 (policy-driven mapping), so the projection cannot disagree with what
    a merchandiser configured.
    """

    definitions: dict[str, AttributeDef] = Field(default_factory=dict)

    def for_key(self, key: str) -> AttributeDef | None:
        return self.definitions.get(key)

    @property
    def facet_fields(self) -> list[str]:
        """What the navigation stage should offer, in a stable order.

        Ordering by (-limit, key) rather than insertion order matters: a facet
        list that reshuffles between requests makes a refinement panel jump
        under the shopper's cursor.
        """
        chosen = [d for d in self.definitions.values()
                  if d.facetable and d.projection != "excluded"]
        return [d.solr_field for d in sorted(chosen, key=lambda d: (-d.facet_limit, d.key))]

    @property
    def search_fields(self) -> dict[str, float]:
        return {
            d.solr_field: d.search_weight
            for d in self.definitions.values()
            if d.searchable and d.projection != "excluded"
        }

    @property
    def variant_axes(self) -> list[str]:
        return sorted(d.key for d in self.definitions.values() if d.is_variant_axis)
