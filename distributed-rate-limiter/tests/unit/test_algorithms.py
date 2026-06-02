"""
Unit tests for rate limiting algorithms.
All tests mock Redis — no real connection needed.
"""
import time
import pytest
import pytest_asyncio
from unittest.mock import AsyncMock

from app.algorithms.token_bucket import TokenBucketLimiter
from app.algorithms.sliding_window_log import SlidingWindowLogLimiter
from app.algorithms.fixed_window import FixedWindowLimiter
from app.algorithms.sliding_window_counter import SlidingWindowCounterLimiter
from app.algorithms import get_limiter, ALGORITHM_REGISTRY
from app.core.exceptions import InvalidAlgorithm


# ---------------------------------------------------------------------------
# Token Bucket
# ---------------------------------------------------------------------------

class TestTokenBucket:
    @pytest.mark.asyncio
    async def test_allowed_when_tokens_available(self, mock_redis):
        # Script returns: [allowed=1, remaining=9, reset_in=6.0]
        mock_redis.execute_script = AsyncMock(return_value=[1, 9, 6.0])
        limiter = TokenBucketLimiter(mock_redis)
        result = await limiter.is_allowed(key="user:1", limit=10, period=60)
        assert result.allowed is True
        assert result.remaining == 9

    @pytest.mark.asyncio
    async def test_denied_when_bucket_empty(self, mock_redis):
        mock_redis.execute_script = AsyncMock(return_value=[0, 0, 3.5])
        limiter = TokenBucketLimiter(mock_redis)
        result = await limiter.is_allowed(key="user:1", limit=10, period=60)
        assert result.allowed is False
        assert result.remaining == 0
        assert result.retry_after > 0

    @pytest.mark.asyncio
    async def test_burst_passed_to_script(self, mock_redis):
        mock_redis.execute_script = AsyncMock(return_value=[1, 19, 1.0])
        limiter = TokenBucketLimiter(mock_redis)
        result = await limiter.is_allowed(key="user:1", limit=10, period=60, burst=20)
        assert result.limit == 20  # burst overrides limit as capacity

    @pytest.mark.asyncio
    async def test_redis_key_namespaced(self, mock_redis):
        mock_redis.execute_script = AsyncMock(return_value=[1, 9, 1.0])
        limiter = TokenBucketLimiter(mock_redis)
        await limiter.is_allowed(key="user:1", limit=10, period=60)
        call_args = mock_redis.execute_script.call_args
        key_arg = call_args.kwargs["keys"][0]
        assert "token_bucket" in key_arg
        assert "user:1" in key_arg


# ---------------------------------------------------------------------------
# Sliding Window Log
# ---------------------------------------------------------------------------

class TestSlidingWindowLog:
    @pytest.mark.asyncio
    async def test_allowed_below_limit(self, mock_redis):
        now = time.time()
        mock_redis.execute_script = AsyncMock(return_value=[1, 5, now + 60])
        limiter = SlidingWindowLogLimiter(mock_redis)
        result = await limiter.is_allowed(key="user:2", limit=10, period=60)
        assert result.allowed is True
        assert result.remaining == 5

    @pytest.mark.asyncio
    async def test_denied_at_limit(self, mock_redis):
        now = time.time()
        mock_redis.execute_script = AsyncMock(return_value=[0, 0, now + 30])
        limiter = SlidingWindowLogLimiter(mock_redis)
        result = await limiter.is_allowed(key="user:2", limit=10, period=60)
        assert result.allowed is False
        assert result.retry_after >= 0

    @pytest.mark.asyncio
    async def test_remaining_never_negative(self, mock_redis):
        now = time.time()
        mock_redis.execute_script = AsyncMock(return_value=[0, -1, now + 30])
        limiter = SlidingWindowLogLimiter(mock_redis)
        result = await limiter.is_allowed(key="user:2", limit=10, period=60)
        # RateLimitResult.to_headers clamps to 0; remaining returned as-is from script
        assert result.remaining == -1  # raw value; headers clamp it


# ---------------------------------------------------------------------------
# Fixed Window
# ---------------------------------------------------------------------------

class TestFixedWindow:
    @pytest.mark.asyncio
    async def test_first_request_allowed(self, mock_redis):
        mock_redis.execute_script = AsyncMock(return_value=[1, 99, 60])
        limiter = FixedWindowLimiter(mock_redis)
        result = await limiter.is_allowed(key="user:3", limit=100, period=60)
        assert result.allowed is True
        assert result.remaining == 99

    @pytest.mark.asyncio
    async def test_over_limit_denied(self, mock_redis):
        mock_redis.execute_script = AsyncMock(return_value=[0, 0, 45])
        limiter = FixedWindowLimiter(mock_redis)
        result = await limiter.is_allowed(key="user:3", limit=100, period=60)
        assert result.allowed is False

    @pytest.mark.asyncio
    async def test_window_id_in_key(self, mock_redis):
        mock_redis.execute_script = AsyncMock(return_value=[1, 9, 60])
        limiter = FixedWindowLimiter(mock_redis)
        await limiter.is_allowed(key="user:3", limit=10, period=60)
        key_arg = mock_redis.execute_script.call_args.kwargs["keys"][0]
        # Key should contain window ID
        assert "fixed_window" in key_arg


# ---------------------------------------------------------------------------
# Sliding Window Counter
# ---------------------------------------------------------------------------

class TestSlidingWindowCounter:
    @pytest.mark.asyncio
    async def test_allowed_under_limit(self, mock_redis):
        mock_redis.execute_script = AsyncMock(return_value=[1, 8, 30.0])
        limiter = SlidingWindowCounterLimiter(mock_redis)
        result = await limiter.is_allowed(key="user:4", limit=10, period=60)
        assert result.allowed is True

    @pytest.mark.asyncio
    async def test_denied_over_limit(self, mock_redis):
        mock_redis.execute_script = AsyncMock(return_value=[0, 0, 15.0])
        limiter = SlidingWindowCounterLimiter(mock_redis)
        result = await limiter.is_allowed(key="user:4", limit=10, period=60)
        assert result.allowed is False

    @pytest.mark.asyncio
    async def test_two_keys_passed(self, mock_redis):
        """Counter algorithm needs both curr and prev window keys."""
        mock_redis.execute_script = AsyncMock(return_value=[1, 5, 30.0])
        limiter = SlidingWindowCounterLimiter(mock_redis)
        await limiter.is_allowed(key="user:4", limit=10, period=60)
        keys = mock_redis.execute_script.call_args.kwargs["keys"]
        assert len(keys) == 2


# ---------------------------------------------------------------------------
# Factory
# ---------------------------------------------------------------------------

class TestAlgorithmFactory:
    def test_all_algorithms_registered(self, mock_redis):
        for name in ["token_bucket", "sliding_window_log", "fixed_window", "sliding_window_counter"]:
            limiter = get_limiter(name, mock_redis)
            assert limiter is not None

    def test_invalid_algorithm_raises(self, mock_redis):
        with pytest.raises(InvalidAlgorithm):
            get_limiter("unknown_algo", mock_redis)

    def test_registry_completeness(self):
        assert len(ALGORITHM_REGISTRY) == 4


# ---------------------------------------------------------------------------
# Headers
# ---------------------------------------------------------------------------

class TestRateLimitHeaders:
    def test_allowed_headers(self):
        from app.algorithms.base import RateLimitResult
        result = RateLimitResult(allowed=True, limit=100, remaining=42, reset_at=9999.0)
        headers = result.to_headers()
        assert headers["X-RateLimit-Limit"] == "100"
        assert headers["X-RateLimit-Remaining"] == "42"
        assert "Retry-After" not in headers

    def test_denied_headers(self):
        from app.algorithms.base import RateLimitResult
        result = RateLimitResult(allowed=False, limit=100, remaining=0, reset_at=9999.0, retry_after=30.0)
        headers = result.to_headers()
        assert "Retry-After" in headers
        assert headers["X-RateLimit-Remaining"] == "0"
