import time
from typing import Protocol

from csearch.model.context import QueryContext


class Stage(Protocol):
    """Every stage has the same signature. That is what makes the pipeline
    configuration rather than code."""

    name: str

    def run(self, ctx: QueryContext) -> QueryContext: ...


class PipelineRunner:
    def __init__(self, stages: list[Stage]) -> None:
        self._stages = stages

    def run(self, ctx: QueryContext) -> QueryContext:
        for stage in self._stages:
            started = time.perf_counter()
            try:
                ctx = stage.run(ctx)
                entry = {"name": stage.name, "ms": round((time.perf_counter() - started) * 1000, 2)}
            except Exception as exc:
                entry = {
                    "name": stage.name,
                    "ms": round((time.perf_counter() - started) * 1000, 2),
                    "error": str(exc),
                }
            ctx.diag.stages.append(entry)
        return ctx
