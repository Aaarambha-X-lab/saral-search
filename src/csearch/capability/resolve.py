"""Which capabilities are EFFECTIVE, for a given tenant, right now.

    effective = deployment ∩ tenant ∩ runtime ∩ privacy ∩ health

Evaluated in that order and stopping at the FIRST failure, so the reason reported is
the most actionable one: "this tenant did not buy it" beats "no model on disk",
which beats "the box is busy right now".

declare.py is pure data; this module needs Postgres, the filesystem and metrics.
Keeping them apart is what lets the declaration be imported anywhere.

🔴 tests/capability/test_no_dynamic_lookup.py scans this whole package: no dynamic
import, no code evaluation, no getattr with a non-literal attribute name. A
capability name arriving from Postgres must never become a callable.
"""

from __future__ import annotations

import time
from collections.abc import Callable
from dataclasses import dataclass

from csearch.capability.declare import CAPABILITIES


@dataclass(frozen=True)
class PipelineKey:
    """Whose capabilities, under which pipeline.

    🔴 `pipeline`, NOT `profile` -- see capability/schema.py for why the distinction
    is a security one rather than a naming preference.
    """

    tenant_id: str
    pipeline: str = "default"


@dataclass(frozen=True)
class Unavailable:
    """Why one capability is not effective. `reason` is a gate name."""

    name: str
    reason: str
    detail: str


@dataclass(frozen=True)
class Resolution:
    effective: frozenset[str] = frozenset()
    unavailable: tuple[Unavailable, ...] = ()

    def is_on(self, name: str) -> bool:
        return name in self.effective

    def why_not(self, name: str) -> Unavailable | None:
        return next((u for u in self.unavailable if u.name == name), None)


def deployment_gate(raw: str | None) -> set[str]:
    """What this INSTALLATION may run, from CSEARCH_CAPABILITIES.

    ABSENT means "everything declared" -- the default for a dev box and for a
    single-tenant deployment that bought the lot.

    An EMPTY STRING means "nothing". That is an operator deliberately asking for a
    bare core, and reading it as "all" would silently switch the optional tier on.

    Unknown names are IGNORED rather than rejected, so a config naming a capability
    from a newer build does not stop an older one from starting.
    """
    if raw is None:
        return set(CAPABILITIES)
    named = {part.strip().lower() for part in raw.split(",") if part.strip()}
    return {n for n in named if n in CAPABILITIES}


class CapabilityDependencyError(Exception):
    """A requested activation whose prerequisite is not also active or requested."""


def validate_activation(requested: set[str], active: set[str]) -> None:
    """🔴 NO AUTO-CASCADE, deliberately.

    Enabling `personalize` while `signals` is off must FAIL, never quietly enable
    `signals`. Behavioural capture is a privacy decision requiring a DPIA, a consent
    surface, a retention period and a pepper-rotation policy -- and rotating the
    pepper orphans existing rows and breaks erasure for them, so it must be decided
    BEFORE the first event. A config toggle must not be able to start collecting
    personal data as a side effect.

    This function MUTATES NOTHING. That is the contract its test asserts, because
    asserting only the exception would pass even if a cascade ran first.
    """
    have = active | requested
    for name in sorted(requested):
        cap = CAPABILITIES.get(name)
        if cap is None:
            raise CapabilityDependencyError(f"unknown capability {name!r}")
        missing = [d for d in cap.requires if d not in have]
        if missing:
            raise CapabilityDependencyError(
                f"cannot enable {name!r}: missing prerequisites {missing}. "
                f"Enable them EXPLICITLY -- they are not switched on for you."
            )


class SuppressionLog:
    """Rate-limits the structured `capability_suppressed` event.

    A tripped breaker fires on every request. Logging each one would add a log storm
    to the load the breaker exists to shed.
    """

    def __init__(
        self, clock: Callable[[], float] | None = None, window_s: float = 60.0
    ) -> None:
        self._clock = clock or time.monotonic
        self._window = window_s
        self._seen: dict[tuple[str, str, str], float] = {}

    def should_emit(self, capability: str, tenant: str, gate: str) -> bool:
        now = self._clock()
        key = (capability, tenant, gate)
        last = self._seen.get(key)
        if last is not None and now - last < self._window:
            return False
        self._seen[key] = now
        return True


def resolve(
    key: PipelineKey,
    deployment: str | None,
    tenant_enabled: set[str],
    probes: dict[str, bool],
    privacy_acked: set[str],
    tripped: set[str],
) -> Resolution:
    """The four gates, in order. First failure wins.

    Kept a PURE function taking six explicit inputs so every gate can be driven
    directly in a test without a database, a filesystem or a clock.
    Services.capabilities() is the one place that assembles the real six.
    """
    allowed = deployment_gate(deployment)
    effective: set[str] = set()
    unavailable: list[Unavailable] = []

    for name in sorted(CAPABILITIES):
        cap = CAPABILITIES[name]
        if name not in allowed:
            unavailable.append(
                Unavailable(name, "deployment", "not in CSEARCH_CAPABILITIES")
            )
            continue
        if name not in tenant_enabled:
            unavailable.append(
                Unavailable(name, "tenant", f"not enabled for {key.tenant_id}")
            )
            continue
        failed = [p for p in cap.needs_runtime if not probes.get(p, False)]
        if failed:
            unavailable.append(
                Unavailable(name, "runtime", f"probe failed: {', '.join(failed)}")
            )
            continue
        if cap.privacy_sensitive and name not in privacy_acked:
            unavailable.append(
                Unavailable(
                    name,
                    "privacy",
                    "behavioural capture requires an explicit DPIA acknowledgement",
                )
            )
            continue
        if name in tripped:
            unavailable.append(Unavailable(name, "health", "circuit breaker open"))
            continue
        effective.add(name)

    return Resolution(
        effective=frozenset(effective), unavailable=tuple(unavailable)
    )
