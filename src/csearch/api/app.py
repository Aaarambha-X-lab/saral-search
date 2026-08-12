from typing import Annotated

from fastapi import Depends, FastAPI, Header, HTTPException
from sqlalchemy import inspect, text

from csearch.api.config import Settings
from csearch.api.deps import Services
from csearch.api.schemas import (
    HealthResponse,
    RuleRequest,
    SearchRequest,
    SearchResponse,
    SynonymRequest,
)
from csearch.model.context import QueryContext
from csearch.rules.model import Rule, SynonymSet

_services: Services | None = None


def services() -> Services:
    global _services
    if _services is None:
        _services = Services(Settings())
    return _services


def tenant(x_tenant_id: Annotated[str | None, Header()] = None) -> str:
    """Tenancy, from a header only.

    ⚠️ THIS IS A PLACEHOLDER FOR REAL AUTHENTICATION. `X-Tenant-Id` must be set
    by a gateway that has already authenticated the caller, and must never be
    accepted from the public internet -- anyone who can set it can read and
    write any tenant's data. Replace with a verified token claim before this is
    exposed anywhere real.
    """
    if not x_tenant_id:
        raise HTTPException(status_code=400, detail="X-Tenant-Id header is required")
    return x_tenant_id


def create_app() -> FastAPI:
    app = FastAPI(title="saral-search", version="0.1.0")

    @app.get("/health", response_model=HealthResponse)
    def health() -> HealthResponse:
        """Actually probes its dependencies.

        A health check that returns 200 without touching Postgres or Solr tells
        you the process is running, which you already knew from the fact that it
        answered.

        `SELECT 1` is not enough either. Measured: the database had ZERO tables
        while the service answered searches with HTTP 200 -- PipelineRunner
        records a stage exception in diag and keeps going, so merchandising
        silently did nothing while everything looked healthy. So this checks the
        SCHEMA it actually needs, not merely that a connection can be opened.
        """
        svc = services()
        required = {"fragments", "rules", "synonyms"}
        try:
            with svc.engine.connect() as conn:
                conn.execute(text("SELECT 1"))
            missing = required - set(inspect(svc.engine).get_table_names())
            pg_ok = not missing
        except Exception:
            missing = required
            pg_ok = False
        try:
            svc.adapter.terms("title_en", svc.settings.collection, limit=1)
            solr_ok = True
        except Exception:
            solr_ok = False
        return HealthResponse(
            postgres=pg_ok,
            solr=solr_ok,
            semantic=svc.embedder is not None,
            collection=svc.settings.collection,
            missing_tables=sorted(missing),
        )

    @app.post("/search", response_model=SearchResponse)
    def search(
        req: SearchRequest, tenant_id: Annotated[str, Depends(tenant)]
    ) -> SearchResponse:
        svc = services()
        ctx = QueryContext.new(
            raw=req.q, tenant_id=tenant_id, site_id=req.site_id, locale=req.locale
        )
        ctx.input.match_mode = req.match_mode
        ctx.input.sort_stack = list(req.sort_stack)
        ctx.input.entitlement_tokens = list(req.entitlement_tokens)

        # Only embed when semantic search was asked for. The embedding costs
        # ~2.4 ms, which is small but not free, and a lexical-only deployment
        # should not pay it on every query.
        if req.semantic and svc.embedder is not None:
            ctx.input.query_vector = svc.embedder.embed_query(req.q)

        out = svc.pipeline().run(ctx)
        results = out.output.results
        return SearchResponse(
            total=results.total if results else 0,
            layout=out.output.layout,
            refinements=[r.model_dump() for r in out.output.refinements],
            did_you_mean=out.output.did_you_mean,
            redirect=out.output.redirect,
            diag={
                "tenant": tenant_id,
                "stages": out.diag.stages,
                "rules_fired": out.diag.rules_fired,
                "notes": out.diag.notes,
            },
        )

    # ---------- merchandiser API ----------

    @app.put("/rules/{rule_id}", status_code=204)
    def put_rule(
        rule_id: str, req: RuleRequest, tenant_id: Annotated[str, Depends(tenant)]
    ) -> None:
        """Validation happens HERE, at write time.

        An invalid effect stored now would fail at query time, on someone else's
        request, with no clue which rule caused it. Effect's own validators run
        during request parsing, so a pin with no doc_ids is a 422 to the
        merchandiser who wrote it.
        """
        services().rules.put(
            Rule(rule_id=rule_id, tenant_id=tenant_id, **req.model_dump())
        )

    @app.get("/rules")
    def list_rules(tenant_id: Annotated[str, Depends(tenant)]) -> list[dict]:
        return [r.model_dump() for r in services().rules.list_active(tenant_id)]

    @app.get("/rules/{rule_id}")
    def get_rule(rule_id: str, tenant_id: Annotated[str, Depends(tenant)]) -> dict:
        rule = services().rules.get(tenant_id, rule_id)
        if rule is None:
            raise HTTPException(status_code=404, detail=f"no rule {rule_id!r}")
        return rule.model_dump()

    @app.delete("/rules/{rule_id}", status_code=204)
    def delete_rule(rule_id: str, tenant_id: Annotated[str, Depends(tenant)]) -> None:
        """Disables rather than deletes.

        A merchandiser who turns a rule off usually wants it back next season,
        and an audit trail of what was live matters more than a tidy table.
        """
        svc = services()
        rule = svc.rules.get(tenant_id, rule_id)
        if rule is None:
            raise HTTPException(status_code=404, detail=f"no rule {rule_id!r}")
        rule.enabled = False
        svc.rules.put(rule)

    @app.put("/synonyms/{set_id}", status_code=204)
    def put_synonyms(
        set_id: str, req: SynonymRequest, tenant_id: Annotated[str, Depends(tenant)]
    ) -> None:
        services().synonyms.put(
            SynonymSet(set_id=set_id, tenant_id=tenant_id, **req.model_dump())
        )

    @app.get("/synonyms")
    def list_synonyms(tenant_id: Annotated[str, Depends(tenant)]) -> list[dict]:
        return [s.model_dump() for s in services().synonyms.list_active(tenant_id)]

    return app


app = create_app()
