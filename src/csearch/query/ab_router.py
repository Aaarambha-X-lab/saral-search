from __future__ import annotations

import hashlib
from collections.abc import Sequence
from dataclasses import dataclass

from csearch.model.context import QueryContext
from csearch.query.runner import PipelineRunner


def hash_bucket(identifier: str, salt: str = "") -> int:
    """Computes a deterministic bucket 0..99 for an identifier and salt."""
    key = f"{salt}:{identifier}".encode()
    digest = hashlib.sha256(key).hexdigest()
    return int(digest[:8], 16) % 100


@dataclass(frozen=True)
class Variant:
    name: str
    pipeline: PipelineRunner
    traffic_pct: int  # 0..100


@dataclass(frozen=True)
class Experiment:
    experiment_id: str
    variants: Sequence[Variant]
    salt: str = ""
    active: bool = True

    def select(self, identifier: str) -> Variant:
        if not self.variants:
            raise ValueError("Experiment has no variants declared")
        bucket = hash_bucket(identifier, self.salt)
        cumulative = 0
        for variant in self.variants:
            cumulative += variant.traffic_pct
            if bucket < cumulative:
                return variant
        # Fallback to the last variant if bucket >= sum(traffic_pct)
        return self.variants[-1]


class ExperimentRouter:
    """Routes queries to pipeline variants deterministically for A/B testing.

    Decorates execution with diag notes so telemetry and explainability show
    which variant served the search.
    """

    def __init__(
        self,
        experiment: Experiment | None = None,
        default_pipeline: PipelineRunner | None = None,
    ) -> None:
        self._experiment = experiment
        self._default = default_pipeline

    def run(self, ctx: QueryContext, session_id: str | None = None) -> QueryContext:
        if not self._experiment or not self._experiment.active:
            if self._default:
                return self._default.run(ctx)
            return ctx

        # Routing identifier precedence:
        # 1. Explicit session_id
        # 2. ctx.input.profile (e.g. user segment)
        # 3. Fallback to raw query text
        routing_id = session_id or ctx.input.profile or ctx.input.raw or "anonymous"
        selected = self._experiment.select(routing_id)

        ctx.diag.notes["experiment_id"] = self._experiment.experiment_id
        ctx.diag.notes["experiment_variant"] = selected.name

        return selected.pipeline.run(ctx)
