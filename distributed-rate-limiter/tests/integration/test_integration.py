"""
Integration tests — require a running Redis instance.
Run with: pytest tests/integration/ --redis-host localhost

These tests verify real algorithm behavior end-to-end.
"""
import asyncio
import time
import pytest
import pytest_asyncio
from httpx import AsyncClient, ASGITransport

from app.main import app
from app.services.redis_service import RedisService
from app.algorithms.token_bucket import TokenBucketLimiter
from app.algorithms.sliding_window_log import SlidingWindowLogLimiter
from app.algorithms.fixed_window import FixedWindowLimiter
from app.algorithms.sliding_window_counter import SlidingWindowCounterLimiter


# ---------------------------------------------------------------------------
# Fixtures
# ---------------------------------------------------------------------------

@pytest_asyncio.fixture(scope="module")
async def redis():
    """Real Redis connection for integration tests."""
    svc = RedisService()
    await svc.connect()
    yield svc
    await svc.disconnect()


@pytest_asyncio.fixture(autouse=True)
async def cleanup(redis):
    """Clean up test keys before each test."""
    keys = await redis.client.keys("ratelimit:*:test_*")
    if keys:
        await redis.client.delete(*keys)
    yield
    keys = await redis.client.keys("ratelimit:*:test_*")
    if keys:
        await redis.client.delete(*keys)


# ---------------------------------------------------------------------------
# Token Bucket Integration
# ---------------------------------------------------------------------------

@pytest.mark.integration
class TestTokenBucketIntegration:
    @pytest.mark.asyncio
    async def test_allows_up_to_burst(self, redis):
        limiter = TokenBucketLimiter(redis)
        results = []
        for _ in range(5):
            r = await limiter.is_allowed("test_tb_basic", limit=5, period=60, burst=5)
            results.append(r.allowed)
        assert all(results)

    @pytest.mark.asyncio
    async def test_denies_after_burst_exhausted(self, redis):
        limiter = TokenBucketLimiter(redis)
        for _ in range(3):
            await limiter.is_allowed("test_tb_deny", limit=3, period=60, burst=3)
        result = await limiter.is_allowed("test_tb_deny", limit=3, period=60, burst=3)
        assert result.allowed is False

    @pytest.mark.asyncio
    async def test_refills_over_time(self, redis):
        limiter = TokenBucketLimiter(redis)
        # Exhaust bucket
        for _ in range(2):
            await limiter.is_allowed("test_tb_refill", limit=2, period=2, burst=2)
        denied = await limiter.is_allowed("test_tb_refill", limit=2, period=2, burst=2)
        assert denied.allowed is False
        # Wait for token refill
        await asyncio.sleep(1.1)
        refilled = await limiter.is_allowed("test_tb_refill", limit=2, period=2, burst=2)
        assert refilled.allowed is True


# ---------------------------------------------------------------------------
# Sliding Window Log Integration
# ---------------------------------------------------------------------------

@pytest.mark.integration
class TestSlidingWindowLogIntegration:
    @pytest.mark.asyncio
    async def test_allows_under_limit(self, redis):
        limiter = SlidingWindowLogLimiter(redis)
        for i in range(5):
            r = await limiter.is_allowed("test_swl", limit=10, period=60)
            assert r.allowed
            assert r.remaining == 10 - (i + 1)

    @pytest.mark.asyncio
    async def test_denies_at_limit(self, redis):
        limiter = SlidingWindowLogLimiter(redis)
        for _ in range(5):
            await limiter.is_allowed("test_swl_deny", limit=5, period=60)
        result = await limiter.is_allowed("test_swl_deny", limit=5, period=60)
        assert result.allowed is False

    @pytest.mark.asyncio
    async def test_old_entries_expire(self, redis):
        limiter = SlidingWindowLogLimiter(redis)
        for _ in range(3):
            await limiter.is_allowed("test_swl_expire", limit=3, period=1)
        # Should be blocked
        blocked = await limiter.is_allowed("test_swl_expire", limit=3, period=1)
        assert blocked.allowed is False
        # Wait for window to slide
        await asyncio.sleep(1.1)
        allowed = await limiter.is_allowed("test_swl_expire", limit=3, period=1)
        assert allowed.allowed is True


# ---------------------------------------------------------------------------
# Fixed Window Integration
# ---------------------------------------------------------------------------

@pytest.mark.integration
class TestFixedWindowIntegration:
    @pytest.mark.asyncio
    async def test_basic_limiting(self, redis):
        limiter = FixedWindowLimiter(redis)
        for _ in range(5):
            r = await limiter.is_allowed("test_fw", limit=5, period=60)
            assert r.allowed
        r = await limiter.is_allowed("test_fw", limit=5, period=60)
        assert r.allowed is False

    @pytest.mark.asyncio
    async def test_remaining_decrements(self, redis):
        limiter = FixedWindowLimiter(redis)
        r1 = await limiter.is_allowed("test_fw_rem", limit=10, period=60)
        r2 = await limiter.is_allowed("test_fw_rem", limit=10, period=60)
        assert r2.remaining < r1.remaining


# ---------------------------------------------------------------------------
# Sliding Window Counter Integration
# ---------------------------------------------------------------------------

@pytest.mark.integration
class TestSlidingWindowCounterIntegration:
    @pytest.mark.asyncio
    async def test_allows_under_limit(self, redis):
        limiter = SlidingWindowCounterLimiter(redis)
        for _ in range(5):
            r = await limiter.is_allowed("test_swc", limit=10, period=60)
            assert r.allowed

    @pytest.mark.asyncio
    async def test_concurrent_requests_atomic(self, redis):
        """Verify no race conditions under concurrent load."""
        limiter = SlidingWindowCounterLimiter(redis)
        limit = 10
        tasks = [
            limiter.is_allowed("test_swc_concurrent", limit=limit, period=60)
            for _ in range(20)
        ]
        results = await asyncio.gather(*tasks)
        allowed_count = sum(1 for r in results if r.allowed)
        # Due to atomicity, exactly `limit` requests should be allowed
        assert allowed_count == limit


# ---------------------------------------------------------------------------
# API Integration
# ---------------------------------------------------------------------------

@pytest.mark.integration
class TestAPIIntegration:
    @pytest_asyncio.fixture
    async def client(self):
        async with AsyncClient(
            transport=ASGITransport(app=app), base_url="http://test"
        ) as c:
            yield c

    @pytest.mark.asyncio
    async def test_health_endpoint(self, client):
        resp = await client.get("/health")
        assert resp.status_code == 200
        data = resp.json()
        assert data["status"] in ("ok", "degraded")

    @pytest.mark.asyncio
    async def test_check_endpoint_allowed(self, client):
        resp = await client.post("/api/v1/check", json={
            "key": "test_api_key",
            "limit": 10,
            "period": 60,
            "algorithm": "sliding_window_counter",
        })
        assert resp.status_code == 200
        data = resp.json()
        assert data["allowed"] is True
        assert "X-RateLimit-Limit" in resp.headers

    @pytest.mark.asyncio
    async def test_check_endpoint_denied(self, client):
        payload = {"key": "test_api_deny", "limit": 2, "period": 60}
        await client.post("/api/v1/check", json=payload)
        await client.post("/api/v1/check", json=payload)
        resp = await client.post("/api/v1/check", json=payload)
        assert resp.status_code == 429
        assert "Retry-After" in resp.headers

    @pytest.mark.asyncio
    async def test_bulk_check(self, client):
        resp = await client.post("/api/v1/check/bulk", json={
            "requests": [
                {"key": "bulk_a", "limit": 5, "period": 60},
                {"key": "bulk_b", "limit": 5, "period": 60},
                {"key": "bulk_c", "limit": 5, "period": 60},
            ]
        })
        assert resp.status_code == 200
        data = resp.json()
        assert len(data["results"]) == 3
        assert all(r["allowed"] for r in data["results"])
