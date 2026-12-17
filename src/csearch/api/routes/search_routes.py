import time
import uuid
from datetime import UTC, datetime
from typing import Annotated

from fastapi import Depends, FastAPI, Query

from csearch.api.schemas import (
    SearchRequest,
    SearchResponse,
    SuggestItem,
    SuggestResponse,
)
from csearch.api.security import check_site, requires, searcher, services
from csearch.auth.model import Principal
from csearch.capability.resolve import PipelineKey
from csearch.events.impressions import Impression, ScoredDoc
from csearch.model.context import QueryContext
from csearch.model.plan import Filter
from csearch.observe.querylog import QueryRecord


def _model_version(resolution) -> str:
    """Stable ranker identifier derived from EFFECTIVE capabilities."""
    parts = ["rrf"]
    if "semantic" in resolution.effective:
        parts.append("semantic")
    if "rerank" in resolution.effective:
        parts.append("rerank")
    return "+".join(parts)


def _parse_request_filters(raw_filters: dict) -> list[Filter]:
    """Translate storefront filter dictionary into engine-agnostic Filter items."""
    filters: list[Filter] = []
    for k, v in raw_filters.items():
        if not v:
            continue
        if isinstance(v, str) and v.startswith("[") and v.endswith("]") and " TO " in v:
            parts = v[1:-1].split(" TO ")
            lo = float(parts[0]) if parts[0] != "*" else None
            hi = float(parts[1]) if parts[1] != "*" else None
            filters.append(Filter(field=k, gte=lo, lte=hi))
        elif isinstance(v, str) and ("," in v or "|" in v):
            sep = "," if "," in v else "|"
            tokens = [t.strip() for t in v.split(sep) if t.strip()]
            if len(tokens) > 1:
                filters.append(Filter(field=k, any=tokens))
            elif tokens:
                filters.append(Filter(field=k, eq=tokens[0]))
        else:
            filters.append(Filter(field=k, eq=v))
    return filters


def register_search_routes(app: FastAPI) -> None:
    @app.post("/search", response_model=SearchResponse)
    def search(
        req: SearchRequest, who: Annotated[Principal, Depends(searcher)]
    ) -> SearchResponse:
        check_site(who, req.site_id)
        svc = services()
        ctx = QueryContext.new(
            raw=req.q, tenant_id=who.tenant_id, site_id=req.site_id, locale=req.locale
        )
        ctx.input.match_mode = req.match_mode
        ctx.input.rerank = req.rerank
        ctx.input.page_type = req.page_type
        ctx.input.nav_state = tuple(req.nav_state)
        ctx.input.profile = req.profile
        ctx.input.context = dict(req.context)
        ctx.input.sort_stack = list(req.sort_stack)
        ctx.input.entitlement_tokens = list(req.entitlement_tokens)
        ctx.input.rows = req.rows
        ctx.input.start = req.start
        ctx.input.filters = _parse_request_filters(req.filters)

        if req.facet_fields is not None:
            ctx.input.facet_fields = list(req.facet_fields)
            ctx.diag.notes["facet_source"] = "request"
        else:
            try:
                configured = svc.registry.policy_for(who.tenant_id).facet_fields
            except Exception as exc:  # noqa: BLE001 -- faceting must not fail a search
                configured = []
                ctx.diag.notes["facet_registry_error"] = str(exc)
            if configured:
                ctx.input.facet_fields = configured
                ctx.diag.notes["facet_source"] = "registry"
            else:
                ctx.diag.notes["facet_source"] = "fallback_default"

        try:
            declared = svc.registry.policy_for(who.tenant_id).search_fields
        except Exception as exc:  # noqa: BLE001 -- must not fail a search
            declared = None
            ctx.diag.notes["search_registry_error"] = str(exc)
        if declared:
            ctx.input.search_fields = declared

        if req.semantic and svc.embedder is not None:
            ctx.input.query_vector = svc.embedder.embed_query(req.q)

        query_id = uuid.uuid4().hex
        key = PipelineKey(who.tenant_id)
        res = svc.capabilities(key)
        started = time.monotonic()
        router = svc.experiment_router_for(who.tenant_id)
        if router is not None:
            session_id = (
                req.context.get("session_id")
                or req.profile
                or req.context.get("user_id")
            )
            out = router.run(ctx, session_id=session_id)
        else:
            out = svc.pipeline(key).run(ctx)
        results = out.output.results
        latency_ms = int((time.monotonic() - started) * 1000)

        notes = out.diag.notes
        svc.query_log.record(
            QueryRecord(
                tenant_id=who.tenant_id,
                site_id=req.site_id,
                query=req.q,
                match_mode=str(notes.get("match_mode", req.match_mode or "")),
                fell_back=bool(notes.get("match_fallback")),
                result_count=results.total if results else 0,
                page_matched=(notes.get("page_resolution") or {}).get("matched"),
                latency_ms=latency_ms,
                key_id=who.key_id,
            )
        )

        if "signals" in res.effective:
            pinned = set(out.plan.elevate_ids) if out.plan else set()
            svc.impressions.record(
                Impression(
                    query_id=query_id,
                    at=datetime.now(UTC),
                    tenant_id=who.tenant_id,
                    site_id=req.site_id,
                    query=req.q,
                    match_mode=str(notes.get("match_mode", req.match_mode or "")),
                    fell_back=bool(notes.get("match_fallback")),
                    page=req.start // req.rows if req.rows else 0,
                    rows=req.rows,
                    model_version=_model_version(res),
                    rules_applied=tuple(out.diag.rules_fired),
                    docs=tuple(
                        ScoredDoc(
                            doc_id=h.doc_id,
                            position=i,
                            score=h.score,
                            lexical_score=h.lexical_score,
                            lexical_rank=h.lexical_rank,
                            vector_score=h.vector_score,
                            vector_rank=h.vector_rank,
                            rerank_score=h.rerank_score,
                            pinned=h.doc_id in pinned,
                        )
                        for i, h in enumerate(results.hits if results else [], start=1)
                    ),
                )
            )

        return SearchResponse(
            query_id=query_id,
            total=results.total if results else 0,
            layout=out.output.layout,
            refinements=[r.model_dump() for r in out.output.refinements],
            did_you_mean=out.output.did_you_mean,
            redirect=out.output.redirect,
            diag={
                "tenant": who.tenant_id,
                "stages": out.diag.stages,
                "rules_fired": out.diag.rules_fired,
                "notes": out.diag.notes,
                "capabilities": {
                    "effective": sorted(res.effective),
                    "suppressed": [
                        {"name": u.name, "reason": u.reason}
                        for u in res.unavailable
                    ],
                },
            },
        )

    @app.get("/suggest", response_model=SuggestResponse)
    def suggest(
        q: str,
        who: Annotated[Principal, Depends(searcher)],
        site_id: str | None = None,
        entitlement_tokens: Annotated[list[str] | None, Query()] = None,
        limit: int = 8,
    ) -> SuggestResponse:
        check_site(who, site_id)
        items = services().suggester().suggest(
            q,
            tenant_id=who.tenant_id,
            entitlement_tokens=list(entitlement_tokens or ["public"]),
            site_id=site_id,
            limit=limit,
        )
        return SuggestResponse(
            suggestions=[SuggestItem(text=i.text, doc_id=i.doc_id) for i in items]
        )

    @app.get(
        "/recommend/{doc_id:path}", dependencies=[Depends(requires("recommend"))]
    )
    def recommend(
        doc_id: str,
        who: Annotated[Principal, Depends(searcher)],
        limit: int = 5,
    ) -> dict:
        results = services().recommender(who.tenant_id).similar(
            who.tenant_id, doc_id, limit=limit
        )
        return {
            "recommendations": [
                {
                    "doc_id": r.doc_id,
                    "score": r.score,
                    "reason": r.reason.value,
                    "why": r.explanation,
                }
                for r in results
            ]
        }
