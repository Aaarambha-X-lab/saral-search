"""Cross-encoder reranking of the retrieved pool.

MEASURED before being wired, per the project rule that a ranking change must
move nDCG@10 or it is not a change worth making:

    fusion rrf (baseline)   nDCG@10 0.533     9.3 ms/query
    rrf + rerank@25         nDCG@10 0.569    82.5 ms/query   (+0.035)

+0.035 is three times the gain fusion itself earned (+0.010), so it is worth
having. It also costs ~9x the latency ON APPLE SILICON; VPS3 has 4 CPU cores and
no GPU, so production is materially worse. That is why this is OPT-IN per request
and off by default -- a deployment should choose to pay for it.

Cost is LINEAR in pool depth, so depth is a latency dial rather than a detail.
25 is the default because 25 is what was measured; deeper was not, and a number
nobody measured is not a default.
"""

from csearch.model.context import QueryContext


class RerankStage:
    """Reorders the pool. Never widens, filters or drops it.

    Runs AFTER retrieve, so it reorders what was found rather than changing what
    was found -- facet counts, `total` and guided navigation all describe the
    match set and must survive untouched.
    """

    name = "rerank"

    def __init__(self, reranker=None, depth: int = 25) -> None:
        self._reranker = reranker
        self._depth = depth

    def run(self, ctx: QueryContext) -> QueryContext:
        results = ctx.output.results
        if self._reranker is None or not ctx.input.rerank or results is None:
            return ctx
        if len(results.hits) < 2:
            # Nothing to reorder, and scoring one document costs a full model
            # invocation for an ordering that cannot change.
            return ctx

        # 🔴 PINNED DOCUMENTS ARE NOT RERANKED.
        #
        # A pin is a merchandiser's explicit instruction. A model that reordered
        # it would silently overrule a human decision, and the merchandiser would
        # see their pin "not working" with nothing in any log to explain it.
        # Pins keep their positions; the model reorders everything else beneath
        # them.
        pinned = list(ctx.plan.elevate_ids) if ctx.plan else []
        pinned_set = set(pinned)
        head = [h for h in results.hits if h.doc_id in pinned_set]
        tail = [h for h in results.hits if h.doc_id not in pinned_set]

        # Only the top `depth` of the tail is scored. Beyond it the pool is
        # ordered by fusion, which is what the measurement compared against.
        window, remainder = tail[: self._depth], tail[self._depth :]
        texts = [self._text_of(hit) for hit in window]

        try:
            scores = self._reranker.score(ctx.input.raw, texts)
        except Exception as exc:
            # Degrade to the fusion order rather than fail the search. A model
            # that cannot load is a capability problem, not a reason for a
            # shopper to see an error -- and the diag note says it happened, so
            # it does not degrade silently.
            ctx.diag.notes["rerank_error"] = str(exc)
            return ctx

        # Attach the score before sorting. It is an LTR feature and the stage
        # used to discard it the moment it had finished ordering by it -- the
        # cross-encoder is 154ms per query, so recomputing it over historical
        # impressions is not an option.
        for hit, score in zip(window, scores, strict=True):
            hit.rerank_score = score

        ranked = [h for _, h in sorted(
            zip(scores, window, strict=True), key=lambda pair: -pair[0]
        )]
        results.hits = head + ranked + remainder

        note = {
            "depth": self._depth,
            "scored": len(window),
            "pinned_preserved": len(head),
        }
        # 🔴 The pool IS `rows`: this stage reorders what retrieval returned and
        # cannot fetch more. So asking for fewer rows than the rerank depth
        # quietly buys less than the measurement promised -- the +0.035 was
        # measured over a pool of 25, and reranking 10 documents cannot pull a
        # better one up from rank 18.
        #
        # Said in diag rather than silently: under-delivering a ranking feature
        # while reporting success is precisely the failure this codebase keeps
        # paying for. The default rows (24) is ~the measured depth, so the
        # default configuration is honest.
        if len(tail) < self._depth:
            note["shallow_pool"] = (
                f"only {len(tail)} candidates to score for depth {self._depth}; "
                "request more rows to get the measured benefit"
            )
        ctx.diag.notes["rerank"] = note
        return ctx

    @staticmethod
    def _text_of(hit) -> str:
        """The text the model reads.

        A pool whose titles are missing would silently rerank empty strings --
        producing an arbitrary order that looks like a working reranker. Falls
        back through the fields a projection might carry.
        """
        fields = hit.fields or {}
        for key in ("title_en", "title"):
            value = fields.get(key)
            if value:
                return str(value)
        raw = fields.get("display_min_s")
        if raw:
            import json

            try:
                return json.loads(raw).get("title", "") or ""
            except (ValueError, TypeError):
                return ""
        return ""
