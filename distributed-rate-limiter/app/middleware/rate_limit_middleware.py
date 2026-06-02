"""
Optional global rate limiting middleware.
When ENABLE_GLOBAL_RATE_LIMIT=true, applies rate limiting to every
incoming request using the client IP address as the key.

This demonstrates how to use the limiter as middleware vs. explicit API calls.
"""
from fastapi import Request, Response
from fastapi.responses import JSONResponse
from starlette.middleware.base import BaseHTTPMiddleware
import structlog

from app.core.config import settings
from app.algorithms import get_limiter

logger = structlog.get_logger()

# Paths that bypass rate limiting
EXCLUDED_PATHS = {"/health", "/docs", "/openapi.json", "/redoc", "/"}


class RateLimitMiddleware(BaseHTTPMiddleware):
    """
    IP-based global rate limiting middleware.
    Only active when ENABLE_GLOBAL_RATE_LIMIT=true.
    """

    async def dispatch(self, request: Request, call_next):
        if not settings.ENABLE_GLOBAL_RATE_LIMIT:
            return await call_next(request)

        if request.url.path in EXCLUDED_PATHS:
            return await call_next(request)

        # Respect X-Forwarded-For for clients behind proxies
        client_ip = (
            request.headers.get("X-Forwarded-For", "").split(",")[0].strip()
            or request.headers.get("X-Real-IP", "")
            or (request.client.host if request.client else "unknown")
        )

        redis = request.app.state.redis
        limiter = get_limiter("sliding_window_counter", redis)

        result = await limiter.is_allowed(
            key=f"global:{client_ip}",
            limit=settings.GLOBAL_RATE,
            period=settings.GLOBAL_PERIOD,
        )

        if not result.allowed:
            logger.warning("global_rate_limit_exceeded", ip=client_ip)
            return JSONResponse(
                status_code=429,
                content={
                    "error": "Too Many Requests",
                    "retry_after": result.retry_after,
                },
                headers=result.to_headers(),
            )

        response = await call_next(request)
        # Attach rate limit headers to every response
        for header, value in result.to_headers().items():
            response.headers[header] = value
        return response
