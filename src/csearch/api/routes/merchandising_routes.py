from datetime import UTC, datetime
from typing import Annotated

from fastapi import Depends, FastAPI, HTTPException

from csearch.api.schemas import PageRequest, RuleRequest, SynonymRequest
from csearch.api.security import (
    administrator,
    check_site,
    requires,
    searcher,
    services,
)
from csearch.audit.model import Actor
from csearch.auth.model import Principal
from csearch.experience.model import Page
from csearch.experience.registry import default_registry
from csearch.experience.resolver import PageResolver
from csearch.experience.trigger import PageTrigger
from csearch.rules.model import Rule, SynonymSet


def register_merchandising_routes(app: FastAPI) -> None:

    @app.put(
        "/rules/{rule_id}",
        status_code=204,
        dependencies=[Depends(requires("rules"))],
    )
    def put_rule(
        rule_id: str,
        req: RuleRequest,
        who: Annotated[Principal, Depends(administrator)],
    ) -> None:
        for effect in req.effects:
            if effect.kind != "content":
                continue
            try:
                default_registry().validate(effect.payload)
            except Exception as exc:  # noqa: BLE001
                raise HTTPException(status_code=422, detail=str(exc)) from exc

        services().rules.put(
            Rule(rule_id=rule_id, tenant_id=who.tenant_id, **req.model_dump()),
            actor=Actor.api_key(who.key_id or "unknown"),
        )

    @app.get("/rules", dependencies=[Depends(requires("rules"))])
    def list_rules(who: Annotated[Principal, Depends(administrator)]) -> list[dict]:
        return [r.model_dump() for r in services().rules.list_active(who.tenant_id)]

    @app.get("/rules/{rule_id}", dependencies=[Depends(requires("rules"))])
    def get_rule(
        rule_id: str, who: Annotated[Principal, Depends(administrator)]
    ) -> dict:
        rule = services().rules.get(who.tenant_id, rule_id)
        if rule is None:
            raise HTTPException(status_code=404, detail=f"no rule {rule_id!r}")
        return rule.model_dump()

    @app.delete(
        "/rules/{rule_id}",
        status_code=204,
        dependencies=[Depends(requires("rules"))],
    )
    def delete_rule(
        rule_id: str, who: Annotated[Principal, Depends(administrator)]
    ) -> None:
        svc = services()
        rule = svc.rules.get(who.tenant_id, rule_id)
        if rule is None:
            raise HTTPException(status_code=404, detail=f"no rule {rule_id!r}")
        rule.enabled = False
        svc.rules.put(rule, actor=Actor.api_key(who.key_id or "unknown"))

    @app.get("/rules/{rule_id}/history", dependencies=[Depends(requires("rules"))])
    def rule_history(
        rule_id: str, who: Annotated[Principal, Depends(administrator)]
    ) -> list[dict]:
        events = services().audit.history(
            tenant_id=who.tenant_id,
            object_type="rule",
            object_id=rule_id,
            limit=50,
        )
        if not events and services().rules.get(who.tenant_id, rule_id) is None:
            raise HTTPException(status_code=404, detail=f"no rule {rule_id!r}")
        return [e.model_dump(mode="json") for e in events]

    @app.post("/rules/{rule_id}/rollback", dependencies=[Depends(requires("rules"))])
    def rollback_rule(
        rule_id: str, who: Annotated[Principal, Depends(administrator)]
    ) -> dict:
        svc = services()
        if svc.rules.get(who.tenant_id, rule_id) is None:
            raise HTTPException(status_code=404, detail=f"no rule {rule_id!r}")
        try:
            restored = svc.rules.rollback(
                tenant_id=who.tenant_id,
                rule_id=rule_id,
                actor=Actor.api_key(who.key_id or "unknown"),
            )
        except LookupError as exc:
            raise HTTPException(status_code=409, detail=str(exc)) from exc
        return restored.model_dump(mode="json")

    @app.put("/pages", status_code=204, dependencies=[Depends(requires("cms"))])
    def put_page(
        req: PageRequest, who: Annotated[Principal, Depends(administrator)]
    ) -> None:
        check_site(who, req.site_id)
        body = req.model_dump()
        trigger = PageTrigger(
            page_type=body.pop("page_type"),
            nav_state=tuple(body.pop("nav_state")),
            profile=body.pop("profile"),
        )
        page = Page(tenant_id=who.tenant_id, trigger=trigger, **body)
        try:
            services().page_service.save(
                page, actor=Actor.api_key(who.key_id or "unknown")
            )
        except Exception as exc:  # noqa: BLE001
            raise HTTPException(status_code=422, detail=str(exc)) from exc

    @app.get("/pages/resolve", dependencies=[Depends(requires("cms"))])
    def resolve_page(
        site_id: str,
        who: Annotated[Principal, Depends(searcher)],
        page_type: str = "search",
        nav_state: str = "",
        profile: str | None = None,
    ) -> dict:
        check_site(who, site_id)
        trigger = PageTrigger(
            page_type=page_type,
            nav_state=tuple(x for x in nav_state.split(">") if x),
            profile=profile,
        )
        res = PageResolver(services().pages).resolve(
            who.tenant_id, site_id, trigger, datetime.now(UTC)
        )
        return {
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
        return [
            p.model_dump() for p in services().pages.list_active(who.tenant_id, site_id)
        ]

    @app.put(
        "/synonyms/{set_id}",
        status_code=204,
        dependencies=[Depends(requires("rules"))],
    )
    def put_synonyms(
        set_id: str,
        req: SynonymRequest,
        who: Annotated[Principal, Depends(administrator)],
    ) -> None:
        services().synonyms.put(
            SynonymSet(set_id=set_id, tenant_id=who.tenant_id, **req.model_dump()),
            actor=Actor.api_key(who.key_id or "unknown"),
        )

    @app.get("/synonyms", dependencies=[Depends(requires("rules"))])
    def list_synonyms(
        who: Annotated[Principal, Depends(administrator)],
    ) -> list[dict]:
        return [s.model_dump() for s in services().synonyms.list_active(who.tenant_id)]
