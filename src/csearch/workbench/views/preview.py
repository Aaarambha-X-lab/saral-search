"""S5 · Preview — what a shopper would see, on a given date, as a given segment.

Answers "on 12 December, for segment test_a, at mens > shoes, what renders?" --
which is how a scheduled campaign and an A/B variant are BOTH verified. One
screen, two features, because in this model they are the same mechanism: the
segment and the date are both triggers.

The side panel is the same resolution component the Inspector uses (S1), not a
reimplementation -- so the two screens cannot disagree about why a page won.
"""

from datetime import UTC

from django.contrib.auth.decorators import login_required
from django.shortcuts import render

from csearch.experience.templates import UnknownTemplateError, default_templates
from csearch.experience.trigger import PageTrigger
from csearch.workbench.context import WorkbenchContext
from csearch.workbench.resolution import parse_nav_state, resolve_for, walk_rows
from csearch.workbench.services import services

# How each widget type is presented in the preview. Behavioural widgets have no
# visual form at all, and saying so is the point: a merchandiser who placed a
# boost and sees nothing rendered should be told it AFFECTS RANKING rather than
# left wondering whether it saved.
BEHAVIOURAL = {"boost_bury", "pinned_products"}


@login_required
def preview(request):
    ctx = WorkbenchContext.build(request)
    page_types = default_templates().names()
    asked = request.GET.get("page_type", "category")
    page_type = asked if asked in page_types else page_types[0]
    nav_state = parse_nav_state(request.GET.get("nav_state", ""))

    # Drafts are excluded by DEFAULT here, matching what a shopper gets. The
    # toggle is opt-in so the screen answers the shopper's question unless
    # someone deliberately asks the merchandiser's one.
    include_drafts = request.GET.get("drafts") == "1"

    trigger = PageTrigger(page_type=page_type, nav_state=nav_state, profile=ctx.profile)
    resolution = resolve_for(
        services().pages,
        ctx.tenant,
        ctx.site,
        trigger,
        ctx.when.astimezone(UTC),
        include_drafts=include_drafts,
    )

    try:
        template = default_templates().get(page_type)
        zone_order = template.zones
    except UnknownTemplateError:
        zone_order = []

    # Zones in TEMPLATE order, not dict order. Two identical previews must look
    # identical; letting storage order decide would move a banner depending on
    # how the JSON happened to serialise.
    zones = []
    page = resolution.page
    for zone in zone_order:
        widgets = list((page.zones if page else {}).get(zone, []))
        zones.append(
            {
                "name": zone,
                "widgets": [
                    {
                        "type": w.get("type"),
                        "payload": w,
                        "behavioural": w.get("type") in BEHAVIOURAL,
                    }
                    for w in widgets
                ],
            }
        )

    return render(
        request,
        "workbench/preview.html",
        {
            "ctx": ctx,
            "page_types": page_types,
            "page_type": page_type,
            "nav_state": ">".join(nav_state),
            "include_drafts": include_drafts,
            "resolution": resolution,
            "rows": walk_rows(resolution, nav_state),
            "zones": zones,
            "page": page,
            # True when the toggle changed the answer -- the merchandiser is
            # looking at something a shopper cannot see, and must be told.
            "showing_unpublished": bool(
                include_drafts and page is not None and page.status.value != "active"
            ),
            "active": "preview",
        },
    )
