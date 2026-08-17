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

from csearch.registry.recommend import explain, score_facet
from csearch.workbench.context import WorkbenchContext
from csearch.workbench.services import services

CANDIDATE_PREFIXES = ("attr_s_", "attr_i_", "attr_f_", "attr_b_")
CANDIDATE_FIELDS = ("brand_exact", "primary_category", "availability_s")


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

    concrete, _dynamic, _types = adapter._field_flags(collection)
    fields = sorted(
        name for name in concrete
        if name.startswith(CANDIDATE_PREFIXES) or name in CANDIDATE_FIELDS
    )

    total = 0
    rows = []
    for field in fields:
        try:
            counts = adapter.facet_values(field, collection, min_count=1, limit=1000)
        except Exception:  # noqa: BLE001 -- one bad field must not blank the page
            continue
        if not counts:
            continue
        total = total or sum(counts.values())
        s = score_facet(field, sorted(counts.items(), key=lambda kv: -kv[1]),
                        total or sum(counts.values()))
        rows.append({
            "field": s.field, "score": round(s.score, 3),
            "coverage": s.coverage, "values": s.values,
            "kind": s.facet_kind, "recommended": s.recommended,
            "why": explain(s, total or 1),
        })

    rows.sort(key=lambda r: -r["score"])
    return total, rows
