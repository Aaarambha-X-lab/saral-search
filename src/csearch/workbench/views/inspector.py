"""S1 · Resolution Inspector -- "why is this page showing?"

Read-only. Shows every candidate the resolver considered, in order, with a
verdict on each and what to DO about it. Endeca never explained itself; this is
the screen that does.
"""

from datetime import UTC

from django.contrib.auth.decorators import login_required
from django.shortcuts import redirect, render
from django.urls import reverse

from csearch.experience.resolver import PageResolver
from csearch.experience.templates import default_templates
from csearch.experience.trigger import PageTrigger
from csearch.workbench.context import WorkbenchContext
from csearch.workbench.resolution import parse_nav_state, walk_rows
from csearch.workbench.services import services


@login_required
def home(request):
    target = reverse("workbench_inspector")
    query = request.GET.urlencode()
    return redirect(f"{target}?{query}" if query else target)


@login_required
def inspector(request):
    ctx = WorkbenchContext.build(request)
    page_types = default_templates().names()

    asked = request.GET.get("page_type", "category")
    page_type = asked if asked in page_types else page_types[0]
    nav_state = parse_nav_state(request.GET.get("nav_state", ""))

    trigger = PageTrigger(page_type=page_type, nav_state=nav_state, profile=ctx.profile)
    resolution = PageResolver(services().pages).resolve(
        ctx.tenant, ctx.site, trigger, ctx.when.astimezone(UTC)
    )

    # The SAME component S5's side panel uses -- the screens spec asks for that
    # explicitly, so the two cannot disagree about why a page won.
    rows = walk_rows(resolution, nav_state)

    return render(
        request,
        "workbench/inspector.html",
        {
            "ctx": ctx,
            "page_types": page_types,
            "page_type": page_type,
            "nav_state": ">".join(nav_state),
            "resolution": resolution,
            "rows": rows,
            "active": "inspector",
        },
    )
