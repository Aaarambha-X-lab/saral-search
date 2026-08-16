"""S10 · Agent readiness — which attributes stop products being recommended.

Not a completeness score. "0.62" tells a merchandiser nothing they can act on;
"`size` is missing from 4,000 products" is one registry-driven import rather
than a year of manual edits.

The market's advice to retailers in 2026 is that agents cannot recommend
products they cannot understand -- prioritise catalogue completeness and
machine-readable data. This is that, named per attribute, on the screen where
someone can do something about it.

🔴 It exists because `GET /readiness` shipped without it. A score reachable only
by API is a silo, and the merchandiser who owns the catalogue could not see it.
"""

from django.contrib.auth.decorators import login_required
from django.shortcuts import render

from csearch.workbench.context import WorkbenchContext
from csearch.workbench.services import services

# A merchandiser report, not a shopper path. Bounded so a large catalogue does
# not time out the screen, and the bound is REPORTED so a partial answer never
# reads as a whole one.
DEFAULT_LIMIT = 500


@login_required
def readiness(request):
    ctx = WorkbenchContext.build(request)
    try:
        limit = max(1, min(5000, int(request.GET.get("limit", DEFAULT_LIMIT))))
    except ValueError:
        limit = DEFAULT_LIMIT

    report = services().readiness_report(ctx.tenant, limit=limit)

    return render(
        request,
        "workbench/readiness.html",
        {
            "ctx": ctx,
            "report": report,
            "limit": limit,
            "active": "readiness",
        },
    )
