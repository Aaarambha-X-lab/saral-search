"""The resolution walk, as ONE component.

The screens spec is explicit that S5's side panel is "the same component as S1,
not a reimplementation". This module is that component: both screens call
`walk_rows`, so the verdict vocabulary and the advice text cannot drift between
"why is this page showing?" and "why does the preview look like this?" -- which
would be the most confusing possible pair of screens to disagree.
"""

from csearch.experience.resolver import PageResolver
from csearch.experience.trigger import PageTrigger

# What the merchandiser should DO about each verdict. The screen's entire value
# is that these differ: one message for every skipped candidate is the confusion
# the Inspector exists to remove.
ADVICE = {
    "absent": "no page here — create one",
    "draft": "a page exists but was never published — publish it",
    "expired": "its end date has passed — extend or archive it",
    "not_yet": "its start date is in the future",
    "archived": "deliberately retired — not a mistake",
    "exact_skipped": "an exact-only page, which does not apply at this depth",
    "matched": "RENDERS",
    "never_reached": "the walk stopped above this — nothing to fix here",
}

# Verdicts meaning "a page exists here", so a row can link to EDIT rather than
# CREATE.
EXISTS = {"draft", "expired", "not_yet", "archived", "exact_skipped", "matched"}


def parse_nav_state(raw: str) -> tuple[str, ...]:
    """`a > b > c` in any spacing, to ("a", "b", "c").

    Empty segments are dropped: a trailing ">" is a typing artefact, and an empty
    segment would produce a trigger key that matches nothing and explains
    nothing.
    """
    return tuple(part for part in (raw or "").replace(" ", "").split(">") if part)


def resolve_for(pages, tenant: str, site: str, trigger: PageTrigger, when, include_drafts=False):
    """Resolve, optionally letting drafts compete.

    🔴 `include_drafts` exists for PREVIEW ONLY and must never reach the query
    pipeline. A draft that could win a shopper's request is the one thing the
    status field exists to prevent, which is why this is a separate argument on a
    workbench helper rather than an option on PageResolver itself.
    """
    return PageResolver(pages).resolve(
        tenant, site, trigger, when, include_drafts=include_drafts
    )


def walk_rows(resolution, nav_state: tuple[str, ...]) -> list[dict]:
    """One row per candidate, with its verdict, advice and linkable nav_state."""
    return [
        {
            "key": candidate.key,
            "depth": candidate.depth,
            "verdict": candidate.verdict,
            "advice": ADVICE.get(candidate.verdict, candidate.verdict),
            "exists": candidate.verdict in EXISTS,
            "nav_state": ">".join(nav_state[: candidate.depth]),
        }
        for candidate in resolution.considered
    ]
