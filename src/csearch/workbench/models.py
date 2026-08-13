from django.contrib.auth.models import User
from django.db import models


class WorkbenchProfile(models.Model):
    """Binds a Wagtail login to exactly one tenant.

    The ONLY Django model this project owns (spec D2). Everything else the
    workbench edits -- pages, triggers, widgets -- stays pydantic in
    csearch.experience, so the screens and the API cannot drift.

    It exists because `X-Tenant-Id` is a placeholder that anyone able to set a
    header can forge (api/app.py). A tenant derived from the SESSION is the first
    thing in this repo that is not spoofable, and every workbench view reads it
    through context.tenant_of() rather than from the request.

    One tenant per user, deliberately. A merchandiser who genuinely works across
    two tenants gets two logins until there is a reason for more machinery; a
    many-to-many here would need a "current tenant" concept in the session, which
    is a second place for the answer to live.
    """

    user = models.OneToOneField(User, on_delete=models.CASCADE, related_name="workbench")
    tenant = models.CharField(max_length=64)
    sites = models.JSONField(
        default=list,
        help_text='Site ids this login may edit, e.g. ["US", "MX"]. '
        "The context bar's site selector is populated from this and refuses "
        "anything outside it.",
    )

    class Meta:
        verbose_name = "workbench profile"

    def __str__(self) -> str:
        return f"{self.user} -> {self.tenant}"
