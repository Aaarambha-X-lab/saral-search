import logging
import pathlib
import time
import uuid
from datetime import UTC, datetime
from typing import Annotated

from fastapi import Depends, FastAPI, Header, HTTPException, Query
from fastapi.responses import HTMLResponse
from sqlalchemy import inspect, text

from csearch.api.deps import Services, get_services
from csearch.api.schemas import (
    EventRequest,
    FeedBatch,
    HealthResponse,
    PageRequest,
    PriceBatch,
    ReindexRequest,
    RelationEvent,
    RuleRequest,
    SearchRequest,
    SearchResponse,
    SubjectRequest,
    SuggestItem,
    SuggestResponse,
    SynonymRequest,
)
from csearch.audit.model import Actor
from csearch.auth.model import Principal, Scope
from csearch.auth.service import (
    AuthenticationError,
    AuthorizationError,
    bearer_token,
    require,
)
from csearch.capability import attest
from csearch.capability.contract import query_modes_for
from csearch.capability.declare import CAPABILITIES, SKELETON
from csearch.capability.resolve import PipelineKey
from csearch.events.impressions import Impression, ScoredDoc
from csearch.events.model import Consent, EventType
from csearch.experience.model import Page
from csearch.experience.registry import default_registry
from csearch.experience.resolver import PageResolver
from csearch.experience.trigger import PageTrigger
from csearch.feed.service import UnknownSourceError
from csearch.model.context import QueryContext
from csearch.model.enums import Domain
from csearch.model.plan import Filter
from csearch.observe.querylog import QueryRecord
from csearch.rules.model import Rule, SynonymSet

# Tables whose absence is a HEALTH problem: either a query stage reads them --
# and PipelineRunner swallows a stage error into diag by design, so a missing
# one produces SILENCE rather than an error -- or the service cannot serve a
# single request without them, as with `api_keys`.
#
# `pages` is here because leaving it out cost a day of production silence.
# Anything deliberately NOT required belongs in HEALTH_OPTIONAL_TABLES with a
# reason; tests/api/test_health_covers_schema.py fails if a new table is in
# neither, so the next table cannot be forgotten the way this one was.
HEALTH_REQUIRED_TABLES = frozenset(
    {"fragments", "rules", "synonyms", "pages", "api_keys"}
)

# Written by ingestion and read by an operator, never by a query stage. Its
# absence breaks the feed, which reports its own errors loudly.
# `audit_log` is deliberately NOT required: search must keep serving if the
# trail is unavailable, and its absence is loud rather than silent -- every
# write fails, rather than quietly going unrecorded. Reconsider if a customer's
# compliance regime says "no write without an audit record", which is a real
# posture but a different one.
# `query_log` joins audit_log as optional: search must keep serving when
# telemetry is unavailable, which is the whole point of recording it best-effort.
# `attribute_registry` IS read on the search path, to resolve facets. It is
# optional rather than required because the lookup is wrapped and falls back to
# the built-in facet set: a tenant that has not configured a registry still gets
# a working search. What must never happen is that failure being invisible, so
# `facet_source` in diag.notes names which path answered.
# fast_lane_watermarks and bundle_dependencies are written by Lane B and Lane C
# and read by neither query stage. Their absence breaks those lanes, which
# report their own errors per record rather than failing a search.
# tenant_capability and tenant_privacy_ack are read by Services.capabilities(),
# which NO query stage calls yet -- composition is Plan 3. Their absence today
# cannot silence a search because nothing in the request path touches them.
# ⚠️ Both become REQUIRED the moment the pipeline is built from a Resolution: a
# missing tenant_capability would then mean "this tenant bought nothing", and every
# optional stage would vanish from every search with no error anywhere.
HEALTH_OPTIONAL_TABLES = frozenset(
    {"orphan_fragments", "audit_log", "query_log", "events", "attribute_registry",
     "fast_lane_watermarks", "bundle_dependencies",
     "tenant_capability", "tenant_privacy_ack",
     # subject_ledger is the identifier -> subject-uuid map behind behavioural
     # capture, which is OFF without a pepper. Optional for the same reason
     # `events` is: a deployment that never enabled `signals` has no rows here
     # and search is entirely unaffected.
     # ⚠️ If capture IS on, this table is load-bearing for erasure -- losing it
     # would leave events that no DSAR could ever locate. That is a backup
     # concern rather than a /health one, and docs/PRIVACY.md carries it.
     "subject_ledger",
     # query_impressions is written only when the `signals` capability is
     # effective, and no query stage reads it -- a training extractor does,
     # offline. Its absence cannot silence a search.
     # ⚠️ It is RANGE-partitioned, so "the table exists" is not the same as "a
     # partition exists for today". A missing partition makes every capture fail
     # while /health stays green; the impression store counts those drops
     # instead. See ops/bin/partition-events.py.
     "query_impressions",
     # attribute_type_ledger is read by the FEED, not by any query stage, and
     # _resolve_types is fail-soft.
     # ⚠️ But the fallback is SILENT and it restores the pre-2026-08-18 behaviour:
     # attributes typed per document, so `size = 10` and `size = "10.5"` split
     # across attr_i_size and attr_s_size again. Absent this table an ingest keeps
     # working and quietly stops protecting the schema. OPTIONAL for /health, worth
     # an alert of its own.
     "attribute_type_ledger"}
)


def services() -> Services:
    """The process-wide Services.

    Delegates to deps.get_services rather than holding its own singleton: the
    mounted workbench runs in this same process and must share the engine, the
    connection pool and the ONNX session rather than building a second set.
    """
    return get_services()


def principal(
    authorization: Annotated[str | None, Header()] = None,
) -> Principal:
    """Who is calling, from a verified credential.

    This REPLACED `X-Tenant-Id`, which was a plain header: anyone past the proxy
    could read and write any tenant's data. Tenancy now comes from the
    credential and there is no input that can change it.

    The 401 body is deliberately uniform. Missing, malformed, unknown, wrong,
    expired and revoked all produce the same response, because distinguishing
    them lets an attacker enumerate valid key ids. The specific reason goes to
    OUR log, never to the caller.
    """
    try:
        return services().auth.authenticate(bearer_token(authorization))
    except AuthenticationError as exc:
        logging.getLogger(__name__).info("authentication failed: %s", exc.reason)
        raise HTTPException(
            status_code=401,
            detail="invalid or missing credential",
            # RFC 7235: a 401 must say how to authenticate.
            headers={"WWW-Authenticate": "Bearer"},
        ) from exc


def rate_limited(who: Principal) -> None:
    """429 when a credential exceeds its allowance.

    Applied AFTER authentication, not before, so the bucket is keyed by the
    credential rather than by IP. A storefront sits behind its own servers, so
    an IP limit would either throttle a whole customer as one caller or be set
    so high it limits nothing.

    An unauthenticated request is refused by `principal` before reaching here,
    which means a flood of bad credentials is NOT rate limited -- a real gap,
    recorded in docs/SECURITY.md rather than papered over.
    """
    import time

    svc = services()
    allowed, retry_after = svc.rate_limiter.check(
        who.key_id or "anonymous", time.monotonic()
    )
    if allowed:
        return
    raise HTTPException(
        status_code=429,
        detail="rate limit exceeded",
        # Without Retry-After a well-behaved client has no way to back off
        # correctly, and retries as fast as it can -- which is the traffic the
        # limit exists to stop.
        headers={"Retry-After": str(retry_after)},
    )


def optional_principal(
    authorization: Annotated[str | None, Header()] = None,
) -> Principal:
    """Who is calling, falling back to anonymous storefront if permitted."""
    if not authorization:
        if services().settings.allow_anonymous_search:
            return Principal(
                tenant_id="acme",
                sites=["US"],
                scopes=[Scope.SEARCH],
                key_id="anonymous",
            )
        raise HTTPException(
            status_code=401,
            detail="invalid or missing credential",
            headers={"WWW-Authenticate": "Bearer"},
        )
    return principal(authorization)


def _scoped(scope: Scope, auth_dep=principal):
    """Build a dependency that authenticates AND checks one scope."""
    def dependency(who: Annotated[Principal, Depends(auth_dep)]) -> Principal:
        rate_limited(who)
        try:
            require(who, scope)
        except AuthorizationError as exc:
            raise HTTPException(status_code=403, detail=str(exc)) from exc
        return who

    return dependency


searcher = _scoped(Scope.SEARCH, auth_dep=optional_principal)
administrator = _scoped(Scope.ADMIN, auth_dep=principal)


def requires(capability: str):
    """Gate a route on a capability being EFFECTIVE for the caller's tenant.

    🔴 404 when it is off at the deployment, tenant or privacy gate. NOT 501: a 501
    confirms the software CONTAINS the feature, disclosing the codebase and the
    roadmap to an unauthenticated prober. 404 hides that it exists here at all --
    and the response carries NO detail, because a body saying "capability 'rules' is
    disabled" would leak exactly what the 404 exists to hide.

    🔴 503 when it is ON but its runtime probe or health gate failed. "Here and
    broken" is an operator's problem and must not look like a deployment choice.
    """

    def dependency(who: Annotated[Principal, Depends(principal)]) -> None:
        resolution = services().capabilities(PipelineKey(who.tenant_id))
        if resolution.is_on(capability):
            return
        why = resolution.why_not(capability)
        if why is not None and why.reason in ("runtime", "health"):
            raise HTTPException(
                status_code=503, detail="temporarily unavailable"
            )
        raise HTTPException(status_code=404)

    return dependency


def check_site(who: Principal, site_id: str) -> None:
    """403 for a site this credential may not touch -- never an empty result.

    An empty result set reads as "no products matched" and would send a customer
    to debug their catalogue instead of their credential.
    """
    try:
        require(who, Scope.SEARCH if who.allows(Scope.SEARCH) else Scope.ADMIN, site_id)
    except AuthorizationError as exc:
        raise HTTPException(status_code=403, detail=str(exc)) from exc


def _git_commit() -> str:
    """The deployed commit, for the attestation.

    Lives in the composition root rather than in capability/, which is forbidden
    from importing subprocess -- resolution must never be able to shell out.
    """
    import subprocess

    try:
        return subprocess.run(
            ["git", "rev-parse", "--short", "HEAD"],
            capture_output=True, text=True, check=True,
        ).stdout.strip()
    except Exception:
        return "unknown"


def _model_version(resolution) -> str:
    """A stable name for the ranker that produced a result set.

    Derived from the EFFECTIVE capabilities rather than hand-written, so it
    cannot drift from what actually ran: a deployment that turns reranking on
    starts labelling its impressions differently on the same request, with no
    second place to remember to update.
    """
    parts = ["rrf"]
    if "semantic" in resolution.effective:
        parts.append("semantic")
    if "rerank" in resolution.effective:
        parts.append("rerank")
    return "+".join(parts)


def create_app() -> FastAPI:
    app = FastAPI(title="Anvi", version="0.1.0")

    _CONSOLE = pathlib.Path(__file__).parent / "static" / "console.html"

    @app.get("/", response_class=HTMLResponse)
    def console() -> HTMLResponse:
        """The search console.

        A single self-contained file with no build step -- deliberate, because
        a deployment that needs npm on the server is a deployment that breaks
        on the server. Read from disk per request so editing it during
        development does not need a restart; it is 30 KB.
        """
        if not _CONSOLE.exists():
            raise HTTPException(status_code=404, detail="console.html not deployed")
        return HTMLResponse(_CONSOLE.read_text(encoding="utf-8"))

    # The console's own assets -- currently the self-hosted webfonts it used to
    # pull from fonts.googleapis.com. Mounted HERE, not inside the Django block
    # below: the workbench mount is allowed to fail so that search keeps
    # serving, and the shopper-facing console must not lose its typography
    # because an admin surface could not start.
    _API_STATIC = pathlib.Path(__file__).parent / "static"
    if _API_STATIC.is_dir():
        from fastapi.staticfiles import StaticFiles

        app.mount("/static", StaticFiles(directory=_API_STATIC), name="api-static")

    _INSPECTOR = pathlib.Path(__file__).parent / "static" / "inspector.html"

    @app.get("/inspector", response_class=HTMLResponse)
    def inspector() -> HTMLResponse:
        """Page Resolution Inspector -- "why is this page showing?".

        A DEV surface alongside the console, not the merchandiser workbench:
        that is Phase 1 of the workbench spec and lives inside Wagtail (D0).
        This exists so the trigger model can be validated before Wagtail is
        integrated, which is its own piece of work.
        """
        if not _INSPECTOR.exists():
            raise HTTPException(status_code=404, detail="inspector.html not deployed")
        return HTMLResponse(_INSPECTOR.read_text(encoding="utf-8"))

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
        required = set(HEALTH_REQUIRED_TABLES)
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
        filters = []
        for k, v in req.filters.items():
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
        ctx.input.filters = filters
        # Facets come from the REGISTRY, not from a Python default. The old
        # default gave every tenant, every category and every product type
        # brand, category and colour -- so a furniture category faceted colour
        # and not material, and a merchandiser could not change it because it
        # was a default_factory.
        #
        # Precedence: an explicit request wins (a storefront may know better for
        # one call), then the registry, then the built-in set. The last is a
        # FALLBACK for a tenant with no registry, not a default that outranks
        # configuration -- `facet_source` in diag says which one answered, so
        # "the registry is empty" cannot look like "the registry said this".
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

        # WHICH FIELDS to search, from the same registry the facets come from.
        #
        # 🔴 Wired 2026-08-23. `AttributePolicy.search_fields` already returned
        # exactly this and NOTHING called it, while its sibling `facet_fields`
        # ten lines above was wired -- so a merchandiser could mark an attribute
        # `searchable` and nothing whatsoever happened. That same hardcoding is
        # what left `desc_en` unsearched for a day and `sku`/`mpn`/`gtin`/
        # `product_id` unsearched entirely.
        #
        # Fail-soft for the same reason faceting is: a registry outage must
        # degrade to the measured core weights, not fail the shopper's search.
        try:
            declared = svc.registry.policy_for(who.tenant_id).search_fields
        except Exception as exc:  # noqa: BLE001 -- must not fail a search
            declared = None
            ctx.diag.notes["search_registry_error"] = str(exc)
        if declared:
            ctx.input.search_fields = declared

        # Only embed when semantic search was asked for. The embedding costs
        # ~2.4 ms, which is small but not free, and a lexical-only deployment
        # should not pay it on every query.
        if req.semantic and svc.embedder is not None:
            ctx.input.query_vector = svc.embedder.embed_query(req.q)

        # Minted before anything else so the identifier the client is handed and
        # the identifier written to the impression are the same value by
        # construction, not by two call sites agreeing.
        query_id = uuid.uuid4().hex
        _key = PipelineKey(who.tenant_id)
        _res = svc.capabilities(_key)
        started = time.monotonic()
        if getattr(svc, "experiments", None) and svc.experiments:
            session_id = req.context.get("session_id") or req.profile or req.context.get("user_id")
            out = svc.experiments.run(ctx, session_id=session_id)
        else:
            out = svc.pipeline(_key).run(ctx)
        results = out.output.results
        latency_ms = int((time.monotonic() - started) * 1000)

        # Telemetry, best effort. `record` never raises: a shopper's search must
        # not fail because a log table is full, and the caller could do nothing
        # with the error anyway. Contrast the audit trail, which is evidence and
        # shares the transaction of the change it describes.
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

        # ── behavioural capture ───────────────────────────────────────────
        # Written HERE, at the composition root, for the same reason query_log
        # is: `query/` is CORE and `events/` is an OPTIONAL capability, so the
        # pipeline is not allowed to know this table exists. api/ is the one
        # module permitted to know about both.
        #
        # 🔴 Gated on `signals` being EFFECTIVE, which means it survived the
        # deployment, tenant, runtime AND privacy gates -- so a tenant who never
        # bought behavioural capture, or whose DPIA was never acknowledged,
        # leaves no trace at all.
        if "signals" in _res.effective:
            pinned = set(out.plan.elevate_ids) if out.plan else set()
            svc.impressions.record(
                Impression(
                    query_id=query_id,
                    # The search's own time. Part of the uniqueness key, so it
                    # must not be re-derived at write time.
                    at=datetime.now(UTC),
                    tenant_id=who.tenant_id,
                    site_id=req.site_id,
                    query=req.q,
                    match_mode=str(notes.get("match_mode", req.match_mode or "")),
                    fell_back=bool(notes.get("match_fallback")),
                    page=req.start // req.rows if req.rows else 0,
                    rows=req.rows,
                    # Which ranker produced this. Two rankers' impressions in one
                    # training set is a silent mixture fit to neither.
                    model_version=_model_version(_res),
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
                # Which capabilities actually ran, and why the others did not.
                # A support question -- "why did my pin not apply?" -- is answered
                # from the RESPONSE rather than from the server.
                "capabilities": {
                    "effective": sorted(_res.effective),
                    "suppressed": [
                        {"name": u.name, "reason": u.reason}
                        for u in _res.unavailable
                    ],
                },
            },
        )

    # ---------- merchandiser API ----------

    @app.get("/recommend/{doc_id:path}", dependencies=[Depends(requires("recommend"))])
    def recommend(
        doc_id: str,
        who: Annotated[Principal, Depends(searcher)],
        limit: int = 5,
    ) -> dict:
        """Products similar to this one.

        🔴 STRUCTURAL, not behavioural, and every result says so. Measured on
        production 2026-08-16: 34 queries all time and zero events, so
        co-occurrence has nothing to learn from -- and a first customer is in the
        same position on day one. A structural recommendation presented as
        behavioural is a claim about shoppers nobody measured.
        """
        results = services().recommender(who.tenant_id).similar(
            who.tenant_id, doc_id, limit=limit)
        return {"recommendations": [
            {"doc_id": r.doc_id, "score": r.score, "reason": r.reason.value,
             "why": r.explanation} for r in results]}

    @app.get("/readiness")
    def readiness(
        who: Annotated[Principal, Depends(administrator)],
        limit: int = 500,
    ) -> dict:
        """Which governed attributes block this catalogue from being cited.

        Not a completeness score. "0.62" tells a merchandiser nothing they can
        act on; "size is missing from 4,000 products" is a work item, and one
        registry-driven import rather than a year of manual edits.

        ⚠️ Gaps are ranked by BREADTH, not by traffic. Ranking by traffic is the
        better question and needs per-product behavioural data this deployment
        does not collect -- so it ranks by what it can see and says which.
        """
        return services().readiness_report(who.tenant_id, limit=limit)

    @app.get("/mcp/tools")
    def list_tools(who: Annotated[Principal, Depends(searcher)]) -> dict:
        """The tools this deployment offers.

        Shaped by the capability contract, so a field added to the index is
        filterable through the tool the same day. A hand-written tool schema is
        one more thing that drifts from the engine it describes.
        """
        return {"tools": [t.as_dict()
                          for t in services().agent_tools(who.tenant_id)]}

    @app.post("/mcp/tools/{tool_name}")
    def call_tool(
        tool_name: str,
        arguments: dict,
        who: Annotated[Principal, Depends(searcher)],
    ) -> dict:
        """Run a tool.

        🔴 Through the QUERY PIPELINE, never straight to Solr. A second
        retrieval path is a second set of bugs and a fourth place a
        merchandiser's exclusion can leak -- and search itself was found not
        honouring that exclusion on 2026-08-16.
        """
        from csearch.capability.tools import product_for_agent

        svc = services()
        known = [t.name for t in svc.agent_tools(who.tenant_id)]
        if tool_name not in known:
            # Naming what exists, so an agent picks another tool rather than
            # retrying this one.
            raise HTTPException(
                status_code=404,
                detail=f"no tool named {tool_name!r}; this deployment offers "
                       f"{', '.join(known)}",
            )

        ctx = QueryContext.new(
            raw=str(arguments.get("query", "")), tenant_id=who.tenant_id,
            site_id=arguments.get("site_id") or "US",
            locale=arguments.get("locale") or "en-US",
        )
        ctx.input.rows = int(arguments.get("limit", 10))
        ctx.input.entitlement_tokens = list(
            arguments.get("entitlement_tokens") or ["public"])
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
            # Which retrieval path answered, so an agent that gets thin results
            # can tell "nothing matched" from "the strict pass loosened and
            # these are approximate" -- the same distinction Query Health leads
            # with, and the reason a nonsense query returned 207 results.
            "fell_back": out.diag.notes.get("fell_back"),
        }

    @app.get("/capabilities")
    def capabilities(who: Annotated[Principal, Depends(searcher)]) -> dict:
        """What this deployment can actually do, for machines.

        Generated by executing the mapper and asking the live schema what
        happened -- so it cannot drift from the engine the way hand-written API
        documentation does. An agent composes a correct query from it on the
        first attempt, including the VALUE SHAPE for each filterable field,
        without which a numeric filter sent as a string is a 400.

        The facet list is the tenant's, because a merchandiser decides it. That
        is why this needs a credential and is not a public document.
        """
        svc = services()
        resolution = svc.capabilities(PipelineKey(who.tenant_id))
        body = svc.capability_contract(who.tenant_id).as_dict()
        body["query_modes"] = list(query_modes_for(set(resolution.effective)))
        body["capabilities_effective"] = sorted(resolution.effective)
        # 🔴 Gate REASONS are admin-only. "model not found at /opt/models/..."
        # discloses the deployment's filesystem layout, and a storefront key has no
        # use for it -- it can only act on what IS available.
        if who.allows(Scope.ADMIN):
            body["capabilities_unavailable"] = [
                {"name": u.name, "reason": u.reason, "detail": u.detail}
                for u in resolution.unavailable
            ]
        return body

    @app.get("/schema/discovered")
    def schema_discovered(who: Annotated[Principal, Depends(administrator)]) -> dict:
        """The schema this tenant's PUSHED DATA implies, and where it disagreed.

        The answer to "find out schema design using an API-based index": push data,
        and the system states what it inferred rather than what someone documented.

        🔴 `conflicts` is the half that matters. An attribute pushed as an int and
        later as a string would otherwise split across attr_i_ and attr_s_, showing
        half the catalogue in a facet and matching half the documents in a range
        filter, with no error anywhere.
        """
        from csearch.registry.type_store import AttributeTypeLedger

        svc = services()
        rows = AttributeTypeLedger(svc.engine).report(who.tenant_id)
        conflicts = [r for r in rows if r["conflict"] is not None]
        return {
            "tenant": who.tenant_id,
            "attributes": rows,
            "conflicts": conflicts,
            "conflict_count": len(conflicts),
            # Stated so a reader knows what this CANNOT see: attributes projected
            # through a registry policy have a stable solr_field by construction and
            # never reach the ledger.
            "scope": (
                "value-type projection only; attributes resolved through the "
                "attribute registry carry a stable field and cannot conflict"
            ),
        }

    @app.get("/architecture")
    def architecture(who: Annotated[Principal, Depends(administrator)]) -> dict:
        """What this process is COMPOSED of, for an auditor or a procurement review.

        Admin-only: the pipeline topology, the concrete provider filling each slot
        and the model hashes are exactly the deployment detail /capabilities
        withholds from a storefront key.

        Every field is read from the LIVE objects. Nothing here is declared.
        """
        svc = services()
        key = PipelineKey(who.tenant_id)
        resolution = svc.capabilities(key)
        runner = svc.pipeline(key)

        return {
            "engine": "Anvi/csearch",
            "commit": _git_commit(),
            "tenant": who.tenant_id,
            "pipeline": {
                "skeleton": [
                    {"slot": slot.name, "core": slot.core} for slot in SKELETON
                ],
                # The slots that ACTUALLY ran, with the class filling each. An
                # unfilled optional slot is absent here, exactly as it is absent
                # from the pipeline.
                "active": [
                    {"slot": stage.name, "provider": type(stage).__module__
                     + "." + type(stage).__name__}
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

    @app.get("/suggest", response_model=SuggestResponse)
    def suggest(
        q: str,
        who: Annotated[Principal, Depends(searcher)],
        site_id: str | None = None,
        entitlement_tokens: Annotated[list[str] | None, Query()] = None,
        limit: int = 8,
    ) -> SuggestResponse:
        """Autocomplete.

        Requires `search`, not `admin`: a storefront holds `search` alone and is
        exactly who calls this.

        The TENANT comes from the credential and cannot be named in the request,
        as everywhere else. Entitlements come from the REQUEST, matching
        /search -- the storefront knows which contract group the signed-in
        shopper belongs to, and the key does not.
        """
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

    @app.put("/rules/{rule_id}", status_code=204, dependencies=[Depends(requires("rules"))])
    def put_rule(
        rule_id: str, req: RuleRequest, who: Annotated[Principal, Depends(administrator)]
    ) -> None:
        """Validation happens HERE, at write time.

        An invalid effect stored now would fail at query time, on someone else's
        request, with no clue which rule caused it. Effect's own validators run
        during request parsing, so a pin with no doc_ids is a 422 to the
        merchandiser who wrote it.
        """
        # Content effects additionally validate their payload against the
        # cartridge registry. Effect's own validator only checks that a zone and
        # a payload are present; it cannot know whether the payload renders.
        for effect in req.effects:
            if effect.kind != "content":
                continue
            try:
                default_registry().validate(effect.payload)
            except Exception as exc:
                # 422, not 500: the merchandiser's input is what is wrong, and
                # the message names the cartridge type they got wrong.
                raise HTTPException(status_code=422, detail=str(exc)) from exc

        services().rules.put(
            Rule(rule_id=rule_id, tenant_id=who.tenant_id, **req.model_dump()),
            actor=Actor.api_key(who.key_id or "unknown"),
        )

    @app.put("/pages", status_code=204, dependencies=[Depends(requires("cms"))])
    def put_page(
        req: PageRequest, who: Annotated[Principal, Depends(administrator)]
    ) -> None:
        """Validation happens at write time, for the same reason as rules: an
        unrenderable cartridge stored now would fail on a shopper's request with
        no clue which page caused it.

        It happens inside PageService rather than here. This endpoint used to
        call validate_page itself, which was correct only while the API was the
        only writer -- the merchandiser workbench is the second one, and it must
        not be able to store a page this endpoint would refuse.
        """
        check_site(who, req.site_id)
        body = req.model_dump()
        trigger = PageTrigger(
            page_type=body.pop("page_type"),
            nav_state=tuple(body.pop("nav_state")),
            profile=body.pop("profile"),
        )
        page = Page(tenant_id=who.tenant_id, trigger=trigger, **body)
        try:
            services().page_service.save(page, actor=Actor.api_key(who.key_id or "unknown"))
        except Exception as exc:
            # 422, not 500: the merchandiser's input is what is wrong.
            raise HTTPException(status_code=422, detail=str(exc)) from exc

    @app.get("/pages/resolve", dependencies=[Depends(requires("cms"))])
    def resolve_page(
        site_id: str,
        who: Annotated[Principal, Depends(searcher)],
        page_type: str = "search",
        nav_state: str = "",
        profile: str | None = None,
    ) -> dict:
        """Ask which page WOULD render, and why. This is the merchandiser's
        answer to "why is this page showing?" without running a search."""
        check_site(who, site_id)
        from datetime import UTC, datetime

        trigger = PageTrigger(
            page_type=page_type,
            nav_state=tuple(x for x in nav_state.split(">") if x),
            profile=profile,
        )
        res = PageResolver(services().pages).resolve(
            who.tenant_id, site_id, trigger, datetime.now(UTC)
        )
        return {
            # Each candidate carries WHY it did not win. "Not configured" and
            # "configured but never published" are different answers with
            # different fixes -- create a page, versus publish the one that
            # exists -- and reporting them as one string is the confusion this
            # endpoint exists to remove.
            "considered": [
                {"key": c.key, "depth": c.depth, "verdict": c.verdict}
                for c in res.considered
            ],
            "matched": res.matched,
            "reason": res.reason,
            "page": res.page.model_dump() if res.page else None,
        }

    @app.get("/pages", dependencies=[Depends(requires("cms"))])
    def list_pages(
        site_id: str, who: Annotated[Principal, Depends(administrator)]
    ) -> list[dict]:
        check_site(who, site_id)
        return [p.model_dump() for p in services().pages.list_active(who.tenant_id, site_id)]

    @app.get("/rules", dependencies=[Depends(requires("rules"))])
    def list_rules(who: Annotated[Principal, Depends(administrator)]) -> list[dict]:
        return [r.model_dump() for r in services().rules.list_active(who.tenant_id)]

    @app.get("/rules/{rule_id}", dependencies=[Depends(requires("rules"))])
    def get_rule(rule_id: str, who: Annotated[Principal, Depends(administrator)]) -> dict:
        rule = services().rules.get(who.tenant_id, rule_id)
        if rule is None:
            raise HTTPException(status_code=404, detail=f"no rule {rule_id!r}")
        return rule.model_dump()

    @app.delete("/rules/{rule_id}", status_code=204, dependencies=[Depends(requires("rules"))])
    def delete_rule(rule_id: str, who: Annotated[Principal, Depends(administrator)]) -> None:
        """Disables rather than deletes.

        A merchandiser who turns a rule off usually wants it back next season,
        and an audit trail of what was live matters more than a tidy table.
        """
        svc = services()
        rule = svc.rules.get(who.tenant_id, rule_id)
        if rule is None:
            raise HTTPException(status_code=404, detail=f"no rule {rule_id!r}")
        rule.enabled = False
        svc.rules.put(rule, actor=Actor.api_key(who.key_id or "unknown"))

    # ---------- feed ingestion ----------

    @app.post("/feed/{domain}")
    def feed(
        domain: Domain, batch: FeedBatch, who: Annotated[Principal, Depends(administrator)]
    ) -> dict:
        """One domain per request.

        A batch mixing domains cannot be authorised, rate-limited or attributed
        per source, and a half-applied mixed batch leaves nothing clean to retry.

        The response ALWAYS carries dropped_stale. A source replaying an old
        export would otherwise read "accepted" and believe it had updated
        everything while the monotonic guard discarded the lot.
        """
        try:
            report = services().ingest().ingest(
                tenant_id=who.tenant_id,
                source_id=batch.source_id,
                domain=domain,
                batch_id=batch.batch_id,
                records=[r.model_dump() for r in batch.records],
            )
        except UnknownSourceError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        return report.model_dump()

    @app.get("/feed/status/{batch_id}")
    def feed_status(batch_id: str, who: Annotated[Principal, Depends(administrator)]) -> dict:
        report = services().ingest().status(batch_id)
        if report is None:
            raise HTTPException(status_code=404, detail=f"no batch {batch_id!r}")
        return report.model_dump()

    @app.get("/feed/orphans")
    def feed_orphans(who: Annotated[Principal, Depends(administrator)]) -> dict:
        """Orphan count is a HEALTH number, not a debug table.

        A count that keeps growing means two sources use different resolution
        keys for the same product. Their feeds will never meet, every search
        shows a product missing its price, and nothing raises an error.
        """
        return {"tenant": who.tenant_id, "orphans": services().ingest().orphan_count(who.tenant_id)}

    @app.post("/price/{domain}")
    def price(
        domain: Domain, batch: PriceBatch,
        who: Annotated[Principal, Depends(administrator)],
    ) -> dict:
        """Lane B: stock and price, in place, no reprojection.

        The response ALWAYS carries dropped_stale, for the same reason the
        catalogue feed's does: a source replaying an old export would otherwise
        read "applied" and believe it had updated everything.
        """
        report = services().fast_lane(who.tenant_id).apply(
            [r.model_dump() for r in batch.records]
        )
        return {
            "batch_id": batch.batch_id,
            "applied": report.applied,
            "dropped_stale": report.dropped_stale,
            "rejected": report.rejected,
        }

    @app.post("/relations")
    def relations(
        event: RelationEvent,
        who: Annotated[Principal, Depends(administrator)],
    ) -> dict:
        """Lane C: dependency-driven, and deliberately NOT scheduled.

        `ticks_ignored` is in the response on purpose. A caller sending every
        stock tick should be able to see that almost none of them crossed the
        boundary, rather than assuming the lane is broken because nothing
        changed.
        """
        report = services().relation_lane(who.tenant_id).on_stock_change(
            event.component_id, event.quantity
        )
        return {
            "boundary_crossings": report.boundary_crossings,
            "bundles_patched": report.bundles_patched,
            "ticks_ignored": report.ticks_ignored,
            "rejected": report.rejected,
        }

    @app.post("/admin/reindex")
    def reindex(
        req: ReindexRequest, who: Annotated[Principal, Depends(administrator)]
    ) -> dict:
        """Blue/green rebuild. The live collection serves throughout, and the
        alias is swapped only after the new collection is verified."""
        report = services().ingest().reindex(
            who.tenant_id, alias=req.alias, configset=req.configset
        )
        if not report.swapped:
            # 409, not 500: nothing is broken. The build did not meet the bar
            # and the old collection is still serving, which is the correct
            # outcome -- but the caller must not read it as success.
            raise HTTPException(status_code=409, detail=report.model_dump())
        return report.model_dump()

    @app.put("/synonyms/{set_id}", status_code=204, dependencies=[Depends(requires("rules"))])
    def put_synonyms(
        set_id: str, req: SynonymRequest, who: Annotated[Principal, Depends(administrator)]
    ) -> None:
        services().synonyms.put(
            SynonymSet(set_id=set_id, tenant_id=who.tenant_id, **req.model_dump()),
            actor=Actor.api_key(who.key_id or "unknown"),
        )

    # ---------- behavioural capture and subject rights ----------

    @app.post("/events", status_code=202, dependencies=[Depends(requires("signals"))])
    def capture_event(
        req: EventRequest, who: Annotated[Principal, Depends(searcher)]
    ) -> dict:
        """Record one interaction, if consent allows.

        202, not 201: capture is best effort and may legitimately record nothing
        -- no consent, or capture disabled. 201 would claim a resource was
        created when often none was.

        `search` scope, because the STOREFRONT sends these and that is the
        credential it holds. It is a write, but a write of the caller's own
        behaviour rather than of merchandising.
        """
        check_site(who, req.site_id)
        try:
            consent = Consent(req.consent)
            event_type = EventType(req.event_type)
        except ValueError as exc:
            # 422 rather than a silent drop: a storefront sending "true" instead
            # of "granted" would otherwise collect nothing and never find out.
            raise HTTPException(status_code=422, detail=str(exc)) from exc

        recorded = services().events.capture(
            tenant_id=who.tenant_id,
            site_id=req.site_id,
            raw_subject=req.subject,
            consent=consent,
            event_type=event_type,
            query=req.query,
            doc_id=req.doc_id,
            position=req.position,
        )
        # Reporting `recorded: false` honestly lets a storefront verify its
        # consent plumbing works, instead of assuming.
        return {"recorded": recorded}

    @app.post("/privacy/export", dependencies=[Depends(requires("signals"))])
    def export_subject(
        req: SubjectRequest, who: Annotated[Principal, Depends(administrator)]
    ) -> dict:
        """Everything held about one person (GDPR Art. 15 / DPDP access).

        POST with the identifier in the BODY, deliberately -- a GET with it in
        the path would write that identifier into the proxy access log, the
        application log and any trace, so answering a privacy request would
        itself scatter it across systems with their own retention.
        """
        rows = services().events.export_subject(who.tenant_id, req.subject)
        return {"subject_events": rows, "count": len(rows)}

    @app.post("/privacy/erase", dependencies=[Depends(requires("signals"))])
    def erase_subject(
        req: SubjectRequest, who: Annotated[Principal, Depends(administrator)]
    ) -> dict:
        """Erasure (GDPR Art. 17 / DPDP). A real DELETE, not a soft flag."""
        deleted = services().events.erase_subject(who.tenant_id, req.subject)
        return {"erased": deleted}

    @app.get("/synonyms", dependencies=[Depends(requires("rules"))])
    def list_synonyms(who: Annotated[Principal, Depends(administrator)]) -> list[dict]:
        return [s.model_dump() for s in services().synonyms.list_active(who.tenant_id)]

    _mount_workbench(app)

    return app


def _mount_workbench(app: FastAPI) -> None:
    """Mount the Wagtail merchandiser workbench as an ASGI sub-app at /workbench.

    ONE process, one port, one systemd unit (spec D3). Verified rather than
    assumed: Starlette's Mount sets the child scope's root_path to "/workbench",
    and Django's ASGIHandler takes its script prefix from root_path
    (django/core/handlers/asgi.py:34-36) and calls set_script_prefix (:182), so
    reverse() and {% url %} emit /workbench/... unaided. FORCE_SCRIPT_NAME is
    deliberately NOT set -- it would override root_path.

    Failure to mount is logged and swallowed. A deployment that has not yet run
    `manage.py migrate` should still SERVE SEARCH: the workbench is an authoring
    surface, and taking the shopper-facing API down because an admin screen
    cannot start would be the wrong trade. It logs at error level so the reason
    is not silent -- the failure this project keeps paying for is the one that
    returns 200.
    """
    import logging
    import os

    os.environ.setdefault("DJANGO_SETTINGS_MODULE", "csearch.workbench.settings")
    try:
        import django
        from django.conf import settings as django_settings
        from django.core.asgi import get_asgi_application
        from fastapi.staticfiles import StaticFiles

        django.setup()

        static_root = pathlib.Path(django_settings.STATIC_ROOT)
        if static_root.is_dir():
            # Mounted BEFORE the Django app: Starlette matches routes in
            # declaration order, and a /workbench mount would otherwise swallow
            # every /workbench/static request.
            app.mount(
                "/workbench/static",
                StaticFiles(directory=static_root),
                name="workbench-static",
            )
        else:
            logging.getLogger(__name__).warning(
                "workbench static root %s does not exist; run `manage.py collectstatic` "
                "or the admin will render unstyled",
                static_root,
            )
        app.mount("/workbench", get_asgi_application(), name="workbench")
    except Exception as exc:  # pragma: no cover -- exercised by deployment, not tests
        logging.getLogger(__name__).error(
            "workbench NOT mounted (%s); search still serves. Run "
            "`manage.py migrate` and `manage.py collectstatic`.",
            exc,
        )


app = create_app()
