"""DEL-03: token bucket rate limiter."""

import asyncio
import time

import pytest

from bot.delivery.token_bucket import TokenBucket

pytestmark = pytest.mark.asyncio


async def test_acquire_within_rate_does_not_sleep():
    bucket = TokenBucket(rate=25)
    start = time.monotonic()
    for _ in range(5):
        await bucket.acquire()
    elapsed = time.monotonic() - start
    assert elapsed < 0.1, f"5 tokens at rate=25 should be instant, took {elapsed}s"
    assert bucket.rate_limited_count == 0


async def test_acquire_beyond_rate_delays():
    bucket = TokenBucket(rate=10)
    start = time.monotonic()
    for _ in range(11):
        await bucket.acquire()
    elapsed = time.monotonic() - start
    assert elapsed >= 0.09, f"11th token at rate=10 should sleep ~0.1s, elapsed={elapsed}"
    assert bucket.rate_limited_count >= 1


async def test_acquire_refills_over_time():
    bucket = TokenBucket(rate=1)
    await bucket.acquire()  # drain the one token
    await asyncio.sleep(1.05)
    start = time.monotonic()
    await bucket.acquire()
    assert time.monotonic() - start < 0.1


async def test_token_bucket_rate_stored():
    bucket = TokenBucket(rate=25)
    assert bucket._rate == 25


async def test_invalid_rate_raises():
    with pytest.raises(ValueError):
        TokenBucket(rate=0)
