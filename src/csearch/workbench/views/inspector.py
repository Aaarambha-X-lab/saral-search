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
from csearch.workbench.services import services

# What the merchandiser should DO about each verdict. The screen's entire value
# is that these differ: a single "not applicable" message is exactly the
# confusion it exists to remove.
ADVICE = {
    "absent": "no page here — create one",
    "draft": "a page exists but was never published — publish it",
    "expired": "its end date has passed — extend or archive it",
    "not_yet": "its start date is in the future",
    "archived": "deliberately retired — not a mistake",
    "exact_skipped": "an exact-only page, which does not apply at this depth",
    "matched": "RENDERS",
    "never_reached": "the walk stopped above this — nothing to fix here",
}

# Verdicts that mean "a page exists here". The tree and the inspector both need
# to know whether a row links to an EDIT or a CREATE.
EXISTS = {"draft", "expired", "not_yet", "archived", "exact_skipped", "matched"}


def parse_nav_state(raw: str) -> tuple[str, ...]:
    """`a > b > c` in any spacing, to ("a", "b", "c").

    Empty segments are dropped rather than preserved: a trailing ">" is a typing
    artefact, and an empty segment would produce a trigger key that matches
    nothing and explains nothing.
    """
    return tuple(part for part in raw.replace(" ", "").split(">") if part)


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

    rows = [
        {
            "key": c.key,
            "depth": c.depth,
            "verdict": c.verdict,
            "advice": ADVICE.get(c.verdict, c.verdict),
            "exists": c.verdict in EXISTS,
            # The nav_state this candidate stands for, so a row can link to the
            # tree and the editor at that exact node.
            "nav_state": ">".join(nav_state[: c.depth]),
        }
        for c in resolution.considered
    ]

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
