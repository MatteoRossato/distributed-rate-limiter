"""
Admin endpoints — key reset and Redis server info.
Protect these with authentication in production!
"""
from fastapi import APIRouter, Request, HTTPException, Depends
from app.models.schemas import ResetRequest, RedisInfoResponse
from app.core.config import settings
import structlog

logger = structlog.get_logger()
router = APIRouter()


def get_redis(request: Request):
    return request.app.state.redis


@router.post("/reset", summary="Reset rate limit counter for a key")
async def reset_key(body: ResetRequest, redis=Depends(get_redis)):
    """
    Delete all rate limit state for the given key and algorithm.
    Useful in tests and for unblocking a specific client.
    """
    prefix_map = {
        "token_bucket": "token_bucket",
        "sliding_window_log": "sliding_log",
        "fixed_window": "fixed_window",
        "sliding_window_counter": "sliding_counter",
    }
    prefix = prefix_map.get(body.algorithm)
    if not prefix:
        raise HTTPException(status_code=400, detail=f"Unknown algorithm: {body.algorithm}")

    pattern = f"{settings.REDIS_KEY_PREFIX}:{prefix}:{body.key}*"
    keys = await redis.client.keys(pattern)

    if keys:
        await redis.client.delete(*keys)
        logger.info("reset_key", key=body.key, deleted=len(keys))

    return {"reset": True, "keys_deleted": len(keys)}


@router.get("/redis/info", response_model=RedisInfoResponse, summary="Redis server info")
async def redis_info(redis=Depends(get_redis)):
    """Return Redis server stats (version, memory, clients, etc.)."""
    return await redis.get_info()


@router.delete("/keys/pattern", summary="Delete keys matching a pattern (danger!)")
async def delete_by_pattern(pattern: str, redis=Depends(get_redis)):
    """
    Delete all Redis keys matching the given pattern.
    Only operates within the app's key prefix for safety.
    """
    safe_pattern = f"{settings.REDIS_KEY_PREFIX}:{pattern}"
    keys = await redis.client.keys(safe_pattern)
    if keys:
        await redis.client.delete(*keys)
    return {"deleted": len(keys), "pattern": safe_pattern}
