"""
Abstract base class for all rate limiting algorithms.
Each algorithm returns a RateLimitResult indicating whether
the request is allowed and metadata for response headers.
"""
from abc import ABC, abstractmethod
from dataclasses import dataclass
import time

from app.services.redis_service import RedisService


@dataclass
class RateLimitResult:
    """
    Result of a rate limit check.
    
    Attributes:
        allowed: Whether the request should proceed.
        limit: The total configured limit.
        remaining: Requests remaining in the current window.
        reset_at: Unix timestamp when the window resets.
        retry_after: Seconds to wait before retrying (only when denied).
    """
    allowed: bool
    limit: int
    remaining: int
    reset_at: float
    retry_after: float = 0.0

    def to_headers(self) -> dict[str, str]:
        """Standard RateLimit headers (IETF draft-ietf-httpapi-ratelimit-headers)."""
        headers = {
            "X-RateLimit-Limit": str(self.limit),
            "X-RateLimit-Remaining": str(max(0, self.remaining)),
            "X-RateLimit-Reset": str(int(self.reset_at)),
        }
        if not self.allowed:
            headers["Retry-After"] = str(int(self.retry_after) + 1)
        return headers


class BaseRateLimiter(ABC):
    """
    Abstract base for rate limiting algorithms.
    
    All implementations must be:
    - Atomic: use Redis Lua scripts to prevent race conditions
    - Distributed: state stored in Redis, works across multiple app instances
    - Fast: sub-millisecond Redis round trips
    """

    def __init__(self, redis: RedisService):
        self.redis = redis

    @abstractmethod
    async def is_allowed(
        self,
        key: str,
        limit: int,
        period: int,
        **kwargs,
    ) -> RateLimitResult:
        """
        Check if a request identified by `key` is within rate limits.
        
        Args:
            key: Unique identifier (e.g., IP address, user ID, API key).
            limit: Maximum number of requests allowed in the period.
            period: Time window in seconds.
            **kwargs: Algorithm-specific parameters.
            
        Returns:
            RateLimitResult with allow/deny decision and metadata.
        """
        ...

    def _make_key(self, prefix: str, key: str, suffix: str = "") -> str:
        """Build a namespaced Redis key."""
        from app.core.config import settings
        parts = [settings.REDIS_KEY_PREFIX, prefix, key]
        if suffix:
            parts.append(suffix)
        return ":".join(parts)
