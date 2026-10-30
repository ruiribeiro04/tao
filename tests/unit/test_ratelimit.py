from __future__ import annotations

from top_anime_openings.ratelimit import TokenBucketRateLimiter


class FakeClock:
    def __init__(self) -> None:
        self.now = 0.0

    def __call__(self) -> float:
        return self.now


def test_token_bucket_allows_burst_then_blocks() -> None:
    clock = FakeClock()
    limiter = TokenBucketRateLimiter(capacity=2, refill_rate=1, clock=clock)

    assert limiter.try_acquire() is True
    assert limiter.try_acquire() is True
    assert limiter.try_acquire() is False

    clock.now += 1.0
    assert limiter.try_acquire() is True


def test_token_bucket_does_not_exceed_capacity() -> None:
    clock = FakeClock()
    limiter = TokenBucketRateLimiter(capacity=2, refill_rate=10, clock=clock)

    clock.now += 100.0
    assert limiter.try_acquire() is True
    assert limiter.try_acquire() is True
    assert limiter.try_acquire() is False
