"""S3 · Page Editor (Lego) and S4 · widget configuration.

The template is the baseplate and the business snaps widgets into slots. Invalid
widget/slot combinations must be IMPOSSIBLE, not merely rejected: the palette
offers only what the focused zone allows.

The palette is an affordance, not a control. `save` re-checks every widget
against the template server-side, because a hidden option in a form is hidden
from the honest user only.
"""

import json

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.http import JsonResponse
from django.shortcuts import redirect, render
from django.urls import reverse
from django.views.decorators.http import require_POST

from csearch.audit.model import Actor
from csearch.experience.model import Page, PageStatus
from csearch.experience.registry import default_registry
from csearch.experience.templates import UnknownTemplateError, default_templates
from csearch.experience.trigger import PageTrigger
from csearch.model.context import QueryContext
from csearch.workbench.context import WorkbenchContext
from csearch.workbench.forms import field_specs, widget_form_class
from csearch.workbench.services import services
from csearch.workbench.views.inspector import parse_nav_state


def _trigger(request, ctx) -> PageTrigger:
    """The trigger being edited, from the query string.

    `profile` comes from the context bar, so editing "the test_a variant of
    mens>shoes" is the same act as viewing it -- one piece of state, not two.
    """
    page_types = default_templates().names()
    asked = request.GET.get("page_type") or request.POST.get("page_type") or "category"
    raw_nav = request.GET.get("nav_state", request.POST.get("nav_state", ""))
    return PageTrigger(
        page_type=asked if asked in page_types else page_types[0],
        nav_state=parse_nav_state(raw_nav),
        profile=ctx.profile,
        match_mode=(
            request.POST.get("match_mode") or request.GET.get("match_mode") or "partial"
        ),
    )


def _widget_label(payload: dict) -> str:
    """A one-line summary for a widget chip in a zone.

    Type alone is not enough: a zone holding three banners needs to say which is
    which, and `boost_bury ×2` was the screens spec's own example of a chip that
    tells a merchandiser nothing.
    """
    kind = payload.get("type", "?")
    for key in ("headline", "title", "field"):
        if payload.get(key):
            return f"{kind}: {payload[key]}"
    if payload.get("doc_ids"):
        return f"{kind}: {len(payload['doc_ids'])} product(s)"
    return kind


@login_required
def editor(request):
    ctx = WorkbenchContext.build(request)
    trigger = _trigger(request, ctx)

    try:
        template = default_templates().get(trigger.page_type)
    except UnknownTemplateError as exc:
        return render(
            request,
            "workbench/editor_no_template.html",
            {"ctx": ctx, "error": str(exc)},
            status=404,
        )

    page = services().pages.get_by_trigger(ctx.tenant, ctx.site, trigger)

    zones = []
    for zone in template.zones:
        widgets = list((page.zones if page else {}).get(zone, []))
        zones.append(
            {
                "name": zone,
                "allowed": template.allows(zone),
                "widgets": [
                    {
                        "index": i,
                        "payload": w,
                        "label": _widget_label(w),
                        "json": json.dumps(w),
                    }
                    for i, w in enumerate(widgets)
                ],
            }
        )

    # Zones a stored page uses that the template does not declare. A template
    # edit can strand widgets, and silently dropping them on the next save would
    # delete a merchandiser's work without saying so.
    orphaned = sorted(set(page.zones if page else {}) - set(template.zones))

    return render(
        request,
        "workbench/editor.html",
        {
            "ctx": ctx,
            "trigger": trigger,
            "nav_state": ">".join(trigger.nav_state),
            "page": page,
            "exists": page is not None,
            "template": template,
            "zones": zones,
            "orphaned": orphaned,
            "page_types": default_templates().names(),
            "statuses": [s.value for s in PageStatus],
            "widget_types": default_registry().names(),
            # Derived from the pydantic models, never hand-written in JS.
            "schemas_json": json.dumps(field_specs()),
            "zones_json": json.dumps(
                {z["name"]: z["allowed"] for z in zones}
            ),
            "active": "editor",
        },
    )


@login_required
@require_POST
def save(request):
    """Build the page, then hand it to PageService.

    Never `pages.put()` -- that would bypass cartridge validation, which is the
    defect this whole piece of work started by fixing. tests/test_single_write_path.py
    fails if anyone reintroduces it.
    """
    ctx = WorkbenchContext.build(request)
    trigger = _trigger(request, ctx)
    template = default_templates().get(trigger.page_type)

    try:
        zones = json.loads(request.POST.get("zones") or "{}")
    except json.JSONDecodeError:
        messages.error(request, "the editor sent malformed zone data; nothing was saved")
        return redirect(_back(ctx, trigger))

    if not isinstance(zones, dict):
        messages.error(request, "the editor sent malformed zone data; nothing was saved")
        return redirect(_back(ctx, trigger))

    # SERVER-SIDE zone/widget check. The palette hides disallowed types, which
    # stops an honest mistake; this stops everything else. A hidden <option> is
    # hidden from the browser, not from a request.
    for zone, widgets in zones.items():
        if zone not in template.zones:
            messages.error(
                request,
                f"zone {zone!r} is not part of the {trigger.page_type} template",
            )
            return redirect(_back(ctx, trigger))
        allowed = set(template.allows(zone))
        for widget in widgets:
            kind = (widget or {}).get("type")
            if kind not in allowed:
                messages.error(
                    request,
                    f"{kind!r} is not allowed in zone {zone!r}; "
                    f"allowed: {', '.join(sorted(allowed)) or 'nothing'}",
                )
                return redirect(_back(ctx, trigger))

    status = request.POST.get("status", PageStatus.DRAFT.value)
    if status not in {s.value for s in PageStatus}:
        status = PageStatus.DRAFT.value

    page = Page(
        tenant_id=ctx.tenant,
        site_id=ctx.site,
        trigger=trigger,
        zones={z: w for z, w in zones.items() if w},
        status=PageStatus(status),
        start_time=_parse_dt(request.POST.get("start_time")),
        end_time=_parse_dt(request.POST.get("end_time")),
    )

    try:
        services().page_service.save(page, actor=Actor.workbench(request.user.get_username()))
    except Exception as exc:
        # The merchandiser's input is what is wrong, and the message names the
        # zone and index -- "a cartridge is invalid" is not actionable on a page
        # carrying twenty.
        messages.error(request, str(exc))
        return redirect(_back(ctx, trigger))

    messages.success(
        request,
        f"saved {trigger.key()} as {status}"
        + ("" if status == PageStatus.ACTIVE.value else " — it is NOT live"),
    )
    return redirect(_back(ctx, trigger))


@login_required
@require_POST
def delete(request):
    ctx = WorkbenchContext.build(request)
    trigger = _trigger(request, ctx)
    services().page_service.delete(
        ctx.tenant, ctx.site, trigger, actor=Actor.workbench(request.user.get_username())
    )
    messages.success(request, f"deleted {trigger.key()}")
    return redirect(
        f"{reverse('workbench_tree')}?{ctx.query(page_type=trigger.page_type)}"
    )


@login_required
def picker(request):
    """The product picker behind every `doc_ids` field.

    Runs the SAME pipeline `POST /search` runs. A picker with its own retrieval
    path would show products that do not appear on the page it is configuring --
    and a merchandiser typing `acme!US!B07X3Y6B1V` by hand is the failure mode
    that kills the migration, so this is not a nicety.
    """
    ctx = WorkbenchContext.build(request)
    term = (request.GET.get("q") or "").strip()
    if not term:
        return JsonResponse({"results": []})

    from csearch.capability.resolve import PipelineKey

    svc = services()
    query = QueryContext.new(raw=term, tenant_id=ctx.tenant, site_id=ctx.site)
    query.input.rows = 20
    try:
        out = svc.pipeline(PipelineKey(ctx.tenant)).run(query)
    except Exception as exc:
        # A picker that 500s takes the whole editor down with it. Report the
        # failure in the panel instead, so the rest of the page still saves.
        return JsonResponse({"results": [], "error": str(exc)}, status=200)

    results = out.output.results
    hits = results.hits if results else []
    return JsonResponse(
        {
            "total": results.total if results else 0,
            "results": [
                {
                    "doc_id": hit.doc_id,
                    # title_en is the indexed field; `title` is what a
                    # non-English projection would carry. Falling through both
                    # rather than picking one means the picker still shows
                    # something on a Spanish catalogue.
                    "title": hit.fields.get("title_en")
                    or hit.fields.get("title")
                    or "(no title)",
                    "image": hit.fields.get("image_url"),
                }
                for hit in hits
            ],
        }
    )


def _back(ctx, trigger) -> str:
    """Where a save returns to.

    reverse(), not a literal "/editor/". The workbench is MOUNTED at /workbench,
    and Django derives that prefix from the ASGI root_path -- so a hard-coded
    path 404s in the real deployment while passing every test that drives Django
    directly. That is exactly how this was found: green tests, dead buttons.
    """
    return (
        reverse("workbench_editor")
        + "?"
        + ctx.query(page_type=trigger.page_type, nav_state=">".join(trigger.nav_state))
    )


def _parse_dt(raw):
    """`datetime-local` inputs have no timezone. They are read as UTC, which is
    what the rest of the system stores; a naive value would raise inside
    is_live_at when compared against an aware one."""
    from datetime import UTC, datetime

    raw = (raw or "").strip()
    if not raw:
        return None
    try:
        parsed = datetime.fromisoformat(raw)
    except ValueError:
        return None
    return parsed if parsed.tzinfo else parsed.replace(tzinfo=UTC)


# Imported by the editor template to render the S4 form for a focused widget.
def widget_form(widget_type: str):
    return widget_form_class(widget_type)()
