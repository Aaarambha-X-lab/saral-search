"""The health gate: should an expensive capability run RIGHT NOW.

VPS3 is 4 cores with no GPU, and reranking is measured at 112ms -> 266ms. Under
concurrency the cross-encoder is the queueing bottleneck, and an unbounded queue on
4 cores is a total outage rather than a degradation.

⚠️ The breaker must DEGRADE, never fail. A tripped `rerank` still returns 200 with
results, just unreranked. A breaker that turns a slow search into a failed search is
worse than the queue it was protecting.

The clock is injected so tests drive time directly rather than sleeping.
"""

from __future__ import annotations

import time
from collections import deque
from collections.abc import Callable


class HealthWindow:
    """A rolling latency window with a p95 trip threshold."""

    def __init__(
        self,
        clock: Callable[[], float] = time.monotonic,
        p95_threshold_ms: float = 400.0,
        window_s: float = 60.0,
        min_samples: int = 10,
    ) -> None:
        self._clock = clock
        self._threshold = p95_threshold_ms
        self._window = window_s
        self._min = min_samples
        self._samples: deque[tuple[float, float]] = deque()

    def record(self, latency_ms: float) -> None:
        self._samples.append((self._clock(), latency_ms))
        self._evict()

    def _evict(self) -> None:
        cutoff = self._clock() - self._window
        while self._samples and self._samples[0][0] < cutoff:
            self._samples.popleft()

    def p95(self) -> float:
        self._evict()
        if not self._samples:
            return 0.0
        values = sorted(v for _, v in self._samples)
        idx = min(len(values) - 1, int(round(0.95 * (len(values) - 1))))
        return values[idx]

    def tripped(self) -> bool:
        """Too few samples is NOT tripped.

        One slow request after a restart, while the ONNX session is still warming,
        is not a trend -- and tripping on it would take reranking away from the
        first user of every deploy.
        """
        self._evict()
        if len(self._samples) < self._min:
            return False
        return self.p95() > self._threshold
