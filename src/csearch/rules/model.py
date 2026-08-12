from typing import Any, Literal

from pydantic import BaseModel, Field, model_validator

ConditionKind = Literal["query_is", "query_contains", "filter_active", "always"]
EffectKind = Literal["pin", "bury", "filter", "redirect", "boost", "content"]


class Condition(BaseModel):
    """Declarative and cheap to evaluate.

    Stage one of the engine only ever reads these -- no effect is applied while
    matching, so a rule whose second condition fails is never half-applied.
    """

    kind: ConditionKind
    value: str | None = None
    field: str | None = None


class Effect(BaseModel):
    """What a matched rule does to the plan.

    Every effect validates its own required arguments. An effect that silently
    does nothing is worse than an error: the merchandiser sees no pin, and no
    reason why.
    """

    kind: EffectKind
    doc_ids: list[str] = Field(default_factory=list)
    field: str | None = None
    value: str | None = None
    target: str | None = None
    factor: float = 1.0
    # Zones and styles. A zone is a named region of the results page; a style
    # is how the content renders in it. Both ride the same rule engine as pins,
    # so a merchandiser who can pin a product can already place a banner.
    zone: str | None = None
    style: str = "banner"
    payload: dict[str, Any] = Field(default_factory=dict)

    @model_validator(mode="after")
    def _required_arguments(self) -> "Effect":
        if self.kind in ("pin", "bury") and not self.doc_ids:
            raise ValueError(f"a {self.kind!r} effect requires doc_ids")
        if self.kind == "redirect" and not self.target:
            raise ValueError("a 'redirect' effect requires a target")
        if self.kind == "filter" and not (self.field and self.value):
            raise ValueError("a 'filter' effect requires both field and value")
        if self.kind == "boost" and not self.field:
            raise ValueError("a 'boost' effect requires a field")
        if self.kind == "content":
            # Both are required: content with no zone has nowhere to render, and
            # an empty payload renders an empty box. Either would fail silently.
            if not self.zone:
                raise ValueError("a 'content' effect requires a zone")
            if not self.payload:
                raise ValueError("a 'content' effect requires a payload")
        return self


class SynonymSet(BaseModel):
    """Merchandiser-managed synonyms, applied QUERY-SIDE.

    Query-side, not index-side, and that is the whole design decision:

    - Index-side synonyms live in the analysis chain, so every edit needs a full
      reindex. A merchandiser cannot fix "customers search for trainers and get
      nothing" without a rebuild, which in practice means it never gets fixed.
    - Query-side expansion takes effect on the next query, from a store the
      merchandiser owns.

    The price, stated honestly: query-side expansion is weaker on multi-word
    synonyms (the classic "sea biscuit" problem, where a phrase must be
    recognised before it can be replaced) and it broadens recall, which costs
    precision. Multi-word terms are quoted here so they stay phrases, but a
    catalogue that needs heavy multi-word synonymy should revisit index-side.
    """

    set_id: str
    tenant_id: str
    terms: list[str]
    # "equivalent": any term finds all the others. "one_way": `source` finds the
    # terms, but none of them finds `source`.
    expansion: Literal["equivalent", "one_way"] = "equivalent"
    source: str | None = None
    enabled: bool = True

    @model_validator(mode="after")
    def _usable(self) -> "SynonymSet":
        if self.expansion == "equivalent" and len(self.terms) < 2:
            raise ValueError(
                "an 'equivalent' synonym set needs at least two terms; one term "
                "expands to itself and only costs query time"
            )
        if self.expansion == "one_way" and not self.source:
            raise ValueError("a 'one_way' synonym set requires a source term")
        return self


class Rule(BaseModel):
    """A (QueryContext) -> QueryContext transformation, expressed as data.

    This is the shape every pipeline stage already has, which is why rules can
    live outside the engine entirely -- and why they survive an engine swap,
    something an in-engine rule layer could never offer (spec 6).
    """

    rule_id: str
    tenant_id: str
    conditions: list[Condition] = Field(default_factory=list)
    effects: list[Effect] = Field(default_factory=list)
    priority: int = 100
    enabled: bool = True
    # Rule priority composition -- spec 8, Q4. Effects COMPOSE by default; a
    # rule marked exclusive wins within its GROUP, so no lower-priority rule in
    # the same group applies after it. `exclusive` without a `group` degrades to
    # normal composition rather than silently blocking everything.
    group: str | None = None
    exclusive: bool = False
