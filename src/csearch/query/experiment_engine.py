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

        routing_id = session_id or ctx.input.profile or ctx.input.raw or "anonymous"
        selected = self._experiment.select(routing_id)

        ctx.diag.notes["experiment_id"] = self._experiment.experiment_id
        ctx.diag.notes["experiment_variant"] = selected.name

        return selected.pipeline.run(ctx)


def parse_experiment_spec(raw: str) -> tuple[str, list[tuple[str, int]], str]:
    """Parse `CSEARCH_EXPERIMENT_SPEC` (`<exp_id>:<pipelineA>=<pct>,<pipelineB>=<pct>[:<salt>]`).

    Example:
      `"hybrid_ab_v1:default=50,treatment=50:q4_salt"`
    """
    parts = [p.strip() for p in raw.split(":")]
    if len(parts) not in (2, 3) or not parts[0] or not parts[1]:
        raise ValueError(
            "experiment spec must look like '<exp_id>:<pipeline>=<pct>,<pipeline>=<pct>[:<salt>]'"
        )
    exp_id = parts[0]
    salt = parts[2] if len(parts) == 3 else ""
    arms: list[tuple[str, int]] = []
    for item in parts[1].split(","):
        if "=" not in item:
            raise ValueError(f"invalid variant arm {item!r}; expected '<pipeline>=<pct>'")
        name, pct_raw = item.split("=", 1)
        name = name.strip()
        pct = int(pct_raw.strip())
        if not name or pct < 0 or pct > 100:
            raise ValueError(f"invalid variant arm {item!r}")
        arms.append((name, pct))
    if not arms or sum(p for _, p in arms) != 100:
        raise ValueError("experiment variant percentages must sum to 100")
    return exp_id, arms, salt
