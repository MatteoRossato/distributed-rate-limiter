"""
Algorithm factory — maps algorithm names to their implementations.
"""
from typing import Literal

from app.algorithms.base import BaseRateLimiter
from app.algorithms.token_bucket import TokenBucketLimiter
from app.algorithms.sliding_window_log import SlidingWindowLogLimiter
from app.algorithms.fixed_window import FixedWindowLimiter
from app.algorithms.sliding_window_counter import SlidingWindowCounterLimiter
from app.services.redis_service import RedisService
from app.core.exceptions import InvalidAlgorithm

AlgorithmName = Literal[
    "token_bucket",
    "sliding_window_log",
    "fixed_window",
    "sliding_window_counter",
]

ALGORITHM_REGISTRY: dict[str, type[BaseRateLimiter]] = {
    "token_bucket": TokenBucketLimiter,
    "sliding_window_log": SlidingWindowLogLimiter,
    "fixed_window": FixedWindowLimiter,
    "sliding_window_counter": SlidingWindowCounterLimiter,
}


def get_limiter(algorithm: str, redis: RedisService) -> BaseRateLimiter:
    """
    Instantiate and return the limiter for the given algorithm name.
    
    Raises:
        InvalidAlgorithm: if the algorithm is not registered.
    """
    cls = ALGORITHM_REGISTRY.get(algorithm)
    if cls is None:
        raise InvalidAlgorithm(
            f"Unknown algorithm '{algorithm}'. "
            f"Available: {list(ALGORITHM_REGISTRY.keys())}"
        )
    return cls(redis)


__all__ = [
    "get_limiter",
    "AlgorithmName",
    "ALGORITHM_REGISTRY",
    "BaseRateLimiter",
    "TokenBucketLimiter",
    "SlidingWindowLogLimiter",
    "FixedWindowLimiter",
    "SlidingWindowCounterLimiter",
]
