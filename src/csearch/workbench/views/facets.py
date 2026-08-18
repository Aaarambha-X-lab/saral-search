"""S11 · Facet recommendations, next to what the registry actually does.

The differentiator, from `2026-08-15-attribute-registry-design.md`: auto-faceting
exists elsewhere (Constructor, Bloomreach) as a black box, and a merchandiser
asking *"why is Material showing and Finish not?"* gets no answer.

🔴 Not a standalone report. The whole value is the THREE-WAY comparison on one
screen -- what the recommender says, what the registry is configured to do, and
where they disagree. A recommendation page that cannot be checked against the
live configuration is an opinion; next to it, it is a work item.
"""

from django.contrib.auth.decorators import login_required
from django.shortcuts import render

from csearch.registry.recommend import (
    candidate_fields,
    explain,
    recommend_facets,
)
from csearch.workbench.context import WorkbenchContext
from csearch.workbench.services import services


@login_required
def facets(request):
    ctx = WorkbenchContext.build(request)
    svc = services()

    # What the registry is configured to facet TODAY.
    policy = svc.registry.policy_for(ctx.tenant)
    configured = set(policy.facet_fields)

    total, rows = _score_candidates(svc, ctx.tenant)

    # The three-way comparison. Agreement is the boring case; the two
    # disagreements are the reason the screen exists.
    recommended = {r["field"] for r in rows if r["recommended"]}
    missing = sorted(recommended - configured)      # recommended, not configured
    unexpected = sorted(configured - recommended)   # configured, not recommended

    return render(request, "workbench/facets.html", {
        "ctx": ctx, "rows": rows, "total": total,
        "configured": sorted(configured),
        "missing": missing, "unexpected": unexpected,
        "active": "facets",
    })


def _score_candidates(svc, tenant: str):
    """Facet counts from the live index, scored by the shared recommender."""
    adapter = svc.adapter
    collection = svc.settings.collection

    # Luke, NOT the schema. `attr_s_material` is an instance of a dynamic
    # pattern, so a schema read cannot see it -- and product attributes are the
    # entire subject of this screen. Luke also carries the per-field DOCUMENT
    # count, which is the only correct basis for coverage.
    docs_by_field = adapter.field_doc_counts(collection)
    fields = candidate_fields(list(docs_by_field))

    # ONE request for every candidate. A real catalogue yields ~333 of them, and
    # a query each would be 333 round trips over the whole index -- the screen
    # would look like it had hung.
    try:
        counts_by_field = adapter.facet_values_many(fields, collection,
                                                    min_count=1, limit=1000)
    except Exception:  # noqa: BLE001 -- a broken facet must not blank the page
        counts_by_field = {}

    # The corpus size, taken as the widest field's document count -- not a sum
    # of facet counts, which truncates.
    total = max((docs_by_field.get(f, 0) for f in counts_by_field), default=0)

    # recommend_facets, not score_facet per field: redundancy is a CROSS-field
    # property and per-field scoring recommended `brand_exact` and its
    # `attr_s_brand` mirror both.
    rows = [
        {
            "field": s.field, "score": round(s.score, 3),
            "coverage": s.coverage, "values": s.values,
            "kind": s.facet_kind, "recommended": s.recommended,
            "duplicate_of": s.duplicate_of,
            "why": explain(s, total or 1),
        }
        for s in recommend_facets(counts_by_field, total or 1, docs_by_field)
    ]
    return total, rows
