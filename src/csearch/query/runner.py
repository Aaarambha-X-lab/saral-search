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
            entry: dict[str, object] = {"name": stage.name}
            try:
                result = stage.run(ctx)
                if result is None:
                    # A stage that mutates ctx but forgets `return ctx` is a far more
                    # common bug than one that raises. Without this guard the next
                    # line would raise AttributeError OUTSIDE the try, killing the
                    # whole pipeline — the exact failure this runner exists to prevent.
                    raise TypeError(f"stage {stage.name!r} returned None, expected QueryContext")
                ctx = result
            except Exception as exc:
                entry["error"] = str(exc)
            entry["ms"] = round((time.perf_counter() - started) * 1000, 2)
            ctx.diag.stages.append(entry)
        return ctx
