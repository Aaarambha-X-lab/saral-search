"""The context bar: tenant, site, as-of, profile.

One piece of state read by every screen (screens spec S0). `as-of` and `profile`
are NOT preview-only toggles -- they are triggers, so they change what every
screen shows: which pages are live in the tree, which page the inspector
resolves, what preview renders. That is the single most important anti-silo
decision in the screens spec, and it is why they live here rather than in each
view.
"""

from dataclasses import dataclass
from datetime import UTC, datetime

from django.core.exceptions import PermissionDenied

from csearch.workbench.models import WorkbenchProfile


class NoProfileError(PermissionDenied):
    """A logged-in user with no tenant binding.

    403, never a default tenant. A default would be the spoofable-tenancy hole
    with extra steps: whoever the default named would have their pages editable
    by any account that could log in.
    """


def profile_of(request) -> WorkbenchProfile:
    try:
        return request.user.workbench
    except (AttributeError, WorkbenchProfile.DoesNotExist):
        raise NoProfileError(
            "this login has no workbench profile; an administrator must bind it to a tenant"
        ) from None


def tenant_of(request) -> str:
    """The tenant, from the SESSION and nothing else.

    Never a form field, query parameter or header. Every workbench view derives
    its tenant here so there is exactly one place to audit, and a request that
    asks for another tenant is ignored rather than honoured.
    """
    return profile_of(request).tenant


def sites_of(request) -> list[str]:
    """Falls back to ["US"] for a profile with an empty site list, so an
    incompletely provisioned account can still be used and the gap is visible in
    the selector rather than as an IndexError."""
    return list(profile_of(request).sites) or ["US"]


def site_of(request) -> str:
    """The chosen site, constrained to the ones this login may see.

    A site the profile does not list falls back to the first allowed one rather
    than raising: that is a bookmark going stale, not an attack, and refusing it
    would strand the merchandiser on an error page. The constraint still holds --
    the unlisted site is never used.
    """
    allowed = sites_of(request)
    asked = request.GET.get("site")
    return asked if asked in allowed else allowed[0]


def as_of(request) -> datetime:
    """The context bar's `as-of`, always timezone-aware.

    A naive datetime here would compare against Page.start_time/end_time, which
    are timezone-aware, and raise deep inside is_live_at. A malformed value falls
    back to now rather than erroring: the merchandiser typed something odd into a
    date box, and an error page is a worse answer than the default.
    """
    raw = (request.GET.get("as_of") or "").strip()
    if not raw:
        return datetime.now(UTC)
    try:
        parsed = datetime.fromisoformat(raw)
    except ValueError:
        return datetime.now(UTC)
    return parsed if parsed.tzinfo else parsed.replace(tzinfo=UTC)


@dataclass(frozen=True)
class WorkbenchContext:
    """What the context bar holds, built once per request."""

    tenant: str
    site: str
    sites: list[str]
    when: datetime
    profile: str | None
    as_of_raw: str

    @classmethod
    def build(cls, request) -> "WorkbenchContext":
        return cls(
            tenant=tenant_of(request),
            site=site_of(request),
            sites=sites_of(request),
            when=as_of(request),
            # An empty profile box means "no segment", which is a real and
            # different query from any named segment -- not a missing value.
            profile=(request.GET.get("profile") or "").strip() or None,
            as_of_raw=(request.GET.get("as_of") or "").strip(),
        )

    def query(self, **overrides) -> str:
        """The context as a query string, so every cross-link between screens
        carries it.

        Screens spec §0: a screen that cannot be reached from the screen a
        merchandiser is already on does not get used -- and a link that drops the
        as-of date lands them on a different day's answer without saying so.
        """
        from urllib.parse import urlencode

        params = {"site": self.site}
        if self.as_of_raw:
            params["as_of"] = self.as_of_raw
        if self.profile:
            params["profile"] = self.profile
        params.update({k: v for k, v in overrides.items() if v not in (None, "")})
        return urlencode(params)
