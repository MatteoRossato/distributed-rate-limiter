"""
Distributed Rate Limiter - FastAPI Application
"""
import time
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request, Response
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
import structlog

from app.routes import limiter, health, admin
from app.services.redis_service import RedisService
from app.middleware.rate_limit_middleware import RateLimitMiddleware
from app.core.config import settings
from app.core.logging import setup_logging

setup_logging()
logger = structlog.get_logger()


@asynccontextmanager
async def lifespan(app: FastAPI):
    """Manage application lifespan: startup and shutdown."""
    logger.info("Starting Distributed Rate Limiter", version="1.0.0")
    redis = RedisService()
    await redis.connect()
    app.state.redis = redis
    logger.info("Redis connection established", host=settings.REDIS_HOST, port=settings.REDIS_PORT)
    yield
    logger.info("Shutting down...")
    await redis.disconnect()


app = FastAPI(
    title="Distributed Rate Limiter",
    description="""
    A production-grade distributed rate limiter supporting multiple algorithms:
    
    - **Token Bucket**: Smooth traffic with burst support
    - **Sliding Window Log**: Precise request counting  
    - **Fixed Window Counter**: Simple and fast
    - **Sliding Window Counter**: Memory-efficient approximation
    
    Built with Redis for distributed state and FastAPI for high performance.
    """,
    version="1.0.0",
    lifespan=lifespan,
    docs_url="/docs",
    redoc_url="/redoc",
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)

app.add_middleware(RateLimitMiddleware)

app.include_router(health.router, tags=["Health"])
app.include_router(limiter.router, prefix="/api/v1", tags=["Rate Limiter"])
app.include_router(admin.router, prefix="/api/v1/admin", tags=["Admin"])


@app.exception_handler(Exception)
async def global_exception_handler(request: Request, exc: Exception):
    logger.error("Unhandled exception", error=str(exc), path=request.url.path)
    return JSONResponse(
        status_code=500,
        content={"error": "Internal server error", "detail": str(exc)},
    )
