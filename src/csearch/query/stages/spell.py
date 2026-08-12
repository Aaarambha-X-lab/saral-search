from csearch.model.context import QueryContext
from csearch.query.spell import Vocabulary, suggest_query


class SpellStage:
    """Offers a Did-You-Mean. Runs AFTER retrieve, because the trigger is zero
    results -- not spelling.

    Two deliberate restraints:

    - It only fires when the search found NOTHING. Suggesting a correction for a
      query that returned results tells the shopper their working search was
      wrong, which is both annoying and usually incorrect: catalogues are full
      of odd-looking terms that are spelled exactly right.
    - It never rewrites the query. Silent auto-correction leaves a shopper
      unable to search for what they actually typed, with no way to say "no, I
      meant that". Suggest, and let them choose.
    """

    name = "spell"

    def __init__(self, vocabulary: Vocabulary) -> None:
        self._vocab = vocabulary

    def run(self, ctx: QueryContext) -> QueryContext:
        results = ctx.output.results
        if results is None or results.total > 0:
            return ctx
        query = ctx.derived.corrected or ctx.input.raw
        suggestion = suggest_query(query, self._vocab)
        if suggestion:
            ctx.output.did_you_mean = suggestion
            ctx.diag.notes["did_you_mean"] = suggestion
        return ctx
