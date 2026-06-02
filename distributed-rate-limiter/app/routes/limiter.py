"""
Rate limiter API routes.
"""
import time
from fastapi import APIRouter, Request, HTTPException, Depends
from fastapi.responses import JSONResponse
import structlog

from app.models.schemas import (
    RateLimitRequest,
    RateLimitResponse,
    BulkRateLimitRequest,
    BulkRateLimitResponse,
    ResetRequest,
)
from app.algorithms import get_limiter, ALGORITHM_REGISTRY
from app.core.exceptions import InvalidAlgorithm

logger = structlog.get_logger()
router = APIRouter()


def get_redis(request: Request):
    return request.app.state.redis


@router.post(
    "/check",
    response_model=RateLimitResponse,
    summary="Check rate limit for a single key",
    responses={
        200: {"description": "Request is within rate limits."},
        429: {"description": "Rate limit exceeded."},
    },
)
async def check_rate_limit(
    body: RateLimitRequest,
    redis=Depends(get_redis),
):
    """
    Check whether a request identified by `key` is within its rate limit.
    
    Returns standard RateLimit headers and a JSON body.
    If the limit is exceeded, responds with HTTP 429.
    """
    try:
        limiter = get_limiter(body.algorithm, redis)
    except InvalidAlgorithm as e:
        raise HTTPException(status_code=400, detail=str(e))

    result = await limiter.is_allowed(
        key=body.key,
        limit=body.limit,
        period=body.period,
        burst=body.burst,
    )

    logger.info(
        "rate_limit_check",
        key=body.key,
        algorithm=body.algorithm,
        allowed=result.allowed,
        remaining=result.remaining,
    )

    response_body = RateLimitResponse(
        allowed=result.allowed,
        limit=result.limit,
        remaining=result.remaining,
        reset_at=result.reset_at,
        retry_after=result.retry_after,
        algorithm=body.algorithm,
    )

    status_code = 200 if result.allowed else 429
    content = response_body.model_dump()

    return JSONResponse(
        content=content,
        status_code=status_code,
        headers=result.to_headers(),
    )


@router.post(
    "/check/bulk",
    response_model=BulkRateLimitResponse,
    summary="Check rate limits for multiple keys in one request",
)
async def check_rate_limit_bulk(
    body: BulkRateLimitRequest,
    redis=Depends(get_redis),
):
    """
    Batch check up to 100 keys in a single API call.
    Useful for checking multiple resources before processing a request.
    All checks run concurrently.
    """
    import asyncio

    async def check_one(req: RateLimitRequest) -> RateLimitResponse:
        limiter = get_limiter(req.algorithm, redis)
        result = await limiter.is_allowed(
            key=req.key,
            limit=req.limit,
            period=req.period,
            burst=req.burst,
        )
        return RateLimitResponse(
            allowed=result.allowed,
            limit=result.limit,
            remaining=result.remaining,
            reset_at=result.reset_at,
            retry_after=result.retry_after,
            algorithm=req.algorithm,
        )

    results = await asyncio.gather(*[check_one(r) for r in body.requests])
    return BulkRateLimitResponse(results=list(results))


@router.get(
    "/algorithms",
    summary="List available rate limiting algorithms",
)
async def list_algorithms():
    """Return all supported algorithms with descriptions."""
    descriptions = {
        "token_bucket": "Allows bursts; refills tokens at a constant rate. Best for APIs needing burst tolerance.",
        "sliding_window_log": "Most accurate; logs every request timestamp. Higher memory use.",
        "fixed_window": "Fastest; simple counter per time window. Susceptible to boundary bursts.",
        "sliding_window_counter": "Best trade-off; approximates sliding window with two counters.",
    }
    return {
        "algorithms": [
            {"name": name, "description": descriptions.get(name, "")}
            for name in ALGORITHM_REGISTRY
        ]
    }
