"""Request and call limits. Shared through Redis when configured, per instance otherwise.

If Redis fails the app keeps working on the in-memory limits: a limiter outage must not
become an app outage.
"""
import asyncio
import hashlib
import logging
import secrets
import time
from collections import defaultdict

from app.core.settings import settings
from app.core.errors import AppError

log = logging.getLogger(__name__)

LEASE_S = 90  # a crashed instance frees its callers within this time; live calls renew it
RENEW_S = 30

# Drop expired calls, then add this one only if the visitor is under the cap. Atomic.
_ACQUIRE = """
redis.call('ZREMRANGEBYSCORE', KEYS[1], '-inf', ARGV[1])
if redis.call('ZCARD', KEYS[1]) >= tonumber(ARGV[3]) then return 0 end
redis.call('ZADD', KEYS[1], ARGV[2], ARGV[4])
redis.call('EXPIRE', KEYS[1], 600)
return 1
"""


def visitor_id(ip: str) -> str:
    """Addresses are hashed so logs and Redis never hold a raw one."""
    return hashlib.sha256(ip.encode()).hexdigest()[:16]


class Limiter:
    def __init__(self, redis=None):
        self.redis = redis
        self._windows: dict[tuple[str, int], int] = defaultdict(int)
        self._calls: dict[str, set[str]] = defaultdict(set)
        self.live_total = 0

    async def check_request(self, visitor: str) -> None:
        window = int(time.time() // 60)
        count = await self._count(visitor, window)
        if count > settings.requests_per_minute:
            raise AppError("rate_limited", "Too many requests. Wait a minute and try again.", 429, True)

    async def _count(self, visitor: str, window: int) -> int:
        if self.redis:
            try:
                key = f"req:{visitor}:{window}"
                async with self.redis.pipeline() as pipe:
                    count, _ = await pipe.incr(key).expire(key, 120).execute()
                return count
            except Exception as exc:
                log.warning("redis limiter unavailable: %s", type(exc).__name__)
        for stale in [k for k in self._windows if k[1] < window]:
            del self._windows[stale]
        self._windows[(visitor, window)] += 1
        return self._windows[(visitor, window)]

    async def acquire_call(self, visitor: str) -> str:
        if self.live_total >= settings.live_per_instance:
            raise AppError("busy", "All lines are busy. Try again in a minute, or type instead.", 503, True)
        call = secrets.token_hex(8)
        allowed = None
        if self.redis:
            try:
                now = time.time()
                allowed = await self.redis.eval(
                    _ACQUIRE, 1, f"live:{visitor}", now, now + LEASE_S, settings.live_per_visitor, call
                )
            except Exception as exc:
                log.warning("redis limiter unavailable: %s", type(exc).__name__)
        if allowed is None:
            allowed = len(self._calls[visitor]) < settings.live_per_visitor
        if not allowed:
            raise AppError("too_many_calls", "You already have several calls open. End one first.", 429)
        self._calls[visitor].add(call)
        self.live_total += 1
        return call

    async def keep_call(self, visitor: str, call: str) -> None:
        """Renew the lease until cancelled."""
        while self.redis:
            await asyncio.sleep(RENEW_S)
            try:
                async with self.redis.pipeline() as pipe:
                    await pipe.zadd(f"live:{visitor}", {call: time.time() + LEASE_S}).expire(f"live:{visitor}", 600).execute()
            except Exception as exc:
                log.warning("redis renewal failed: %s", type(exc).__name__)

    async def release_call(self, visitor: str, call: str) -> None:
        self.live_total -= 1
        self._calls[visitor].discard(call)
        if not self._calls[visitor]:
            del self._calls[visitor]
        if self.redis:
            try:
                await self.redis.zrem(f"live:{visitor}", call)
            except Exception as exc:
                log.warning("redis release failed: %s", type(exc).__name__)
