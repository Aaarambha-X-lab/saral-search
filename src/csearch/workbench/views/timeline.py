"""S6 · Schedule timeline — the tree cannot show time.

Several pages at different depths may be scheduled to overlap, and which one
renders on a given day is not something a hierarchy can display. This screen is
not a separate report: its scrubber sets the context bar's `as-of`, so S1, S2 and
S5 all move with it. That is the point.
"""

from datetime import UTC, timedelta

from django.contrib.auth.decorators import login_required
from django.shortcuts import render

from csearch.experience.templates import default_templates
from csearch.workbench.context import WorkbenchContext
from csearch.workbench.services import services

RANGES = {"30d": 30, "90d": 90, "1y": 365}


@login_required
def timeline(request):
    ctx = WorkbenchContext.build(request)
    page_types = default_templates().names()
    asked = request.GET.get("page_type", "category")
    page_type = asked if asked in page_types else page_types[0]

    span = request.GET.get("span", "90d")
    if span not in RANGES:
        span = "90d"
    days = RANGES[span]

    # Centred on `as-of`, not on today: the whole screen exists to answer "what
    # happens around THAT date", and a window fixed to now would make a future
    # campaign invisible at exactly the moment someone is checking it.
    centre = ctx.when.astimezone(UTC)
    start = centre - timedelta(days=days // 2)
    end = centre + timedelta(days=days // 2)
    total_seconds = (end - start).total_seconds()

    pages = [
        p
        for p in services().pages.list_all(ctx.tenant, ctx.site)
        if p.trigger.page_type == page_type
    ]

    rows = []
    for page in sorted(pages, key=lambda p: (p.trigger.depth, p.trigger.key())):
        page_start = page.start_time or start
        page_end = page.end_time or end
        # Entirely outside the window: not drawn, rather than drawn as a
        # zero-width sliver that looks like a rendering bug.
        if page_end < start or page_start > end:
            continue
        visible_start = max(page_start, start)
        visible_end = min(page_end, end)
        rows.append(
            {
                "key": page.trigger.key(),
                "nav_state": ">".join(page.trigger.nav_state),
                "profile": page.trigger.profile,
                "status": page.status.value,
                "start_time": page.start_time,
                "end_time": page.end_time,
                "always": page.start_time is None and page.end_time is None,
                "offset_pct": 100.0 * (visible_start - start).total_seconds() / total_seconds,
                "width_pct": max(
                    0.5,  # never zero -- a one-day campaign must still be clickable
                    100.0 * (visible_end - visible_start).total_seconds() / total_seconds,
                ),
                # Is this page live at the currently selected as-of?
                "live_now": page.is_live_at(centre),
            }
        )

    return render(
        request,
        "workbench/timeline.html",
        {
            "ctx": ctx,
            "page_types": page_types,
            "page_type": page_type,
            "span": span,
            "spans": list(RANGES),
            "rows": rows,
            "start": start,
            "end": end,
            "centre": centre,
            # Where the "now" marker sits, always mid-window by construction.
            "centre_pct": 50.0,
            "active": "timeline",
        },
    )
