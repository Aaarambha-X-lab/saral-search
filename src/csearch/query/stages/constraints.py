"""When a query returns nothing, say WHICH constraint emptied it.

The resolution inspector answers "why is this page showing?" for merchandisers.
This answers "why is nothing showing?" for agents -- and it is the difference
between an agent abandoning a shopper and completing a sale at a slightly
different size.

Agent queries are constraint-heavy: "waterproof hiking boots under £150, size 10,
ships by Friday". When those cannot all be satisfied, every platform returns zero
results, and the agent either gives up or retries blindly. Neither helps.

Three restraints, each with a cost behind it
--------------------------------------------
**It fires ONLY on zero results.** Paying N extra queries on every successful
search to explain a failure that did not happen is how a good idea becomes a
latency regression. Same trigger and same placement as SpellStage.

**Counts are REAL, never estimated.** Each relaxation is an actual query. An
estimate that is wrong sends the agent to a dead end, and it does not come back
to check.

**HARD constraints are never offered.** Prescription, age, hazmat, region and
entitlements are non-overridable. Offering to relax one is offering to break the
law, and an agent would take the offer.
"""

from __future__ import annotations

from dataclasses import dataclass, field

from csearch.model.context import QueryContext

# Injected from the credential or non-overridable by law. Offering to relax one
# of these is offering to break a rule the customer is bound by.
HARD = frozenset({
    "tenant_id", "site_id", "entitlement_tokens",
    "attr_b_prescription_required", "attr_b_hazmat", "attr_i_min_age",
})


@dataclass
class Relaxation:
    field_name: str
    would_return: int


@dataclass
class ConstraintDiagnosis:
    binding: str | None = None
    eliminated: dict[str, int] = field(default_factory=dict)
    relaxations: dict[str, Relaxation] = field(default_factory=dict)

    def as_dict(self) -> dict:
        return {
            "binding": self.binding,
            "eliminated": self.eliminated,
            "relaxations": {k: v.would_return for k, v in self.relaxations.items()},
        }


class ConstraintStage:
    """Diagnoses an empty result set, one constraint at a time."""

    name = "constraints"

    def __init__(self, adapter, collection: str) -> None:
        self._adapter = adapter
        self._collection = collection

    def run(self, ctx: QueryContext) -> QueryContext:
        results = ctx.output.results
        if results is None or results.total > 0:
            return ctx  # nothing to explain, and nothing to pay for
        if ctx.plan is None:
            return ctx

        client_filters = [f for f in ctx.plan.filters if f.field not in HARD]
        if not client_filters:
            # Zero results with no refinements is a vocabulary problem, which is
            # the speller's job. Saying "no constraint is binding" would be true
            # and useless.
            return ctx

        diagnosis = ConstraintDiagnosis()
        for candidate in client_filters:
            kept = [f for f in ctx.plan.filters if f is not candidate]
            probe = ctx.plan.model_copy(update={"filters": kept, "rows": 0})
            try:
                total = self._adapter.query(probe, self._collection).total
            except Exception:  # noqa: BLE001 -- a diagnosis must not fail a search
                continue
            diagnosis.relaxations[candidate.field] = Relaxation(
                field_name=candidate.field, would_return=total)
            # How many this constraint removed: what it would have returned
            # alone, minus what actually came back (zero).
            diagnosis.eliminated[candidate.field] = total

        if diagnosis.relaxations:
            # The BINDING constraint is the one whose removal returns the most.
            # Relaxing it is the cheapest thing the agent can offer the shopper.
            diagnosis.binding = max(
                diagnosis.relaxations.values(),
                key=lambda r: r.would_return).field_name

        ctx.diag.notes["constraints"] = diagnosis.as_dict()
        return ctx
