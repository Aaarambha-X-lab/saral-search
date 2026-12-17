import pathlib
from typing import Annotated

from fastapi import Depends, FastAPI, HTTPException

from csearch.api.security import administrator, git_commit, searcher, services
from csearch.auth.model import Principal, Scope
from csearch.capability import attest
from csearch.capability.contract import query_modes_for
from csearch.capability.declare import CAPABILITIES, SKELETON
from csearch.capability.resolve import PipelineKey
from csearch.capability.tools import product_for_agent
from csearch.model.context import QueryContext
from csearch.model.plan import Filter
from csearch.registry.type_store import AttributeTypeLedger


def register_agent_routes(app: FastAPI) -> None:

    @app.get("/readiness")
    def readiness(
        who: Annotated[Principal, Depends(administrator)],
        limit: int = 500,
    ) -> dict:
        return services().readiness_report(who.tenant_id, limit=limit)

    @app.get("/mcp/tools")
    def list_tools(who: Annotated[Principal, Depends(searcher)]) -> dict:
        return {
            "tools": [
                t.as_dict() for t in services().agent_tools(who.tenant_id)
            ]
        }

    @app.post("/mcp/tools/{tool_name}")
    def call_tool(
        tool_name: str,
        arguments: dict,
        who: Annotated[Principal, Depends(searcher)],
    ) -> dict:
        svc = services()
        known = [t.name for t in svc.agent_tools(who.tenant_id)]
        if tool_name not in known:
            raise HTTPException(
                status_code=404,
                detail=f"no tool named {tool_name!r}; this deployment offers "
                f"{', '.join(known)}",
            )

        ctx = QueryContext.new(
            raw=str(arguments.get("query", "")),
            tenant_id=who.tenant_id,
            site_id=arguments.get("site_id") or "US",
            locale=arguments.get("locale") or "en-US",
        )
        ctx.input.rows = int(arguments.get("limit", 10))
        ctx.input.entitlement_tokens = list(
            arguments.get("entitlement_tokens") or ["public"]
        )
        for name, value in (arguments.get("filters") or {}).items():
            ctx.input.filters.append(Filter(field=name, eq=str(value)))
        if arguments.get("semantic") and svc.embedder is not None:
            ctx.input.query_vector = svc.embedder.embed_query(ctx.input.raw)

        out = svc.pipeline(PipelineKey(who.tenant_id)).run(ctx)
        results = out.output.results
        hits = results.hits if results else []
        return {
            "products": [product_for_agent(h) for h in hits],
            "total": results.total if results else 0,
            "fell_back": out.diag.notes.get("fell_back"),
        }

    @app.get("/capabilities")
    def capabilities(who: Annotated[Principal, Depends(searcher)]) -> dict:
        svc = services()
        resolution = svc.capabilities(PipelineKey(who.tenant_id))
        body = svc.capability_contract(who.tenant_id).as_dict()
        body["query_modes"] = list(query_modes_for(set(resolution.effective)))
        body["capabilities_effective"] = sorted(resolution.effective)
        if who.allows(Scope.ADMIN):
            body["capabilities_unavailable"] = [
                {"name": u.name, "reason": u.reason, "detail": u.detail}
                for u in resolution.unavailable
            ]
        return body

    @app.get("/schema/discovered")
    def schema_discovered(
        who: Annotated[Principal, Depends(administrator)],
    ) -> dict:
        svc = services()
        rows = AttributeTypeLedger(svc.engine).report(who.tenant_id)
        conflicts = [r for r in rows if r["conflict"] is not None]
        return {
            "tenant": who.tenant_id,
            "attributes": rows,
            "conflicts": conflicts,
            "conflict_count": len(conflicts),
            "scope": (
                "value-type projection only; attributes resolved through the "
                "attribute registry carry a stable field and cannot conflict"
            ),
        }

    @app.get("/architecture")
    def architecture(who: Annotated[Principal, Depends(administrator)]) -> dict:
        svc = services()
        key = PipelineKey(who.tenant_id)
        resolution = svc.capabilities(key)
        runner = svc.pipeline(key)

        return {
            "engine": "Anvi/csearch",
            "commit": git_commit(),
            "license": svc.license_attestation.as_dict(),
            "tenant": who.tenant_id,
            "pipeline": {
                "skeleton": [
                    {"slot": slot.name, "core": slot.core} for slot in SKELETON
                ],
                "active": [
                    {
                        "slot": stage.name,
                        "provider": type(stage).__module__
                        + "."
                        + type(stage).__name__,
                    }
                    for stage in runner._stages
                ],
            },
            "capabilities": {
                "declared": sorted(CAPABILITIES),
                "effective": sorted(resolution.effective),
                "unavailable": [
                    {"name": u.name, "reason": u.reason, "detail": u.detail}
                    for u in resolution.unavailable
                ],
            },
            "models": {
                "embedder": svc.model_provenance(svc.settings.model_dir),
                "reranker": svc.model_provenance(svc.settings.reranker_dir),
            },
            "isolation": {
                "mode": "logical_per_tenant_filter",
                "tenant_from": "credential",
                "audit_atomic": True,
            },
            "test_evidence": attest.evidence_summary(
                pathlib.Path("artifacts/test_evidence.json")
            ),
        }
