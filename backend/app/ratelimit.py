from __future__ import annotations

import math
import time
from collections import deque
from typing import Any


class SlidingWindowRateLimiter:
    """Sliding-window rate limiter (default: 5 messages per 10 seconds) with optional Redis backing."""

    def __init__(self, max_requests: int = 5, window_seconds: int = 10, redis_url: str = "") -> None:
        self.max_requests = max_requests
        self.window_seconds = window_seconds
        self._redis_url = redis_url
        self._redis: Any = None
        self._buckets: dict[str, deque[float]] = {}

    async def init(self) -> None:
        if not self._redis_url:
            return
        try:
            import redis.asyncio as aioredis

            client = aioredis.from_url(self._redis_url, decode_responses=True)
            await client.ping()
            self._redis = client
        except Exception:
            self._redis = None

    async def close(self) -> None:
        if self._redis is not None:
            await self._redis.close()

    async def allow(self, key: str) -> tuple[bool, int]:
        """Returns (allowed, retry_after_seconds)."""
        now = time.time()
        cutoff = now - self.window_seconds

        if self._redis is not None:
            redis_key = f"krikbuzz:rl:{key}"
            try:
                pipe = self._redis.pipeline()
                pipe.zremrangebyscore(redis_key, 0, cutoff)
                pipe.zcard(redis_key)
                _, current_count = await pipe.execute()
                if current_count >= self.max_requests:
                    oldest = await self._redis.zrange(redis_key, 0, 0, withscores=True)
                    retry_after = 1
                    if oldest:
                        retry_after = max(1, math.ceil(self.window_seconds - (now - oldest[0][1])))
                    return False, retry_after
                member = f"{now}:{time.monotonic_ns()}"
                pipe = self._redis.pipeline()
                pipe.zadd(redis_key, {member: now})
                pipe.expire(redis_key, self.window_seconds + 1)
                await pipe.execute()
                return True, 0
            except Exception:
                pass

        dq = self._buckets.setdefault(key, deque())
        while dq and dq[0] <= cutoff:
            dq.popleft()
        if len(dq) >= self.max_requests:
            retry_after = max(1, math.ceil(self.window_seconds - (now - dq[0])))
            return False, retry_after
        dq.append(now)
        return True, 0
