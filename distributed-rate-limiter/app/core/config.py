"""
Application configuration using pydantic-settings.
All values can be overridden via environment variables.
"""
from typing import Literal
from pydantic_settings import BaseSettings


class Settings(BaseSettings):
    # Application
    APP_NAME: str = "distributed-rate-limiter"
    APP_ENV: Literal["development", "testing", "production"] = "development"
    DEBUG: bool = False

    # Redis
    REDIS_HOST: str = "localhost"
    REDIS_PORT: int = 6379
    REDIS_DB: int = 0
    REDIS_PASSWORD: str | None = None
    REDIS_MAX_CONNECTIONS: int = 50
    REDIS_SOCKET_TIMEOUT: float = 1.0
    REDIS_SOCKET_CONNECT_TIMEOUT: float = 1.0

    # Rate Limiting Defaults
    DEFAULT_ALGORITHM: Literal[
        "token_bucket", "sliding_window_log", "fixed_window", "sliding_window_counter"
    ] = "sliding_window_counter"
    DEFAULT_RATE: int = 100          # requests
    DEFAULT_PERIOD: int = 60         # seconds
    DEFAULT_BURST: int = 20          # extra burst capacity (token bucket only)

    # Key prefix in Redis
    REDIS_KEY_PREFIX: str = "ratelimit"
    KEY_TTL_BUFFER: int = 10         # extra seconds added to TTL

    # Middleware (apply rate limiting globally to all routes)
    ENABLE_GLOBAL_RATE_LIMIT: bool = False
    GLOBAL_RATE: int = 1000
    GLOBAL_PERIOD: int = 60

    # Observability
    LOG_LEVEL: str = "INFO"
    LOG_FORMAT: Literal["json", "console"] = "json"
    METRICS_ENABLED: bool = True

    class Config:
        env_file = ".env"
        case_sensitive = True


settings = Settings()
