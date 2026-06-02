"""Health check endpoints."""
from fastapi import APIRouter, Request
from app.models.schemas import HealthResponse

router = APIRouter()


@router.get("/health", response_model=HealthResponse, summary="Health check")
async def health(request: Request):
    """Returns service health and Redis connectivity status."""
    redis_ok = await request.app.state.redis.ping()
    status = "ok" if redis_ok else "degraded"
    return HealthResponse(status=status, redis=redis_ok)


@router.get("/", include_in_schema=False)
async def root():
    return {
        "service": "distributed-rate-limiter",
        "version": "1.0.0",
        "docs": "/docs",
    }
