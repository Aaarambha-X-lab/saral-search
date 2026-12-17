from typing import Annotated

from fastapi import Depends, FastAPI, HTTPException

from csearch.api.schemas import (
    EventRequest,
    FeedBatch,
    PriceBatch,
    ReindexRequest,
    RelationEvent,
    SubjectRequest,
)
from csearch.api.security import (
    administrator,
    check_site,
    requires,
    searcher,
    services,
)
from csearch.auth.model import Principal
from csearch.events.model import Consent, EventType
from csearch.feed.service import UnknownSourceError
from csearch.model.enums import Domain


def register_feed_routes(app: FastAPI) -> None:

    @app.post("/feed/{domain}")
    def feed(
        domain: Domain,
        batch: FeedBatch,
        who: Annotated[Principal, Depends(administrator)],
    ) -> dict:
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
    def feed_status(
        batch_id: str, who: Annotated[Principal, Depends(administrator)]
    ) -> dict:
        report = services().ingest().status(batch_id)
        if report is None:
            raise HTTPException(status_code=404, detail=f"no batch {batch_id!r}")
        return report.model_dump()

    @app.get("/feed/orphans")
    def feed_orphans(who: Annotated[Principal, Depends(administrator)]) -> dict:
        return {
            "tenant": who.tenant_id,
            "orphans": services().ingest().orphan_count(who.tenant_id),
        }

    @app.post("/price/{domain}")
    def price(
        domain: Domain,
        batch: PriceBatch,
        who: Annotated[Principal, Depends(administrator)],
    ) -> dict:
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
        report = services().ingest().reindex(
            who.tenant_id,
            alias=req.alias,
            configset=req.configset,
            max_drop_ratio=req.max_drop_ratio,
            allow_shrink=req.allow_shrink,
        )
        if not report.swapped:
            raise HTTPException(status_code=409, detail=report.model_dump())
        return report.model_dump()

    @app.post(
        "/events", status_code=202, dependencies=[Depends(requires("signals"))]
    )
    def capture_event(
        req: EventRequest, who: Annotated[Principal, Depends(searcher)]
    ) -> dict:
        check_site(who, req.site_id)
        try:
            consent = Consent(req.consent)
            event_type = EventType(req.event_type)
        except ValueError as exc:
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
        return {"recorded": recorded}

    @app.post("/privacy/export", dependencies=[Depends(requires("signals"))])
    def export_subject(
        req: SubjectRequest, who: Annotated[Principal, Depends(administrator)]
    ) -> dict:
        rows = services().events.export_subject(who.tenant_id, req.subject)
        return {"subject_events": rows, "count": len(rows)}

    @app.post("/privacy/erase", dependencies=[Depends(requires("signals"))])
    def erase_subject(
        req: SubjectRequest, who: Annotated[Principal, Depends(administrator)]
    ) -> dict:
        deleted = services().events.erase_subject(who.tenant_id, req.subject)
        return {"erased": deleted}
