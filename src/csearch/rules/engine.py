from csearch.model.context import QueryContext
from csearch.model.plan import Boost, Filter
from csearch.rules.model import Condition, Rule


class RuleEngine:
    """Two-stage by design: `match` reads, `apply` writes.

    Splitting them is not tidiness. If matching and applying were interleaved, a
    rule whose second condition failed would already have applied its first
    effect -- a half-fired rule, which is unexplainable to the merchandiser who
    wrote it and invisible in `diag`.

    RULE PRIORITY (spec 8, open question 4) is decided here: rules arrive
    already ordered by the store, and effects COMPOSE in that order -- two pins
    both apply. The one exception is `redirect`, which short-circuits, because a
    redirect means this result set will never be shown to anyone.
    """

    def __init__(self, rules: list[Rule]) -> None:
        self._rules = rules

    @staticmethod
    def _matches(cond: Condition, ctx: QueryContext) -> bool:
        query = ctx.derived.corrected or ctx.input.raw
        if cond.kind == "always":
            return True
        if cond.kind == "query_is":
            return query == cond.value
        if cond.kind == "query_contains":
            return bool(cond.value) and cond.value in query
        if cond.kind == "filter_active":
            return any(f.field == cond.field for f in (ctx.plan.filters if ctx.plan else []))
        return False

    def match(self, ctx: QueryContext) -> list[Rule]:
        """Stage one. Reads conditions, touches nothing.

        A rule with no conditions matches everything -- `all([])` is True. That
        is intentional: an unconditional rule is a legitimate merchandiser tool,
        and `Condition(kind="always")` says the same thing explicitly.
        """
        return [
            r
            for r in self._rules
            if r.enabled and all(self._matches(c, ctx) for c in r.conditions)
        ]

    def apply(self, ctx: QueryContext, matched: list[Rule]) -> QueryContext:
        """Stage two. Mutates only ctx.plan, ctx.output.redirect and ctx.diag."""
        for rule in matched:
            fired = False
            for effect in rule.effects:
                if effect.kind == "redirect":
                    ctx.output.redirect = effect.target
                    ctx.diag.rules_fired.append(rule.rule_id)
                    return ctx
                if effect.kind == "pin":
                    ctx.plan.elevate_ids.extend(effect.doc_ids)
                elif effect.kind == "bury":
                    ctx.plan.exclude_ids.extend(effect.doc_ids)
                elif effect.kind == "filter":
                    ctx.plan.filters.append(Filter(field=effect.field, eq=effect.value))
                elif effect.kind == "boost":
                    ctx.plan.boosts.append(
                        Boost(
                            field=effect.field,
                            value=effect.value or "",
                            factor=effect.factor,
                        )
                    )
                fired = True
            if fired:
                ctx.diag.rules_fired.append(rule.rule_id)
        return ctx
