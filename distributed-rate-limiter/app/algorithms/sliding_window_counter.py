"""
Sliding Window Counter Rate Limiter
=====================================

Concept:
- Hybrid of Fixed Window and Sliding Window Log.
- Keep counters for the current and previous fixed windows.
- Estimate current window count as:
    count = prev_count * (overlap_fraction) + curr_count
  where overlap_fraction = portion of previous window still in the rolling window.

Example (limit=10/min, now=00:45):
  prev window [00:00-01:00]: 8 requests
  curr window [00:00-01:00]: starts at 00:00
  overlap = (60 - 45) / 60 = 0.25  (25% of prev window is in the last 60s)
  estimated = 8 * 0.25 + curr_count

Characteristics:
- ✅ Good approximation of sliding window
- ✅ O(1) memory per key (only 2 counters)
- ✅ Smooths boundary bursts
- ❌ Approximate, not exact

Redis data model:
  KEY: ratelimit:sliding_counter:<key>:curr   → current window count
  KEY: ratelimit:sliding_counter:<key>:prev   → previous window count
"""
import time
from app.algorithms.base import BaseRateLimiter, RateLimitResult
from app.services.redis_service import RedisService


SLIDING_WINDOW_COUNTER_SCRIPT = """
local curr_key = KEYS[1]
local prev_key = KEYS[2]
local limit = tonumber(ARGV[1])
local period = tonumber(ARGV[2])
local now = tonumber(ARGV[3])
local window_id = tonumber(ARGV[4])

-- Calculate how much of the previous window overlaps with our rolling window
-- elapsed_in_window = now mod period
local elapsed = now - (window_id * period)
local overlap = (period - elapsed) / period  -- fraction of prev window still relevant

-- Get counts
local curr_count = tonumber(redis.call('GET', curr_key)) or 0
local prev_count = tonumber(redis.call('GET', prev_key)) or 0

-- Weighted estimate
local estimated = math.floor(prev_count * overlap + curr_count)

local allowed = 0
if estimated < limit then
    -- Increment current window counter
    local new_count = redis.call('INCR', curr_key)
    if new_count == 1 then
        redis.call('EXPIRE', curr_key, period * 2)  -- keep for 2 windows
    end
    allowed = 1
    curr_count = new_count
end

local remaining = math.max(0, limit - math.floor(prev_count * overlap + curr_count))
local reset_in = period - (now - window_id * period)

return {allowed, remaining, reset_in}
"""


class SlidingWindowCounterLimiter(BaseRateLimiter):
    """
    Memory-efficient sliding window approximation.
    Best balance of accuracy and performance for most use cases.
    """

    async def is_allowed(
        self,
        key: str,
        limit: int,
        period: int,
        **kwargs,
    ) -> RateLimitResult:
        now = time.time()
        window_id = int(now // period)
        prev_window_id = window_id - 1

        curr_key = self._make_key("sliding_counter", f"{key}:{window_id}")
        prev_key = self._make_key("sliding_counter", f"{key}:{prev_window_id}")

        result = await self.redis.execute_script(
            SLIDING_WINDOW_COUNTER_SCRIPT,
            keys=[curr_key, prev_key],
            args=[limit, period, now, window_id],
        )

        allowed, remaining, reset_in = result
        reset_at = now + float(reset_in)

        return RateLimitResult(
            allowed=bool(allowed),
            limit=limit,
            remaining=int(remaining),
            reset_at=reset_at,
            retry_after=float(reset_in) if not allowed else 0.0,
        )
