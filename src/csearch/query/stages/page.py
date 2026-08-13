from collections.abc import Callable
from datetime import UTC, datetime

from csearch.experience.repository import PageRepository
from csearch.experience.resolver import PageResolver
from csearch.experience.trigger import PageTrigger
from csearch.model.context import QueryContext


class PageStage:
    """Resolves ONE page for this request and composes its widgets into zones.

    The client no longer names a page. The system resolves it from
    (page_type, nav_state, profile), exactly as Endeca did -- that inversion is
    the entire point of this stage (behaviour model §1).

    Runs BEFORE RulesStage so a page is the baseline and rules layer on top.

    Writes the same item shape RulesStage writes -- rule_id, style, payload --
    so PresentStage renders pages with no change. `rule_id` carries the trigger
    key, because a merchandiser looking at an unexpected widget must be able to
    tell which page placed it.

    `now` is injected so schedule behaviour is testable without freezing the
    system clock.
    """

    name = "page"

    def __init__(
        self, pages: PageRepository, now: Callable[[], datetime] | None = None
    ) -> None:
        self._resolver = PageResolver(pages)
        self._now = now or (lambda: datetime.now(UTC))

    def run(self, ctx: QueryContext) -> QueryContext:
        trigger = PageTrigger(
            page_type=ctx.input.page_type,
            nav_state=tuple(ctx.input.nav_state),
            profile=ctx.input.profile,
        )
        res = self._resolver.resolve(
            ctx.input.tenant_id, ctx.input.site_id, trigger, self._now()
        )

        # Recorded even when nothing matched: "why is NO page showing?" needs an
        # answer as much as "why is THIS page showing?".
        # KEYS, not the Candidate objects. diag is serialised into the /search
        # response, so it must stay primitive: putting an internal dataclass here
        # would make a public response shape depend on it. The per-candidate
        # verdicts exist for the workbench Inspector, which calls the resolver
        # directly and does not read diag.
        ctx.diag.notes["page_resolution"] = {
            "considered": [c.key for c in res.considered],
            "matched": res.matched,
            "reason": res.reason,
        }
        if res.page is None:
            return ctx

        for zone, widgets in res.page.zones.items():
            for widget in widgets:
                ctx.output.zones.setdefault(zone, []).append(
                    {
                        "rule_id": f"page:{res.page.page_id}",
                        "style": widget["type"],
                        "payload": widget,
                    }
                )
        return ctx
