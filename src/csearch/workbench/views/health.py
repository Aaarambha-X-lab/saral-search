"""S7 · Query Health — what a merchandiser opens on a Monday.

🔴 It leads with the FALLBACK RATE, not the zero-result count the screens spec
was written around. That is a change of mind forced by a measurement, not a
preference:

  Measured on production 2026-08-13, `"zzz-no-such-thing-anywhere"` returned 207
  results with fell_back=yes. With `all_partial` plus fallback, a failing query
  rarely comes back EMPTY -- it comes back FULL OF THE WRONG THINGS. That is
  worse than an empty page, because nobody reports it as broken and no
  zero-result report will ever show it.

The zero-result table is still here, second, because it is the right headline for
a deployment configured with a stricter default.
"""

from datetime import UTC, datetime, timedelta

from django.contrib.auth.decorators import login_required
from django.shortcuts import render

from csearch.workbench.context import WorkbenchContext
from csearch.workbench.services import services

WINDOWS = {"24h": 1, "7d": 7, "30d": 30}


@login_required
def health(request):
    ctx = WorkbenchContext.build(request)
    window = request.GET.get("window", "7d")
    if window not in WINDOWS:
        window = "7d"
    since = datetime.now(UTC) - timedelta(days=WINDOWS[window])

    log = services().query_log
    summary = log.summary(ctx.tenant, since)
    fallbacks = log.fallback_queries(ctx.tenant, since, limit=50)
    zeros = log.zero_result_queries(ctx.tenant, since, limit=50)
    # What WORKS, not only what fails. Without it the screen showed ten broken
    # queries and no way to tell whether they were ten of a hundred or ten of a
    # million.
    top = log.top_queries(ctx.tenant, since, limit=20)

    return render(
        request,
        "workbench/health.html",
        {
            "ctx": ctx,
            "window": window,
            "windows": list(WINDOWS),
            "summary": summary,
            "fallbacks": fallbacks,
            "zeros": zeros,
            "top": top,
            # 🔴 Never rendered as 0. An empty CTR column reads as "nobody
            # clicked", not as "not measured" -- and a merchandiser would act on
            # it. Shown only once capture is on AND has produced data.
            "ctr_available": False,
            "active": "health",
        },
    )
