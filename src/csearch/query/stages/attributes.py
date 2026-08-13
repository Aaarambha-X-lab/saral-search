from csearch.model.context import QueryContext
from csearch.model.plan import Filter
from csearch.query.attributes import resolve


class AttributeResolveStage:
    """Rescues a query whose words are spelling variants of catalogue values.

    Runs AFTER retrieve and only on ZERO results -- the same trigger as the
    speller, and for the same reason: a query that found products is not one to
    second-guess. It then re-runs retrieval with the resolved value as a filter.

    This is the scaling answer to "who writes the synonyms". Nobody does. The
    vocabulary is discovered from the index's own facet values, so a colour,
    size or material that arrives in tomorrow's feed is resolvable on tomorrow's
    first query, with no rule and no deploy.
    """

    name = "attributes"

    def __init__(self, adapter, collection: str, embedder, vocabularies,
                 known_terms: set[str]) -> None:
        self._adapter = adapter
        self._collection = collection
        self._embedder = embedder
        self._vocabularies = vocabularies
        self._known = known_terms

    def run(self, ctx: QueryContext) -> QueryContext:
        results = ctx.output.results
        if results is None or results.total > 0 or self._embedder is None:
            return ctx
        if not self._vocabularies or ctx.plan is None:
            return ctx

        query = ctx.derived.corrected or ctx.input.raw
        resolved = []
        for token in query.split():
            hit = resolve(token, self._vocabularies, self._embedder, self._known)
            if hit:
                resolved.append(hit)
        if not resolved:
            return ctx

        # Resolved terms become FILTERS, and the remaining words stay as the
        # query. "blackish shoes" becomes shoes filtered to colour Black, which
        # is what was asked for -- rewriting it into a text query would leave
        # relevance to chance.
        plan = ctx.plan.model_copy(deep=True)
        plan.filters.extend(Filter(field=r.field, eq=r.value) for r in resolved)
        remaining = [t for t in query.split()
                     if not any(r.term == t for r in resolved)]
        if plan.strategies:
            if remaining:
                plan.strategies[0] = plan.strategies[0].model_copy(
                    update={"query": " ".join(remaining)}
                )
            else:
                # Nothing textual is left: the attributes ARE the query. Leaving
                # the original text in place searched for "blackish" AND
                # filtered to colour Black, which is still zero -- the stage
                # then gave up silently and the feature looked dead.
                plan.strategies = []

        retried = self._adapter.query(plan, self._collection)
        if retried.total == 0:
            # The rescue found nothing either. Leaving the original empty result
            # is more honest than showing an unrelated filtered set.
            return ctx

        ctx.plan = plan
        ctx.output.results = retried
        # Explainable, always: a merchandiser must be able to see that the
        # engine reinterpreted the query, and what it decided.
        ctx.diag.notes["attribute_resolution"] = [
            f"{r.term} -> {r.field}: {r.value} ({r.score:.2f})" for r in resolved
        ]
        return ctx
