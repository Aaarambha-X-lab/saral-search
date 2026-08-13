"""Per-credential rate limiting.

A token bucket rather than a fixed window, because a fixed window lets a caller
send its whole allowance in the last second of one window and again in the first
second of the next -- twice the intended rate at the moment it hurts most. A
bucket smooths that out and still allows a genuine burst up to its capacity.

🔴 IN-PROCESS, and that is a real limitation rather than an oversight.

The counters live in this process's memory, so N uvicorn workers permit N times
the configured rate, and a restart forgives everyone. VPS3 runs ONE worker
(`--workers 1`), which is why this is honest today -- but the moment that number
changes, so does the effective limit, and nothing will say so.

The fix when it matters is a shared counter (Redis), not a bigger number here.
Documented in docs/SECURITY.md rather than left for someone to discover.
"""

import threading
from dataclasses import dataclass, field


@dataclass
class Bucket:
    """One caller's allowance.

    `tokens` is a float: refill is proportional to elapsed time, and rounding it
    to whole tokens would make small intervals refill nothing at all -- a caller
    polling every 100ms would be throttled to zero however generous the rate.
    """

    capacity: float
    refill_per_second: float
    tokens: float
    last_refill: float

    def _refill(self, now: float) -> None:
        elapsed = max(0.0, now - self.last_refill)
        self.tokens = min(self.capacity, self.tokens + elapsed * self.refill_per_second)
        self.last_refill = now

    def take(self, now: float) -> bool:
        self._refill(now)
        if self.tokens >= 1.0:
            self.tokens -= 1.0
            return True
        return False

    def retry_after(self, now: float) -> int:
        """Whole seconds until one token is available, minimum 1.

        Rounded UP, and never zero: a `Retry-After: 0` invites an immediate
        retry that will also fail, which turns a rate limit into a busy loop.
        """
        self._refill(now)
        if self.tokens >= 1.0:
            return 0
        if self.refill_per_second <= 0:
            return 3600
        needed = 1.0 - self.tokens
        return max(1, int(needed / self.refill_per_second + 0.999))


@dataclass
class RateLimiter:
    """Token buckets keyed by credential.

    Keyed by `key_id`, NOT by IP. A storefront sits behind its own servers, so
    every request arrives from a handful of addresses and an IP limit would
    either throttle a whole customer as one caller or be set so high it stops
    limiting anything. The credential is the tenant-meaningful unit.
    """

    default_per_minute: int = 600
    burst: int | None = None
    _buckets: dict[str, Bucket] = field(default_factory=dict)
    _lock: threading.Lock = field(default_factory=threading.Lock)

    def _bucket_for(self, key: str, per_minute: int, now: float) -> Bucket:
        bucket = self._buckets.get(key)
        rate = per_minute / 60.0
        capacity = float(self.burst if self.burst is not None else per_minute)
        if bucket is None:
            # Starts FULL. A new credential's first request must not be
            # throttled while its bucket fills -- that would make every
            # deployment's first search fail.
            bucket = Bucket(capacity, rate, capacity, now)
            self._buckets[key] = bucket
        elif bucket.capacity != capacity or bucket.refill_per_second != rate:
            # The key's limit changed. Keep the tokens it has (capped) rather
            # than resetting: a rotation of limits should not hand out a free
            # full bucket to whoever was already at zero.
            bucket.capacity = capacity
            bucket.refill_per_second = rate
            bucket.tokens = min(bucket.tokens, capacity)
        return bucket

    def check(self, key: str, now: float, per_minute: int | None = None) -> tuple[bool, int]:
        """(allowed, retry_after_seconds).

        Locked because uvicorn runs sync endpoints in a threadpool: two requests
        for the same key genuinely race, and an unlocked read-modify-write would
        let both through when only one should pass.
        """
        limit = per_minute if per_minute is not None else self.default_per_minute
        if limit <= 0:
            # 0 means UNLIMITED, stated explicitly. The alternative reading --
            # "allow nothing" -- would turn a misconfiguration into a total
            # outage, and a limit of zero is far more likely to be a mistake.
            return True, 0
        with self._lock:
            bucket = self._bucket_for(key, limit, now)
            if bucket.take(now):
                return True, 0
            return False, bucket.retry_after(now)

    def forget(self, key: str) -> None:
        """Drop a caller's bucket. For tests, and for a revoked key."""
        with self._lock:
            self._buckets.pop(key, None)
