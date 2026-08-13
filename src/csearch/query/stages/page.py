from collections.abc import Callable
from datetime import UTC, datetime

from csearch.experience.repository import PageRepository
from csearch.experience.resolver import PageResolver
from csearch.experience.trigger import PageTrigger
from csearch.model.context import QueryContext
from csearch.model.plan import Boost, RetrievalPlan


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
                if self._apply_behaviour(ctx, widget):
                    # Behavioural widgets change the QUERY, not the layout.
                    # Emitting them into a zone as well would put an
                    # unrenderable item into what PresentStage builds.
                    continue
                ctx.output.zones.setdefault(zone, []).append(
                    {
                        "rule_id": f"page:{res.page.page_id}",
                        "style": widget["type"],
                        "payload": widget,
                    }
                )
        return ctx

    def _apply_behaviour(self, ctx: QueryContext, widget: dict) -> bool:
        """Translate a behavioural widget into the plan. True if it was one.

        Writes the SAME plan fields RulesStage writes -- `elevate_ids` for a pin,
        `boosts` for a boost -- rather than inventing a parallel mechanism.
        RetrieveStage already copies merchandising intent onto both fusion
        branches, and a second path would have to duplicate that, then drift.

        Until this existed, a `boost_bury` or `pinned_products` widget was
        stored, validated, and rendered into a zone where nothing could draw it:
        it looked configured, raised nothing, and changed no ranking. That is the
        failure mode this codebase keeps paying for, so it is worth naming --
        the widget existing is not the same as the widget working.

        PERSONALISATION needs nothing beyond this. The segment is part of the
        page TRIGGER, so the resolver already picks a profile variant over the
        generic page at the same depth; a per-segment boost is therefore just a
        variant page carrying different widgets, with no second targeting
        concept to learn or debug.
        """
        kind = widget.get("type")
        if kind not in ("boost_bury", "pinned_products"):
            return False

        # The plan is normally created by RulesStage, which runs AFTER this one.
        # Creating it here is safe and is what makes "a page is the baseline and
        # rules layer on top" true rather than aspirational: RulesStage guards
        # with `if ctx.plan is None`, so it reuses this one and adds to it.
        # Without this, page boosts would land on None and raise mid-query.
        if ctx.plan is None:
            ctx.plan = RetrievalPlan()

        if kind == "boost_bury":
            # Multiplicative, so a factor below 1 IS the bury. One mechanism,
            # nothing to keep in step.
            ctx.plan.boosts.append(
                Boost(
                    field=widget["field"],
                    value=widget["value"],
                    factor=widget["factor"],
                )
            )
            return True
        if kind == "pinned_products":
            # extend, not assign: a page may carry several pin widgets, and
            # order is the merchandiser's intent.
            ctx.plan.elevate_ids.extend(widget["doc_ids"])
            return True
        return False
