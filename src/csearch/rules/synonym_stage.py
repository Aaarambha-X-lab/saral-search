from csearch.model.context import QueryContext
from csearch.rules.synonyms import expand_query


class SynonymStage:
    """Expands the query using merchandiser-managed synonyms.

    Runs AFTER parse (it needs the normalised query, or 'TRAINERS' would never
    match a lowercase synonym term) and BEFORE retrieve.

    Writes to `derived.expanded` rather than overwriting `derived.corrected`, so
    diagnostics can still show what the shopper actually typed after
    normalisation. An expansion changes what MatchAll means -- (a OR b) is one
    clause where a and b would have been two -- so it is recorded in diag rather
    than applied invisibly.
    """

    name = "synonyms"

    def __init__(self, store) -> None:
        self._store = store

    def run(self, ctx: QueryContext) -> QueryContext:
        query = ctx.derived.corrected or ctx.input.raw
        expanded = expand_query(
            query,
            self._store.list_active(ctx.input.tenant_id),
            # MatchAll requires explicit operators or the expansion returns
            # zero -- see rules/synonyms.py. all_partial starts as all.
            require_all=ctx.input.match_mode in ("all", "all_partial"),
        )
        if expanded != query:
            ctx.derived.expanded = expanded
            ctx.diag.notes["synonyms_expanded"] = True
        return ctx
