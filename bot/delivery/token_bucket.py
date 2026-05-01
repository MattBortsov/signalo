"""Token-bucket rate limiter for Telegram delivery (DEL-03)."""

from __future__ import annotations

import asyncio
import time

__all__ = ["TokenBucket"]


class TokenBucket:
    """Refills `rate` tokens per second; acquire() blocks when empty."""

    def __init__(self, rate: int) -> None:
        if rate <= 0:
            raise ValueError("rate must be positive")
        self._rate: int = rate
        self._tokens: float = float(rate)
        self._last_refill: float | None = None
        self._rate_limited_count: int = 0
        self._lock = asyncio.Lock()

    @property
    def tokens_available(self) -> float:
        return self._tokens

    @property
    def rate_limited_count(self) -> int:
        return self._rate_limited_count

    def reset_rate_limited_count(self) -> None:
        self._rate_limited_count = 0

    async def acquire(self) -> None:
        async with self._lock:
            now = time.monotonic()
            if self._last_refill is None:
                self._last_refill = now
            elapsed = now - self._last_refill
            self._tokens = min(float(self._rate), self._tokens + elapsed * self._rate)
            self._last_refill = now
            if self._tokens < 1.0:
                wait = (1.0 - self._tokens) / self._rate
                self._rate_limited_count += 1
                await asyncio.sleep(wait)
                self._tokens = 0.0
                self._last_refill = time.monotonic()
            else:
                self._tokens -= 1.0
