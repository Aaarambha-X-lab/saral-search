"""Capability declarations: what this build CAN contain, as data.

Nothing here reads a database, touches the filesystem or imports another csearch
module. Resolution -- which capabilities are actually effective for a given tenant
right now -- lives in capability/resolve.py and needs Postgres, probes and metrics.
Keeping the two apart is what lets this module be a pure, importable statement of
the product's shape.

🔴 The registry is IN CODE. The database stores only booleans naming these entries.
If a name from the database were ever resolved to a callable, Postgres write access
would become code execution -- forbidden by
tests/capability/test_no_dynamic_lookup.py, which scans this package's source.
"""

from __future__ import annotations

import re
from collections.abc import Mapping
from dataclasses import dataclass
from types import MappingProxyType

_NAME = re.compile(r"^[a-z][a-z0-9_]*$")


@dataclass(frozen=True)
class Capability:
    """One optional unit of the product.

    Core is NOT a capability. Core is always present, and it owns the pipeline
    skeleton these declarations plug into.
    """

    name: str
    slots: tuple[str, ...]
    endpoints: tuple[str, ...]
    requires: tuple[str, ...] = ()
    needs_runtime: tuple[str, ...] = ()
    privacy_sensitive: bool = False

    def __post_init__(self) -> None:
        if not _NAME.match(self.name or ""):
            raise ValueError(
                f"capability name {self.name!r} must be lower_snake_case: it is a "
                f"database value and a JSON key in GET /capabilities"
            )
        # Pairs written out rather than `getattr(self, attr)` over a name list.
        # tests/capability/test_no_dynamic_lookup.py forbids getattr with a
        # non-literal attribute name anywhere in this package, and that rule is
        # worth more as an ABSOLUTE than as one with an exemption carved out for
        # four fields. The scan caught this line on its first run.
        for attr, value in (
            ("slots", self.slots),
            ("endpoints", self.endpoints),
            ("requires", self.requires),
            ("needs_runtime", self.needs_runtime),
        ):
            if not isinstance(value, tuple):
                raise TypeError(
                    f"{self.name}.{attr} must be a tuple, got "
                    f"{type(value).__name__}: frozen guards rebinding, not "
                    f"mutation, so a list here would stay mutable"
                )


@dataclass(frozen=True)
class Slot:
    """One position in the pipeline.

    `core=True` means the stage is always present and no capability may claim it.
    `core=False` means a capability fills it, and an unfilled slot is OMITTED from
    the pipeline -- never stubbed with a no-op, because a no-op appears in
    `diag.stages` with `ms: 0.0` and reads as "it ran and did nothing", which is
    indistinguishable from the silent failures this framework exists to remove.
    """

    name: str
    core: bool


# 🔴 THE ORDER IS THE DESIGN, and core owns it. A capability declares which slot it
# may fill; it can never declare where the slot goes. Three of these adjacencies
# were each bought with a real defect:
#
#   synonyms BEFORE rules    reversed, a rule matches the raw query while retrieval
#                            uses the expanded one, so a merchandiser's rule
#                            silently stops applying to its own searches.
#   page BEFORE rules        the page is the baseline layout and rules layer on
#                            top. Reversed, an override renders BELOW its target.
#   attributes BEFORE spell  "blackish" is a variant of a catalogue colour, not a
#                            typo. The speller would suggest "blackest" (2 edits)
#                            over "black" (3), confidently correcting a word that
#                            was already right.
#
# Pinned by tests/query/test_frozen_pipeline_order.py, which asserts both the whole
# sequence and those three adjacencies individually, and was proven to discriminate
# by reordering two stages and watching the specific adjacency assertion fire.
#
# ⚠️ `redirects` is NOT a slot. It is already implemented inside rules/engine.py:66
# (ctx.output.redirect) and already short-circuits, so it belongs to the `rules`
# capability and needs no position of its own.
SKELETON: tuple[Slot, ...] = (
    Slot("parse", core=True),
    Slot("synonyms", core=False),
    Slot("page", core=False),
    Slot("rules", core=False),
    Slot("retrieve", core=True),
    Slot("rerank", core=False),
    Slot("navigate", core=True),
    Slot("attributes", core=True),
    Slot("spell", core=False),
    Slot("constraints", core=True),
    Slot("present", core=True),
)

# Derived, never hand-maintained: a second literal would drift from the first.
CAPABILITY_SLOTS: tuple[str, ...] = tuple(s.name for s in SKELETON if not s.core)


class RegistryError(Exception):
    """A malformed capability registry. Raised at IMPORT time, not request time."""


_DECLARED: tuple[Capability, ...] = (
    Capability(
        name="cms",
        slots=("page",),
        endpoints=("/pages", "/pages/resolve"),
    ),
    Capability(
        name="rules",
        # `redirects` is NOT a slot: it is already inside rules/engine.py and
        # already short-circuits the pipeline.
        slots=("rules", "synonyms"),
        endpoints=("/rules", "/synonyms"),
    ),
    Capability(
        name="semantic",
        # No slot: the vector branch lives INSIDE retrieve, which is core. Turning
        # `semantic` off narrows retrieve to one branch rather than removing a
        # stage -- which is why it declares no slot but does declare a probe.
        slots=(),
        endpoints=(),
        needs_runtime=("embedder_model",),
    ),
    Capability(
        name="rerank",
        slots=("rerank",),
        endpoints=(),
        needs_runtime=("reranker_model",),
    ),
    Capability(
        name="signals",
        slots=(),
        endpoints=("/events", "/privacy/export", "/privacy/erase"),
        needs_runtime=("event_pepper",),
        privacy_sensitive=True,
    ),
    Capability(
        name="recommend",
        slots=(),
        endpoints=("/recommend",),
        # Deliberately NOT ("signals",): recommend/ is structural today and works
        # with zero events. A behavioural variant arrives as its own capability.
        requires=(),
    ),
    Capability(
        name="personalize",
        slots=(),
        endpoints=(),
        requires=("signals",),
        privacy_sensitive=True,
    ),
    Capability(name="migrate", slots=(), endpoints=()),
)


def validate_registry(registry: Mapping[str, Capability]) -> None:
    """Reject a registry that cannot produce a well-defined pipeline.

    Called at import time below, so a bad declaration fails the build. Every check
    here is a product ambiguity, not a style preference.
    """
    problems: list[str] = []

    for key, cap in registry.items():
        if key != cap.name:
            problems.append(f"registry key {key!r} does not match name {cap.name!r}")

    # Slots must exist and be claimed at most once: two claimants would make the
    # winner depend on dictionary order.
    claimed: dict[str, str] = {}
    for cap in registry.values():
        for slot in cap.slots:
            if slot not in CAPABILITY_SLOTS:
                problems.append(
                    f"{cap.name} claims slot {slot!r}, which core does not own; "
                    f"known slots: {list(CAPABILITY_SLOTS)}"
                )
            elif slot in claimed:
                problems.append(
                    f"slot {slot!r} claimed by both {claimed[slot]} and {cap.name}"
                )
            else:
                claimed[slot] = cap.name

    for cap in registry.values():
        for dep in cap.requires:
            if dep not in registry:
                problems.append(f"{cap.name} requires {dep!r}, which is not declared")

    visiting: set[str] = set()
    done: set[str] = set()

    def walk(name: str, trail: tuple[str, ...]) -> None:
        if name in done or name not in registry:
            return
        if name in visiting:
            problems.append(f"requires cycle: {' -> '.join((*trail, name))}")
            return
        visiting.add(name)
        for dep in registry[name].requires:
            walk(dep, (*trail, name))
        visiting.discard(name)
        done.add(name)

    for name in registry:
        walk(name, ())

    if problems:
        raise RegistryError("invalid capability registry:\n  " + "\n  ".join(problems))


CAPABILITIES: Mapping[str, Capability] = MappingProxyType(
    {c.name: c for c in _DECLARED}
)

# Fail the BUILD, not a request. An invalid registry that only surfaced when a
# tenant hit an endpoint would be a deploy-time defect discovered in production.
validate_registry(CAPABILITIES)
