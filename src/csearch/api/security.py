import logging
import subprocess
import time
from typing import Annotated

from fastapi import Depends, Header, HTTPException

from csearch.api.deps import Services, get_services
from csearch.auth.model import Principal, Scope
from csearch.auth.service import (
    AuthenticationError,
    AuthorizationError,
    bearer_token,
    require,
)
from csearch.capability.resolve import PipelineKey


def services() -> Services:
    """The process-wide Services shared between FastAPI and the mounted workbench."""
    return get_services()


def principal(
    authorization: Annotated[str | None, Header()] = None,
) -> Principal:
    """Who is calling, from a verified credential."""
    try:
        return services().auth.authenticate(bearer_token(authorization))
    except AuthenticationError as exc:
        logging.getLogger(__name__).info("authentication failed: %s", exc.reason)
        raise HTTPException(
            status_code=401,
            detail="invalid or missing credential",
            headers={"WWW-Authenticate": "Bearer"},
        ) from exc


def rate_limited(who: Principal) -> None:
    """429 when a credential exceeds its allowance."""
    svc = services()
    allowed, retry_after = svc.rate_limiter.check(
        who.key_id or "anonymous", time.monotonic()
    )
    if allowed:
        return
    raise HTTPException(
        status_code=429,
        detail="rate limit exceeded",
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
    """Gate a route on a capability being EFFECTIVE for the caller's tenant."""

    def dependency(who: Annotated[Principal, Depends(principal)]) -> None:
        resolution = services().capabilities(PipelineKey(who.tenant_id))
        if resolution.is_on(capability):
            return
        why = resolution.why_not(capability)
        if why is not None and why.reason in ("runtime", "health"):
            raise HTTPException(status_code=503, detail="temporarily unavailable")
        raise HTTPException(status_code=404)

    return dependency


def check_site(who: Principal, site_id: str | None) -> None:
    """403 for a site this credential may not touch -- never an empty result."""
    try:
        require(who, Scope.SEARCH if who.allows(Scope.SEARCH) else Scope.ADMIN, site_id)
    except AuthorizationError as exc:
        raise HTTPException(status_code=403, detail=str(exc)) from exc


def git_commit() -> str:
    """The deployed commit, for the attestation."""
    try:
        return subprocess.run(
            ["git", "rev-parse", "--short", "HEAD"],
            capture_output=True,
            text=True,
            check=True,
        ).stdout.strip()
    except (subprocess.SubprocessError, OSError):
        return "unknown"
