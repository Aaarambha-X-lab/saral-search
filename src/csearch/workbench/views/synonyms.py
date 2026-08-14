"""S8 · Synonyms.

SYNONYMS ONLY. The screens spec is explicit that the rules half of S8 may never
be built as specced: pin/bury/boost are already widget types on a page (S4), and
RuleEngine's cross-rule composition contradicts the page model. A rules UI would
teach merchandisers a mental model we are removing.

Synonyms are unaffected by that and genuinely need a screen -- they are the fix
for "customers search for trainers and get nothing", and that fix is worthless if
only an engineer can apply it.
"""

import re

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.shortcuts import redirect, render
from django.urls import reverse
from django.views.decorators.http import require_POST

from csearch.audit.model import Actor
from csearch.rules.model import SynonymSet
from csearch.workbench.context import WorkbenchContext
from csearch.workbench.services import services


def _terms(raw: str) -> list[str]:
    """One term per line. Blank lines dropped -- a trailing newline is a typing
    artefact, and an empty term would expand every query by nothing at query
    cost."""
    return [t.strip() for t in (raw or "").splitlines() if t.strip()]


@login_required
def synonyms(request):
    ctx = WorkbenchContext.build(request)

    # list_all, NOT list_active: a disabled set is invisible to the pipeline, so
    # this is the only place it can be found and switched back on.
    sets = services().synonyms.list_all(ctx.tenant)

    editing = request.GET.get("edit", "")
    current = services().synonyms.get(ctx.tenant, editing) if editing else None

    # Prefill from Query Health (S7 links here for a query that found nothing).
    # The failing query becomes the FIRST term, because the whole point is
    # teaching the system what the shopper meant by it.
    prefill = request.GET.get("q", "").strip()
    # Derive a set id from the query, so arriving from Query Health does not
    # start by asking the merchandiser to invent an identifier. Slugged because
    # the id appears in URLs and audit rows.
    suggested_id = re.sub(r"[^a-z0-9]+", "-", prefill.lower()).strip("-")[:40]

    return render(
        request,
        "workbench/synonyms.html",
        {
            "ctx": ctx,
            "sets": sets,
            "current": current,
            "editing": editing,
            "prefill": prefill,
            "suggested_id": suggested_id,
            "terms_text": "\n".join(current.terms) if current else prefill,
            "active": "synonyms",
        },
    )


@login_required
@require_POST
def save_synonyms(request):
    ctx = WorkbenchContext.build(request)
    set_id = (request.POST.get("set_id") or "").strip()
    if not set_id:
        messages.error(request, "a synonym set needs an id")
        return redirect(f"{reverse('workbench_synonyms')}?{ctx.query()}")

    expansion = request.POST.get("expansion", "equivalent")
    source = (request.POST.get("source") or "").strip() or None

    try:
        synonym_set = SynonymSet(
            set_id=set_id,
            tenant_id=ctx.tenant,
            terms=_terms(request.POST.get("terms", "")),
            expansion=expansion if expansion in ("equivalent", "one_way") else "equivalent",
            source=source,
            enabled=request.POST.get("enabled") == "on",
        )
    except Exception as exc:
        # The model's own rules surface here: an `equivalent` set with one term
        # expands to itself and only costs query time; a `one_way` set with no
        # source has nothing to expand FROM.
        messages.error(request, str(exc))
        return redirect(f"{reverse('workbench_synonyms')}?{ctx.query(edit=set_id)}")

    services().synonyms.put(
        synonym_set, actor=Actor.workbench(request.user.get_username())
    )
    messages.success(
        request,
        f"saved {set_id}"
        + ("" if synonym_set.enabled else " — it is DISABLED and will not expand queries"),
    )
    return redirect(f"{reverse('workbench_synonyms')}?{ctx.query()}")
