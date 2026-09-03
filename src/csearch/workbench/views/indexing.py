"""Indexing & Collections Management view for the Workbench.

Provides operational visibility into Solr collection topologies, active aliases,
document & field counts, Postgres canonical product counts, and orphan fragments.
Allows triggering blue/green verify-before-swap reindexing.
"""

from __future__ import annotations

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.shortcuts import redirect, render
from django.urls import reverse

from csearch.workbench.context import WorkbenchContext
from csearch.workbench.services import services


@login_required
def indexing(request):
    ctx = WorkbenchContext.build(request)
    adapter = services().adapter
    ingest = services().ingest()

    # Active aliases & collections
    try:
        aliases = adapter.aliases()
    except Exception:
        aliases = {}

    # Document counts from Solr for active aliases
    collections_info = []
    for alias, target in sorted(aliases.items()):
        try:
            counts = adapter.field_doc_counts(target)
            total_docs = counts.get("id", 0)
            fields_count = len(counts)
        except Exception:
            total_docs = "unknown"
            fields_count = 0

        collections_info.append(
            {
                "alias": alias,
                "target": target,
                "total_docs": total_docs,
                "fields_count": fields_count,
                "is_active": True,
            }
        )

    # Canonical records in Postgres
    try:
        keys = ingest._store.resolution_keys(ctx.tenant)
        record_count = len(keys)
    except Exception:
        record_count = 0

    orphan_count = ingest.orphan_count(ctx.tenant)

    return render(
        request,
        "workbench/indexing.html",
        {
            "ctx": ctx,
            "aliases": aliases,
            "collections_info": collections_info,
            "record_count": record_count,
            "orphan_count": orphan_count,
            "active": "indexing",
        },
    )


@login_required
def trigger_reindex(request):
    if request.method != "POST":
        return redirect("workbench_indexing")

    ctx = WorkbenchContext.build(request)
    alias = request.POST.get("alias") or f"catalog_{ctx.tenant}_v1"

    try:
        report = services().ingest().reindex(tenant_id=ctx.tenant, alias=alias)
        if report.swapped:
            messages.success(
                request,
                f"Reindex complete! Swapped alias {report.alias} to {report.collection} "
                f"({report.projected} documents verified).",
            )
        else:
            messages.error(
                request,
                f"Reindex aborted: {report.reason or 'Verification failed'}",
            )
    except Exception as exc:
        messages.error(request, f"Reindex error: {exc}")

    return redirect(f"{reverse('workbench_indexing')}?{ctx.query}")
