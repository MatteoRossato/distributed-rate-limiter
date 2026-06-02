"""
Request and response models.
"""
from pydantic import BaseModel, Field, field_validator
from typing import Literal


class RateLimitRequest(BaseModel):
    """Payload for the /check endpoint."""
    key: str = Field(
        ...,
        min_length=1,
        max_length=256,
        description="Unique client identifier (IP, user ID, API key, etc.)",
        examples=["user:42", "ip:192.168.1.1", "api_key:abc123"],
    )
    limit: int = Field(
        ...,
        ge=1,
        le=1_000_000,
        description="Maximum number of requests allowed in the time window.",
        examples=[100],
    )
    period: int = Field(
        ...,
        ge=1,
        le=86_400,
        description="Time window in seconds.",
        examples=[60],
    )
    algorithm: Literal[
        "token_bucket",
        "sliding_window_log",
        "fixed_window",
        "sliding_window_counter",
    ] = Field(
        default="sliding_window_counter",
        description="Rate limiting algorithm to use.",
    )
    burst: int | None = Field(
        default=None,
        ge=1,
        description="Burst capacity for token bucket algorithm.",
    )

    @field_validator("key")
    @classmethod
    def sanitize_key(cls, v: str) -> str:
        # Prevent Redis key injection with special characters
        forbidden = {" ", "\n", "\r", "\t"}
        if any(c in v for c in forbidden):
            raise ValueError("Key must not contain whitespace characters.")
        return v


class RateLimitResponse(BaseModel):
    """Response from the /check endpoint."""
    allowed: bool = Field(description="Whether the request should proceed.")
    limit: int = Field(description="Total configured limit.")
    remaining: int = Field(description="Remaining requests in the current window.")
    reset_at: float = Field(description="Unix timestamp when the window resets.")
    retry_after: float = Field(
        default=0.0,
        description="Seconds to wait before retrying. 0 if allowed.",
    )
    algorithm: str = Field(description="Algorithm used for this check.")


class BulkRateLimitRequest(BaseModel):
    """Check multiple keys in one request."""
    requests: list[RateLimitRequest] = Field(
        ...,
        min_length=1,
        max_length=100,
        description="Up to 100 rate limit checks.",
    )


class BulkRateLimitResponse(BaseModel):
    results: list[RateLimitResponse]


class ResetRequest(BaseModel):
    key: str = Field(..., description="Key to reset.")
    algorithm: str = Field(default="sliding_window_counter")


class HealthResponse(BaseModel):
    status: Literal["ok", "degraded", "down"]
    redis: bool
    version: str = "1.0.0"


class RedisInfoResponse(BaseModel):
    redis_version: str | None
    connected_clients: int | None
    used_memory_human: str | None
    total_commands_processed: int | None
    uptime_in_seconds: int | None
