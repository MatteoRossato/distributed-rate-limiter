"""
Fixed Window Counter Rate Limiter
===================================

Concept:
- Divide time into fixed windows (e.g., every 60s).
- Each key maps to a counter for the current window.
- Counter increments on each request.
- If counter > limit: deny.

Characteristics:
- ✅ Extremely fast and memory-efficient
- ❌ Boundary problem: 2x burst possible across window edges
  e.g. 100 req at 00:59 + 100 req at 01:01 = 200 req in 2 seconds
- Best for: loose rate limiting, simple use cases

Redis data model:
  KEY: ratelimit:fixed_window:<key>:<window_id>
  TYPE: String (integer counter)
  TTL: set to period
"""
import time
from app.algorithms.base import BaseRateLimiter, RateLimitResult
from app.services.redis_service import RedisService


FIXED_WINDOW_SCRIPT = """
local key = KEYS[1]
local limit = tonumber(ARGV[1])
local period = tonumber(ARGV[2])

local count = redis.call('INCR', key)

-- Set TTL on first request in this window
if count == 1 then
    redis.call('EXPIRE', key, period)
end

local allowed = 0
if count <= limit then
    allowed = 1
end

local ttl = redis.call('TTL', key)
local remaining = math.max(0, limit - count)

return {allowed, remaining, ttl}
"""


class FixedWindowLimiter(BaseRateLimiter):
    """Fixed window counter. Fast but susceptible to boundary burst."""

    async def is_allowed(
        self,
        key: str,
        limit: int,
        period: int,
        **kwargs,
    ) -> RateLimitResult:
        now = time.time()
        # Window ID = floor(now / period) ensures all requests in same window share a key
        window_id = int(now // period)

        redis_key = self._make_key("fixed_window", f"{key}:{window_id}")

        result = await self.redis.execute_script(
            FIXED_WINDOW_SCRIPT,
            keys=[redis_key],
            args=[limit, period],
        )

        allowed, remaining, ttl = result
        reset_at = now + max(0, int(ttl))

        return RateLimitResult(
            allowed=bool(allowed),
            limit=limit,
            remaining=int(remaining),
            reset_at=reset_at,
            retry_after=float(ttl) if not allowed else 0.0,
        )
