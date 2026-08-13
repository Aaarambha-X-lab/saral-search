"""Token bucket behaviour.

Time is passed in rather than read, so these are deterministic -- a rate-limit
test that sleeps is slow AND flaky, and the one that matters (refill over an
hour) cannot be written at all.
"""

from csearch.observe.ratelimit import Bucket, RateLimiter

T0 = 1_000_000.0


def test_a_new_caller_is_not_throttled_on_its_first_request():
    """The bucket starts FULL. Starting empty would make every deployment's
    first search fail while it filled."""
    limiter = RateLimiter(default_per_minute=60)
    allowed, retry = limiter.check("key-1", T0)
    assert allowed and retry == 0


def test_the_allowance_is_spent_and_then_refused():
    limiter = RateLimiter(default_per_minute=60, burst=3)
    assert [limiter.check("k", T0)[0] for _ in range(3)] == [True, True, True]
    allowed, retry = limiter.check("k", T0)
    assert not allowed
    assert retry >= 1


def test_tokens_refill_over_time():
    limiter = RateLimiter(default_per_minute=60, burst=1)  # 1/second
    assert limiter.check("k", T0)[0]
    assert not limiter.check("k", T0)[0]
    assert limiter.check("k", T0 + 1.0)[0], "a token should have refilled after a second"


def test_refill_is_PROPORTIONAL_not_whole_tokens():
    """A caller polling every 100ms must accumulate credit. Rounding refill down
    to whole tokens would throttle it to zero however generous the rate."""
    bucket = Bucket(capacity=10, refill_per_second=10, tokens=0.0, last_refill=T0)
    assert not bucket.take(T0 + 0.05)  # half a token
    assert bucket.take(T0 + 0.15)  # now past one


def test_the_bucket_never_exceeds_its_capacity():
    """An idle caller must not bank an unbounded burst."""
    limiter = RateLimiter(default_per_minute=60, burst=5)
    for _ in range(5):
        limiter.check("k", T0)
    # Idle for an hour.
    allowed = [limiter.check("k", T0 + 3600 + i * 0.001)[0] for i in range(10)]
    assert allowed.count(True) == 5, "banked more than one bucket's worth"


def test_callers_are_limited_INDEPENDENTLY():
    """One customer exhausting its allowance must not throttle another."""
    limiter = RateLimiter(default_per_minute=60, burst=1)
    assert limiter.check("acme", T0)[0]
    assert not limiter.check("acme", T0)[0]
    assert limiter.check("rival", T0)[0], "a rival's traffic was throttled by ours"


def test_retry_after_is_never_zero_when_refused():
    """`Retry-After: 0` invites an immediate retry that also fails, turning a
    rate limit into a busy loop."""
    limiter = RateLimiter(default_per_minute=60, burst=1)
    limiter.check("k", T0)
    allowed, retry = limiter.check("k", T0)
    assert not allowed and retry >= 1


def test_retry_after_is_roughly_right():
    limiter = RateLimiter(default_per_minute=6, burst=1)  # one per 10s
    limiter.check("k", T0)
    _, retry = limiter.check("k", T0)
    assert 9 <= retry <= 11


def test_a_per_key_limit_overrides_the_default():
    limiter = RateLimiter(default_per_minute=60)
    assert limiter.check("vip", T0, per_minute=1)[0]
    assert not limiter.check("vip", T0, per_minute=1)[0]
    # A different key on the default is unaffected.
    assert limiter.check("normal", T0)[0]


def test_a_limit_of_zero_means_UNLIMITED_not_blocked():
    """Stated explicitly. Reading 0 as "allow nothing" would turn a
    misconfiguration into a total outage, and 0 is far likelier to be a
    mistake than an intent to block every request."""
    limiter = RateLimiter(default_per_minute=0)
    assert all(limiter.check("k", T0)[0] for _ in range(100))


def test_changing_a_keys_limit_does_not_hand_out_a_free_full_bucket():
    """Otherwise raising a limit would instantly forgive a caller that was
    already throttled, and lowering it could be gamed by toggling."""
    limiter = RateLimiter(default_per_minute=60)
    for _ in range(5):
        limiter.check("k", T0, per_minute=5)
    assert not limiter.check("k", T0, per_minute=5)[0]
    # Raise the limit; the caller gets the new ceiling but not a reset.
    allowed, _ = limiter.check("k", T0, per_minute=50)
    assert not allowed, "raising the limit reset the bucket"


def test_forget_drops_a_callers_state():
    limiter = RateLimiter(default_per_minute=60, burst=1)
    limiter.check("k", T0)
    assert not limiter.check("k", T0)[0]
    limiter.forget("k")
    assert limiter.check("k", T0)[0]


def test_it_is_safe_under_concurrent_callers():
    """uvicorn runs sync endpoints in a threadpool, so two requests for the same
    key genuinely race. Without the lock, a read-modify-write lets both through
    when only one should pass -- and the failure is rare enough to look like a
    flaky test rather than a bug.
    """
    import threading

    limiter = RateLimiter(default_per_minute=60, burst=50)
    allowed: list[bool] = []
    guard = threading.Lock()

    def hammer():
        for _ in range(20):
            ok, _ = limiter.check("shared", T0)
            with guard:
                allowed.append(ok)

    threads = [threading.Thread(target=hammer) for _ in range(10)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()

    # 200 attempts at the same instant against a 50-token bucket.
    assert allowed.count(True) == 50, f"let through {allowed.count(True)}, expected exactly 50"
