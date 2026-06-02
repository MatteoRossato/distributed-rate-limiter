"""Custom exceptions for the rate limiter."""


class RateLimitExceeded(Exception):
    """Raised when a client exceeds their rate limit."""
    def __init__(self, key: str, limit: int, reset_at: float):
        self.key = key
        self.limit = limit
        self.reset_at = reset_at
        super().__init__(f"Rate limit exceeded for key '{key}'")


class RedisConnectionError(Exception):
    """Raised when Redis is unreachable."""


class InvalidAlgorithm(Exception):
    """Raised when an unknown algorithm is requested."""
