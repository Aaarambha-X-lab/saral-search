"""The health gate must DEGRADE, not fail."""

from tests.evidence import spec_assertion

from csearch.capability.health import HealthWindow


class FakeClock:
    def __init__(self) -> None:
        self.now = 1000.0

    def __call__(self) -> float:
        return self.now

    def advance(self, seconds: float) -> None:
        self.now += seconds


@spec_assertion(requirement="R12", assertion="a quiet window trips nothing")
def test_quiet_window_is_healthy():
    w = HealthWindow(clock=FakeClock(), p95_threshold_ms=400.0, window_s=60.0)
    for _ in range(20):
        w.record(latency_ms=50.0)
    assert w.tripped() is False


@spec_assertion(
    requirement="R12", assertion="p95 latency above the threshold trips the breaker"
)
def test_slow_window_trips(observations):
    w = HealthWindow(clock=FakeClock(), p95_threshold_ms=400.0, window_s=60.0)
    for _ in range(20):
        w.record(latency_ms=800.0)
    observations["p95_ms"] = w.p95()
    assert w.tripped() is True


@spec_assertion(requirement="R12", assertion="the breaker recovers once the window clears")
def test_it_recovers(observations):
    """A breaker that never recovers is an outage with extra steps."""
    clock = FakeClock()
    w = HealthWindow(clock=clock, p95_threshold_ms=400.0, window_s=60.0)
    for _ in range(20):
        w.record(latency_ms=900.0)
    assert w.tripped() is True
    clock.advance(61.0)
    for _ in range(20):
        w.record(latency_ms=40.0)
    observations["p95_after_recovery_ms"] = w.p95()
    assert w.tripped() is False


@spec_assertion(
    requirement="R12",
    assertion="samples older than the window are discarded, not averaged in",
)
def test_old_samples_leave_the_window():
    clock = FakeClock()
    w = HealthWindow(clock=clock, p95_threshold_ms=400.0, window_s=60.0, min_samples=1)
    w.record(latency_ms=10_000.0)
    clock.advance(61.0)
    w.record(latency_ms=10.0)
    assert w.p95() < 400.0


@spec_assertion(
    requirement="R12",
    assertion="too few samples never trips -- one slow request is not a trend",
)
def test_a_single_slow_request_does_not_trip():
    """Tripping on n=1 would take reranking away from the first user after every
    restart, when the ONNX session is still warming."""
    w = HealthWindow(
        clock=FakeClock(), p95_threshold_ms=400.0, window_s=60.0, min_samples=10
    )
    w.record(latency_ms=5_000.0)
    assert w.tripped() is False
