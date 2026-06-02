"""
Token Bucket Rate Limiter
=========================

Concept:
- A bucket holds up to `capacity` tokens.
- Tokens refill at `rate` tokens/second continuously.
- Each request consumes one token.
- If the bucket is empty, the request is denied.

Characteristics:
- ✅ Handles burst traffic (up to `capacity` requests at once)
- ✅ Smooth average rate enforcement
- ✅ Works well for APIs that want to allow occasional bursts

Redis data model:
  KEY: ratelimit:token_bucket:<key>
  HASH fields:
    tokens   - current token count (float)
    last_refill - unix timestamp of last refill

The Lua script performs refill + consume atomically.
"""
import time
from app.algorithms.base import BaseRateLimiter, RateLimitResult
from app.services.redis_service import RedisService


# Atomic Lua script: refill tokens based on elapsed time, then try to consume.
TOKEN_BUCKET_SCRIPT = """
local key = KEYS[1]
local capacity = tonumber(ARGV[1])
local rate = tonumber(ARGV[2])      -- tokens per second
local now = tonumber(ARGV[3])       -- current time (float seconds)
local ttl = tonumber(ARGV[4])       -- key TTL in seconds

-- Load current state
local data = redis.call('HMGET', key, 'tokens', 'last_refill')
local tokens = tonumber(data[1]) or capacity
local last_refill = tonumber(data[2]) or now

-- Refill tokens based on elapsed time
local elapsed = math.max(0, now - last_refill)
local new_tokens = math.min(capacity, tokens + elapsed * rate)

-- Try to consume one token
local allowed = 0
if new_tokens >= 1 then
    new_tokens = new_tokens - 1
    allowed = 1
end

-- Persist updated state
redis.call('HMSET', key, 'tokens', new_tokens, 'last_refill', now)
redis.call('EXPIRE', key, ttl)

-- Return: allowed, remaining (floor), reset_in_seconds
local reset_in = (capacity - new_tokens) / rate
return {allowed, math.floor(new_tokens), reset_in}
"""


class TokenBucketLimiter(BaseRateLimiter):
    """
    Token Bucket implementation.
    
    Args:
        capacity: Maximum tokens (burst size).
        rate: Token refill rate (tokens/second). Defaults to capacity/period.
    """

    def __init__(self, redis: RedisService):
        super().__init__(redis)

    async def is_allowed(
        self,
        key: str,
        limit: int,
        period: int,
        burst: int | None = None,
        **kwargs,
    ) -> RateLimitResult:
        capacity = burst if burst is not None else limit
        rate = limit / period       # tokens refilled per second
        now = time.time()
        ttl = period + 10           # add buffer so key doesn't expire mid-window

        redis_key = self._make_key("token_bucket", key)

        result = await self.redis.execute_script(
            TOKEN_BUCKET_SCRIPT,
            keys=[redis_key],
            args=[capacity, rate, now, ttl],
        )

        allowed, remaining, reset_in = result
        reset_at = now + float(reset_in)

        return RateLimitResult(
            allowed=bool(allowed),
            limit=capacity,
            remaining=int(remaining),
            reset_at=reset_at,
            retry_after=float(reset_in) if not allowed else 0.0,
        )
