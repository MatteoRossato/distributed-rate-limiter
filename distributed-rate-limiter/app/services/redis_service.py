"""
Redis service with async connection pooling.
All rate limiting algorithms use atomic Lua scripts to prevent race conditions.
"""
import redis.asyncio as aioredis
from redis.asyncio import ConnectionPool
import structlog

from app.core.config import settings
from app.core.exceptions import RedisConnectionError

logger = structlog.get_logger()


class RedisService:
    """
    Async Redis client with connection pooling.
    
    Uses redis.asyncio for non-blocking I/O, critical for high-throughput
    rate limiting where Redis latency is on the hot path.
    """

    def __init__(self):
        self._pool: ConnectionPool | None = None
        self._client: aioredis.Redis | None = None

    async def connect(self) -> None:
        """Initialize the connection pool."""
        self._pool = ConnectionPool(
            host=settings.REDIS_HOST,
            port=settings.REDIS_PORT,
            db=settings.REDIS_DB,
            password=settings.REDIS_PASSWORD,
            max_connections=settings.REDIS_MAX_CONNECTIONS,
            socket_timeout=settings.REDIS_SOCKET_TIMEOUT,
            socket_connect_timeout=settings.REDIS_SOCKET_CONNECT_TIMEOUT,
            decode_responses=True,
        )
        self._client = aioredis.Redis(connection_pool=self._pool)
        try:
            await self._client.ping()
        except Exception as e:
            raise RedisConnectionError(f"Cannot connect to Redis: {e}") from e

    async def disconnect(self) -> None:
        """Close all connections in the pool."""
        if self._client:
            await self._client.aclose()
        if self._pool:
            await self._pool.aclose()

    @property
    def client(self) -> aioredis.Redis:
        if not self._client:
            raise RedisConnectionError("Redis not connected. Call connect() first.")
        return self._client

    async def ping(self) -> bool:
        """Health check."""
        try:
            return await self._client.ping()
        except Exception:
            return False

    async def execute_script(self, script: str, keys: list, args: list) -> any:
        """
        Execute a Lua script atomically.
        Redis guarantees Lua scripts run atomically — no other command
        can execute between script steps, preventing race conditions.
        """
        try:
            return await self._client.eval(script, len(keys), *keys, *args)
        except Exception as e:
            logger.error("Lua script execution failed", error=str(e))
            raise

    async def get_info(self) -> dict:
        """Return Redis server info for the admin endpoint."""
        info = await self._client.info()
        return {
            "redis_version": info.get("redis_version"),
            "connected_clients": info.get("connected_clients"),
            "used_memory_human": info.get("used_memory_human"),
            "total_commands_processed": info.get("total_commands_processed"),
            "uptime_in_seconds": info.get("uptime_in_seconds"),
        }
