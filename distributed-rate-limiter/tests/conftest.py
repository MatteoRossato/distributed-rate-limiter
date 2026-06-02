"""
Shared pytest fixtures.
Unit tests mock Redis; integration tests use a real Redis instance.
"""
import asyncio
import pytest
import pytest_asyncio
from unittest.mock import AsyncMock, MagicMock
from fastapi.testclient import TestClient
from httpx import AsyncClient, ASGITransport

from app.main import app
from app.services.redis_service import RedisService


# ---------------------------------------------------------------------------
# Event loop
# ---------------------------------------------------------------------------

@pytest.fixture(scope="session")
def event_loop():
    """Use a single event loop for the whole test session."""
    loop = asyncio.new_event_loop()
    yield loop
    loop.close()


# ---------------------------------------------------------------------------
# Mock Redis (unit tests)
# ---------------------------------------------------------------------------

@pytest.fixture
def mock_redis():
    """
    A RedisService with mocked underlying client.
    Use this for unit tests that should not touch a real Redis.
    """
    redis = MagicMock(spec=RedisService)
    redis.execute_script = AsyncMock()
    redis.ping = AsyncMock(return_value=True)
    redis.client = MagicMock()
    redis.client.keys = AsyncMock(return_value=[])
    redis.client.delete = AsyncMock(return_value=0)
    return redis


# ---------------------------------------------------------------------------
# Integration test client (requires real Redis)
# ---------------------------------------------------------------------------

@pytest_asyncio.fixture
async def async_client():
    """Async HTTP client for integration tests. Starts the full app."""
    async with AsyncClient(
        transport=ASGITransport(app=app), base_url="http://test"
    ) as client:
        yield client
