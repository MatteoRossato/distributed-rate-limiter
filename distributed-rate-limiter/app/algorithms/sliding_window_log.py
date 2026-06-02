"""
Sliding Window Log Rate Limiter
================================

Concept:
- Maintain a sorted set (ZSET) of request timestamps.
- On each request: remove timestamps older than `now - period`, 
  then count remaining entries.
- If count < limit: allow and add current timestamp.
- Else: deny.

Characteristics:
- ✅ Most accurate algorithm — no boundary artifacts
- ❌ Higher memory usage: stores every request timestamp
- Best for: low-traffic, high-precision use cases

Redis data model:
  KEY: ratelimit:sliding_window_log:<key>
  TYPE: Sorted Set
    score  = unix timestamp (float)
    member = unique ID per request (timestamp + random suffix)
"""
import time
from app.algorithms.base import BaseRateLimiter, RateLimitResult
from app.services.redis_service import RedisService


SLIDING_WINDOW_LOG_SCRIPT = """
local key = KEYS[1]
local now = tonumber(ARGV[1])
local window_start = tonumber(ARGV[2])    -- now - period
local limit = tonumber(ARGV[3])
local period = tonumber(ARGV[4])
local member = ARGV[5]                    -- unique member for this request

-- Remove entries outside the window
redis.call('ZREMRANGEBYSCORE', key, '-inf', window_start)

-- Count current entries
local count = redis.call('ZCARD', key)

local allowed = 0
if count < limit then
    -- Add current request
    redis.call('ZADD', key, now, member)
    allowed = 1
    count = count + 1
end

-- TTL slightly larger than period
redis.call('EXPIRE', key, period + 1)

local remaining = math.max(0, limit - count)

-- Find the oldest entry to determine reset time
local oldest = redis.call('ZRANGE', key, 0, 0, 'WITHSCORES')
local reset_at
if #oldest > 0 then
    reset_at = tonumber(oldest[2]) + period
else
    reset_at = now + period
end

return {allowed, remaining, reset_at}
"""


class SlidingWindowLogLimiter(BaseRateLimiter):
    """Most precise rate limiter. Uses a sorted set of timestamps."""

    async def is_allowed(
        self,
        key: str,
        limit: int,
        period: int,
        **kwargs,
    ) -> RateLimitResult:
        now = time.time()
        window_start = now - period
        # Unique member prevents ZADD from deduplicating concurrent requests
        member = f"{now:.6f}-{id(object())}"

        redis_key = self._make_key("sliding_log", key)

        result = await self.redis.execute_script(
            SLIDING_WINDOW_LOG_SCRIPT,
            keys=[redis_key],
            args=[now, window_start, limit, period, member],
        )

        allowed, remaining, reset_at = result
        retry_after = float(reset_at) - now if not allowed else 0.0

        return RateLimitResult(
            allowed=bool(allowed),
            limit=limit,
            remaining=int(remaining),
            reset_at=float(reset_at),
            retry_after=max(0.0, retry_after),
        )
