"""FastAPI composition root for Anvi Search (`csearch`)."""

import logging
import pathlib

from fastapi import FastAPI
from fastapi.staticfiles import StaticFiles

from csearch.api.config import ensure_django_settings_env
from csearch.api.routes.agent_routes import register_agent_routes
from csearch.api.routes.feed_routes import register_feed_routes
from csearch.api.routes.health_routes import (
    HEALTH_OPTIONAL_TABLES,
    HEALTH_REQUIRED_TABLES,
    register_health_routes,
)
from csearch.api.routes.merchandising_routes import register_merchandising_routes
from csearch.api.routes.search_routes import register_search_routes
from csearch.api.security import services

_REPO_ROOT = pathlib.Path(__file__).resolve().parents[3]


class _LicenseAttestationAsgiMiddleware:
    """Pure ASGI middleware attaching license edition headers without touching `receive`.

    Using pure ASGI instead of Starlette `BaseHTTPMiddleware` preserves mounted
    Django/Wagtail ASGI sub-applications (`/workbench/`), which listen directly
    for `http.disconnect` on `receive`.
    """

    def __init__(self, app) -> None:
        self.app = app

    async def __call__(self, scope, receive, send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return

        async def send_with_license_headers(message) -> None:
            if message["type"] == "http.response.start":
                lic = services().license_attestation
                headers = list(message.get("headers", []))
                headers.append(
                    (b"x-anvi-license-mode", lic.edition.encode("ascii"))
                )
                if lic.license_id:
                    headers.append(
                        (b"x-anvi-license-id", lic.license_id.encode("ascii"))
                    )
                message = {**message, "headers": headers}
            await send(message)

        await self.app(scope, receive, send_with_license_headers)


def create_app() -> FastAPI:
    app = FastAPI(title="Anvi", version="0.1.0")
    app.add_middleware(_LicenseAttestationAsgiMiddleware)

    api_static = pathlib.Path(__file__).parent / "static"
    if api_static.is_dir():
        app.mount("/static", StaticFiles(directory=api_static), name="api-static")

    web_out = _REPO_ROOT / "web" / "out"
    next_static = web_out / "_next"
    if next_static.is_dir():
        app.mount("/_next", StaticFiles(directory=next_static), name="next-static")
    web_fonts = web_out / "fonts"
    if web_fonts.is_dir():
        app.mount("/fonts", StaticFiles(directory=web_fonts), name="web-fonts")
    web_images = web_out / "images"
    if web_images.is_dir():
        app.mount("/images", StaticFiles(directory=web_images), name="web-images")

    register_health_routes(app)
    register_search_routes(app)
    register_merchandising_routes(app)
    register_feed_routes(app)
    register_agent_routes(app)

    _mount_workbench(app)
    return app


def _mount_workbench(app: FastAPI) -> None:
    """Mount the Wagtail merchandiser workbench as an ASGI sub-app at /workbench."""
    ensure_django_settings_env()
    try:
        import django
        from django.conf import settings as django_settings
        from django.core.asgi import get_asgi_application

        django.setup()

        static_root = pathlib.Path(django_settings.STATIC_ROOT)
        if static_root.is_dir():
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
    except Exception as exc:  # noqa: BLE001  # pragma: no cover
        logging.getLogger(__name__).error(
            "workbench NOT mounted (%s); search still serves. Run "
            "`manage.py migrate` and `manage.py collectstatic`.",
            exc,
        )


app = create_app()

__all__ = [
    "HEALTH_OPTIONAL_TABLES",
    "HEALTH_REQUIRED_TABLES",
    "app",
    "create_app",
    "services",
]
