from typing import Literal

from pydantic import BaseModel

# Re-exported from model/ so every existing `from csearch.experience.trigger
# import PageType` keeps working. The DEFINITION lives in model/enums.py
# because model/ must import nothing.
from csearch.model.enums import PageType  # noqa: F401

# How far a page's trigger reaches DOWN the hierarchy. Not the query match modes
# (all/any/partial on TERMS) -- these traverse the category path.
#
#   partial  applies to this path and everything beneath it. The default,
#            because it is the behaviour every page shipped before modes
#            existed, and changing the default would silently stop them all
#            from inheriting downward.
#   exact    applies to this path ONLY.
#
# `any` -- segments matching anywhere rather than as a prefix -- is deliberately
# ABSENT rather than accepted-and-ignored. It cannot be enumerated from the
# request, so it needs a store query. Accepting it and quietly treating it as
# partial would let merchandisers author pages that do not do what they say.
TriggerMatchMode = Literal["exact", "partial"]


class PageTrigger(BaseModel):
    """What selects a page: page type, navigation path, and user segment.

    `frozen=True` because triggers are used as dict keys and set members while
    walking candidates. Mutable would fail at runtime, inside the resolver,
    rather than here.

    `nav_state` is a TUPLE, not a list, for the same reason. Its order is the
    navigation path itself -- ("mens", "shoes") is not the same page as
    ("shoes", "mens").

    `profile` is a user segment RECEIVED with the request. It is never computed
    here: segment membership belongs to the commerce platform, which syncs it
    from its own database (behaviour model §5).
    """

    model_config = {"frozen": True}

    page_type: PageType
    nav_state: tuple[str, ...] = ()
    profile: str | None = None
    match_mode: TriggerMatchMode = "partial"

    @property
    def depth(self) -> int:
        """Path length. This IS the specificity -- derived, never authored.

        There is deliberately no priority integer: `mens > shoes` outranks
        `mens` because it is deeper, not because a merchandiser numbered it
        (design §2.2).
        """
        return len(self.nav_state)

    def key(self) -> str:
        """Stable, readable identity. Appears in diag and as the stored key."""
        return f"{self.page_type}:{'>'.join(self.nav_state)}@{self.profile or ''}"


def candidates(trigger: PageTrigger) -> list[PageTrigger]:
    """Every page that could serve this request, MOST SPECIFIC FIRST.

    The resolver takes the first one that exists; this function decides what
    "most specific" means, and that is the whole design (spec §2.2):

      1. DEPTH BEFORE BREADTH. A deeper nav_state outranks a shallower one.
      2. PROFILE BEFORE GENERIC, AT THE SAME DEPTH ONLY. A profile page at
         depth 2 beats a generic page at depth 2, but never beats a generic
         page at depth 3. This is what makes A/B testing and personalisation
         the same mechanism rather than two subsystems.

    Depth 0 is the default page, so the walk always terminates with it. A
    deployment lacking a default page is a configuration error, not a 404.
    """
    out: list[PageTrigger] = []
    for depth in range(trigger.depth, -1, -1):
        path = trigger.nav_state[:depth]
        if trigger.profile:
            out.append(
                PageTrigger(
                    page_type=trigger.page_type,
                    nav_state=path,
                    profile=trigger.profile,
                )
            )
        out.append(PageTrigger(page_type=trigger.page_type, nav_state=path))
    return out
