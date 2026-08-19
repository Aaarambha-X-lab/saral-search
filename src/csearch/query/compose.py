"""Build a PipelineRunner from the core skeleton and a set of providers.

query/runner.py has always claimed the stage signature is "what makes the pipeline
configuration rather than code". Until this module existed that claim was FALSE: the
list was hardcoded in api/deps.py with its rationale in a docstring.

The ORDER comes from the skeleton, never from the providers. A capability says which
slot it fills; it can never say where the slot goes. The three defect-bought
adjacencies live on `capability.declare.SKELETON` and are pinned by
tests/query/test_frozen_pipeline_order.py.
"""

from __future__ import annotations

from collections.abc import Callable, Mapping, Sequence

from csearch.capability.declare import Slot
from csearch.query.runner import PipelineRunner


def build_pipeline(
    skeleton: Sequence[Slot],
    providers: Mapping[str, object],
    predicates: Mapping[str, Callable[[], bool]] | None = None,
) -> PipelineRunner:
    """Walk the skeleton in order and take the provider for each filled slot.

    An unfilled OPTIONAL slot is OMITTED -- never stubbed with a no-op, because a
    no-op appears in diag.stages with ms: 0.0 and reads as "it ran and did nothing".

    An unfilled CORE slot RAISES: core is always present by definition, so a missing
    one is a wiring error, and a pipeline without `retrieve` would search nothing and
    report success.
    """
    known = {slot.name for slot in skeleton}
    unknown = set(providers) - known
    if unknown:
        raise ValueError(
            f"providers for slots core does not own: {sorted(unknown)}; "
            f"known slots: {sorted(known)}"
        )

    predicates = predicates or {}
    stages: list[object] = []
    for slot in skeleton:
        provider = providers.get(slot.name)
        if provider is None:
            if slot.core:
                raise ValueError(
                    f"core slot {slot.name!r} has no provider -- core is always "
                    f"present, so this is a wiring error rather than a disabled "
                    f"capability"
                )
            continue
        gate = predicates.get(slot.name)
        if gate is not None and not gate():
            continue
        stages.append(provider)
    return PipelineRunner(stages)
