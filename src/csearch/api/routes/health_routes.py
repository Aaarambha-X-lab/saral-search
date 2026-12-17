import pathlib
import time

from fastapi import HTTPException
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse
from sqlalchemy import inspect, text
from sqlalchemy.exc import SQLAlchemyError

from csearch.api.schemas import HealthResponse
from csearch.api.security import services

_BOOT_MONOTONIC = time.monotonic()

HEALTH_REQUIRED_TABLES = frozenset(
    {"fragments", "rules", "synonyms", "pages", "api_keys"}
)

HEALTH_OPTIONAL_TABLES = frozenset(
    {
        "orphan_fragments",
        "audit_log",
        "query_log",
        "events",
        "attribute_registry",
        "fast_lane_watermarks",
        "bundle_dependencies",
        "tenant_capability",
        "tenant_privacy_ack",
        "subject_ledger",
        "query_impressions",
        "attribute_type_ledger",
    }
)

_REPO_ROOT = pathlib.Path(__file__).resolve().parents[4]
_WEB_OUT = _REPO_ROOT / "web" / "out"
_WEB_PUBLIC = _REPO_ROOT / "web" / "public"
_WEB_OUT_INDEX = _WEB_OUT / "index.html"
_WEB_OUT_MANIFEST = _WEB_OUT / "manifest.webmanifest"
_WEB_OUT_FAVICON = _WEB_OUT / "favicon.ico"
_WEB_OUT_ROBOTS = _WEB_OUT / "robots.txt"
_WEB_PUBLIC_ROBOTS = _WEB_PUBLIC / "robots.txt"
_WEB_OUT_SITEMAP = _WEB_OUT / "sitemap.xml"
_WEB_PUBLIC_SITEMAP = _WEB_PUBLIC / "sitemap.xml"
_API_STATIC = pathlib.Path(__file__).resolve().parent.parent / "static"
_CONSOLE = _API_STATIC / "console.html"
_INSPECTOR = _API_STATIC / "inspector.html"


def build_health_response() -> HealthResponse:
    """Probe PostgreSQL schema and Solr collection health."""
    svc = services()
    required = set(HEALTH_REQUIRED_TABLES)
    try:
        with svc.engine.connect() as conn:
            conn.execute(text("SELECT 1"))
        missing = required - set(inspect(svc.engine).get_table_names())
        pg_ok = not missing
    except (SQLAlchemyError, OSError):
        missing = required
        pg_ok = False
    try:
        svc.adapter.terms("title_en", svc.settings.collection, limit=1)
        solr_ok = True
    except Exception:  # noqa: BLE001 -- adapter wraps httpx & solr errors
        solr_ok = False
    return HealthResponse(
        postgres=pg_ok,
        solr=solr_ok,
        semantic=svc.embedder is not None,
        collection=svc.settings.collection,
        license_edition=svc.license_attestation.edition,
        license_id=svc.license_attestation.license_id,
        missing_tables=sorted(missing),
    )


def register_health_routes(app) -> None:
    @app.get("/", response_class=HTMLResponse)
    def console() -> HTMLResponse:
        """Primary Anvi Search portal (ModernUI static build or console.html)."""
        if _WEB_OUT_INDEX.exists():
            return HTMLResponse(_WEB_OUT_INDEX.read_text(encoding="utf-8"))
        if not _CONSOLE.exists():
            raise HTTPException(status_code=404, detail="console.html not deployed")
        return HTMLResponse(_CONSOLE.read_text(encoding="utf-8"))

    @app.get("/manifest.webmanifest")
    def pwa_manifest() -> FileResponse:
        if not _WEB_OUT_MANIFEST.exists():
            raise HTTPException(status_code=404, detail="manifest not deployed")
        return FileResponse(_WEB_OUT_MANIFEST, media_type="application/manifest+json")

    @app.get("/favicon.ico")
    def favicon() -> FileResponse:
        if not _WEB_OUT_FAVICON.exists():
            raise HTTPException(status_code=404, detail="favicon not deployed")
        return FileResponse(_WEB_OUT_FAVICON, media_type="image/x-icon")

    @app.get("/robots.txt")
    def robots_txt() -> FileResponse:
        target = _WEB_OUT_ROBOTS if _WEB_OUT_ROBOTS.exists() else _WEB_PUBLIC_ROBOTS
        if not target.exists():
            raise HTTPException(status_code=404, detail="robots.txt not deployed")
        return FileResponse(target, media_type="text/plain; charset=utf-8")

    @app.get("/sitemap.xml")
    def sitemap_xml() -> FileResponse:
        target = _WEB_OUT_SITEMAP if _WEB_OUT_SITEMAP.exists() else _WEB_PUBLIC_SITEMAP
        if not target.exists():
            raise HTTPException(status_code=404, detail="sitemap.xml not deployed")
        return FileResponse(target, media_type="application/xml; charset=utf-8")

    @app.get("/license")
    def license_status() -> dict:
        return services().license_attestation.as_dict()

    @app.get("/inspector", response_class=HTMLResponse)
    def inspector() -> HTMLResponse:
        if not _INSPECTOR.exists():
            raise HTTPException(status_code=404, detail="inspector.html not deployed")
        return HTMLResponse(_INSPECTOR.read_text(encoding="utf-8"))

    @app.get("/health", response_model=HealthResponse)
    def health() -> HealthResponse:
        return build_health_response()

    @app.get("/health/live")
    def health_live() -> dict:
        return {
            "status": "HEALTHY",
            "service": "anvi-search",
            "uptime_ms": int((time.monotonic() - _BOOT_MONOTONIC) * 1000),
        }

    @app.get("/health/ready")
    def health_ready() -> JSONResponse:
        probe = build_health_response()
        is_ready = bool(probe.postgres and probe.solr and not probe.missing_tables)
        payload = {
            "status": "HEALTHY" if is_ready else "UNHEALTHY",
            "service": "anvi-search",
            "checks": probe.model_dump(),
        }
        return JSONResponse(status_code=200 if is_ready else 503, content=payload)
