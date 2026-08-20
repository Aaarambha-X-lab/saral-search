from csearch.model.plan import Fusion, Hit, ResultSet

RRF_K = 60


def _rrf_scores(results: ResultSet, weight: float) -> dict[str, float]:
    """Reciprocal rank fusion. Uses RANK, never score.

    That is the entire point. Lexical scores are unbounded and cosine similarity
    is 0-1, so any additive combination of raw scores is dominated by whichever
    branch happens to have the larger scale -- and that scale changes with the
    corpus, so the bug would appear in production and not in tests.
    """
    return {
        hit.doc_id: weight / (RRF_K + rank)
        for rank, hit in enumerate(results.hits, start=1)
    }


def _weighted_scores(results: ResultSet, weight: float) -> dict[str, float]:
    """Raw score times weight. Only sound when both branches are on a comparable
    scale -- normalise before trusting this, or prefer RRF."""
    return {hit.doc_id: weight * hit.score for hit in results.hits}


def fuse(lexical: ResultSet, vector: ResultSet, fusion: Fusion) -> ResultSet:
    """Merge the two retrieval branches in the application layer.

    This exists because Solr resolves `rq={!rerank}` and `sort` by keeping the
    rerank and silently discarding the sort (spec 3.5). Running the branches
    separately and merging here is what lets the Endeca sort stack and semantic
    ranking both survive.

    Facets come from the LEXICAL branch only: it defines the match domain, so
    its counts are the ones a category page should show. Merging the vector
    branch's facets would report counts for a set the user never asked for.
    """
    if fusion.mode == "rrf":
        score_of = _rrf_scores
    elif fusion.mode == "weighted":
        score_of = _weighted_scores
    else:
        raise ValueError(f"unknown fusion mode {fusion.mode!r}")

    scores: dict[str, float] = {}
    for doc_id, score in score_of(lexical, fusion.lexical).items():
        scores[doc_id] = scores.get(doc_id, 0.0) + score
    for doc_id, score in score_of(vector, fusion.vector).items():
        scores[doc_id] = scores.get(doc_id, 0.0) + score

    # Lexical wins on field conflicts: it is the branch carrying facets and the
    # sort stack, so its view of a document is the one the page is built from.
    fields = {h.doc_id: h.fields for h in vector.hits}
    fields.update({h.doc_id: h.fields for h in lexical.hits})

    # Branch provenance, kept so an impression can record WHERE a document came
    # from and not merely where it ended up. Read off the same hit lists the
    # scoring above walked, so it cannot disagree with the fusion it describes.
    #
    # Absent from a branch means None, not zero -- see Hit for why that
    # distinction is load-bearing rather than fussy.
    lex_by_doc = {
        h.doc_id: (rank, h.score) for rank, h in enumerate(lexical.hits, start=1)
    }
    vec_by_doc = {
        h.doc_id: (rank, h.score) for rank, h in enumerate(vector.hits, start=1)
    }

    # doc_id breaks score ties so the order is deterministic across requests.
    ordered = sorted(scores.items(), key=lambda kv: (-kv[1], kv[0]))

    # `total` means "documents that MATCH", not "documents returned".
    #
    # It used to be len(scores), which is the size of the fused PAGE. Measured on
    # production 2026-08-13: "ceiling fan" reported 79 results with semantic off
    # and 36 with it on -- 24 lexical hits + 24 vector hits - 12 overlap -- so
    # turning semantic on appeared to lose two thirds of the catalogue. Each
    # branch's own `total` is Solr's numFound and is not page-bounded, so
    # comparing len(scores) against them was comparing two different quantities.
    #
    # The TRUE union is unknowable without a third query: the branches overlap by
    # an unknown amount beyond the pages we fetched. So this is a documented
    # LOWER BOUND -- at least the larger branch, and never fewer than we actually
    # return. It errs low, which is the safe direction: claiming results that
    # cannot be paged to is worse than understating.
    total = max(lexical.total, vector.total, len(scores))

    return ResultSet(
        hits=[
            Hit(
                doc_id=d,
                score=s,
                fields=fields.get(d, {}),
                lexical_rank=lex_by_doc.get(d, (None, None))[0],
                lexical_score=lex_by_doc.get(d, (None, None))[1],
                vector_rank=vec_by_doc.get(d, (None, None))[0],
                vector_score=vec_by_doc.get(d, (None, None))[1],
            )
            for d, s in ordered
        ],
        total=total,
        facets=lexical.facets,
    )
