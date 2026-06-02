# Distributed Rate Limiter

A production-grade, distributed rate limiter built with **FastAPI** and **Redis**.  
Supports four algorithms, atomic Lua scripts, and standard `RateLimit` HTTP headers.

```
POST /api/v1/check
{
  "key": "user:42",
  "limit": 100,
  "period": 60,
  "algorithm": "sliding_window_counter"
}

→ 200 OK  { "allowed": true,  "remaining": 99, ... }
→ 429     { "allowed": false, "retry_after": 12.4, ... }
```

---

## Features

- **4 algorithms** — Token Bucket, Sliding Window Log, Fixed Window Counter, Sliding Window Counter
- **Atomic** — all state changes via Redis Lua scripts; zero race conditions under concurrent load
- **Distributed** — shared Redis state works across any number of app replicas
- **Bulk endpoint** — check up to 100 keys in one request with concurrent execution
- **Standard headers** — `X-RateLimit-Limit`, `X-RateLimit-Remaining`, `X-RateLimit-Reset`, `Retry-After`
- **Optional global middleware** — apply IP-based rate limiting to every HTTP route
- **Structured JSON logs** — via `structlog`
- **Observability** — Docker Compose ships with Prometheus + Grafana + Redis Exporter
- **Full test suite** — unit tests (mocked Redis) and integration tests (real Redis)

---

## Algorithms

| Algorithm | Accuracy | Memory | Burst support | Best for |
|-----------|----------|--------|---------------|----------|
| `token_bucket` | ✅ | O(1) | ✅ Yes | APIs needing burst tolerance |
| `sliding_window_log` | ✅✅ Most precise | O(n) requests | ❌ | Low-traffic, high-precision |
| `fixed_window` | ⚠️ Boundary burst | O(1) | ❌ | Simple, high-performance |
| `sliding_window_counter` | ✅ Good approx. | O(1) | ❌ | **General purpose (default)** |

### Token Bucket

Tokens refill at a constant rate. Bursts are allowed up to `capacity`.  
Great for public APIs where some surge is acceptable.

```
capacity = burst (or limit if unset)
rate     = limit / period  (tokens/second)

on request:
  tokens += elapsed × rate   (refill)
  if tokens >= 1: tokens -= 1; allow
  else: deny
```

### Sliding Window Log

Every request timestamp is stored in a sorted set. On each check, entries older than `now - period` are removed, and the remaining count is compared to the limit.  
Most accurate but `O(n)` memory per key.

### Fixed Window Counter

A simple counter keyed by `(identifier, window_id)` where `window_id = floor(now / period)`.  
Fast and memory-efficient, but allows up to 2× the limit at window boundaries.

### Sliding Window Counter (default)

Hybrid approach: keep counters for the current and previous fixed windows,  
then estimate the count with a weighted sum:

```
estimated = prev_count × overlap_fraction + curr_count
```

`O(1)` memory, no boundary spikes, good approximation of a true sliding window.

---

## Quick Start

### Option 1: Docker Compose (recommended)

```bash
git clone https://github.com/yourhandle/distributed-rate-limiter
cd distributed-rate-limiter
docker compose up
```

| Service | URL |
|---------|-----|
| API | http://localhost:8000 |
| Swagger UI | http://localhost:8000/docs |
| Prometheus | http://localhost:9090 |
| Grafana | http://localhost:3000 (admin/admin) |

### Option 2: Local development

```bash
# 1. Start Redis
docker run -d -p 6379:6379 redis:7.4-alpine

# 2. Install deps
python -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt

# 3. Configure
cp .env.example .env   # edit if needed

# 4. Run
uvicorn app.main:app --reload
```

---

## API Reference

### `POST /api/v1/check`

Check rate limit for a single key.

**Request body:**

| Field | Type | Required | Description |
|-------|------|----------|-------------|
| `key` | string | ✅ | Client identifier (IP, user ID, API key…) |
| `limit` | int | ✅ | Max requests per window |
| `period` | int | ✅ | Window size in seconds |
| `algorithm` | string | — | Default: `sliding_window_counter` |
| `burst` | int | — | Burst capacity (Token Bucket only) |

**Response:**

```json
{
  "allowed": true,
  "limit": 100,
  "remaining": 84,
  "reset_at": 1718123456.0,
  "retry_after": 0.0,
  "algorithm": "sliding_window_counter"
}
```

**Headers:**

```
X-RateLimit-Limit: 100
X-RateLimit-Remaining: 84
X-RateLimit-Reset: 1718123456
Retry-After: 12   (only on 429)
```

---

### `POST /api/v1/check/bulk`

Check up to 100 keys concurrently.

```json
{
  "requests": [
    { "key": "user:1", "limit": 100, "period": 60 },
    { "key": "user:2", "limit": 50,  "period": 60, "algorithm": "token_bucket" }
  ]
}
```

---

### `GET /api/v1/algorithms`

List all supported algorithms with descriptions.

### `POST /api/v1/admin/reset`

Reset state for a specific key.

```json
{ "key": "user:42", "algorithm": "sliding_window_counter" }
```

### `GET /api/v1/admin/redis/info`

Return Redis server stats (version, memory, connected clients).

### `GET /health`

Returns `{ "status": "ok", "redis": true }`.

---

## Running Tests

```bash
# Unit tests only (no Redis required)
pytest tests/unit/

# Unit + integration tests (Redis must be running)
pytest -m "integration" tests/integration/

# Full suite with coverage report
pytest --cov=app --cov-report=html
open htmlcov/index.html
```

---

## Load Testing

```bash
# Start the stack first
docker compose up -d

# Run Locust
pip install locust
locust -f scripts/loadtest.py --host http://localhost:8000

# Open http://localhost:8089
# Configure users and spawn rate, then start
```

---

## Architecture

```
┌─────────────────────────────────────────────────────┐
│                   FastAPI App                        │
│                                                      │
│  RateLimitMiddleware (optional global IP limiting)   │
│           │                                          │
│  ┌────────▼────────┐    ┌────────────────────────┐  │
│  │  /api/v1/check  │    │  /api/v1/check/bulk    │  │
│  └────────┬────────┘    └───────────┬────────────┘  │
│           │                         │                │
│           └──────────┬──────────────┘                │
│                      ▼                               │
│             AlgorithmFactory                         │
│      ┌───────────────┼──────────────┐                │
│      ▼               ▼             ▼                 │
│  TokenBucket  SlidingWindowLog  FixedWindow          │
│      └───────────────┼──────────────┘                │
│                      ▼                               │
│               RedisService                           │
│         (async pool + Lua scripts)                   │
└──────────────────────┼──────────────────────────────┘
                       │
                 ┌─────▼──────┐
                 │   Redis     │
                 │  (shared    │
                 │   state)    │
                 └────────────┘
```

Key design decisions:

- **Lua scripts for atomicity**: Redis executes Lua scripts as a single atomic unit. This prevents TOCTOU race conditions when checking and updating counters under high concurrency — no `MULTI/EXEC` needed.
- **Connection pooling**: `redis.asyncio` with a shared `ConnectionPool` minimizes connection overhead. At 4 workers × 50 connections = 200 max connections to Redis.
- **Async throughout**: FastAPI + `redis.asyncio` means rate limit checks never block the event loop, even at thousands of requests/second.
- **Stateless app layer**: all state lives in Redis, so the FastAPI app can scale horizontally with no coordination.

---

## Configuration Reference

All settings can be overridden via environment variables or `.env`:

| Variable | Default | Description |
|----------|---------|-------------|
| `REDIS_HOST` | `localhost` | Redis hostname |
| `REDIS_PORT` | `6379` | Redis port |
| `REDIS_PASSWORD` | — | Redis AUTH password |
| `REDIS_MAX_CONNECTIONS` | `50` | Connection pool size |
| `DEFAULT_ALGORITHM` | `sliding_window_counter` | Fallback algorithm |
| `ENABLE_GLOBAL_RATE_LIMIT` | `false` | Enable IP-based middleware |
| `GLOBAL_RATE` | `1000` | Requests per `GLOBAL_PERIOD` for middleware |
| `GLOBAL_PERIOD` | `60` | Period in seconds for middleware |
| `LOG_FORMAT` | `json` | `json` or `console` |
| `LOG_LEVEL` | `INFO` | Log level |

---

## Project Structure

```
distributed-rate-limiter/
├── app/
│   ├── main.py                    # FastAPI app, lifespan
│   ├── core/
│   │   ├── config.py              # Pydantic settings
│   │   ├── exceptions.py          # Custom exceptions
│   │   └── logging.py             # structlog setup
│   ├── algorithms/
│   │   ├── base.py                # Abstract base + RateLimitResult
│   │   ├── token_bucket.py        # Token Bucket + Lua script
│   │   ├── sliding_window_log.py  # Sliding Window Log + Lua script
│   │   ├── fixed_window.py        # Fixed Window Counter + Lua script
│   │   ├── sliding_window_counter.py  # Sliding Window Counter + Lua script
│   │   └── __init__.py            # Factory + registry
│   ├── middleware/
│   │   └── rate_limit_middleware.py
│   ├── models/
│   │   └── schemas.py             # Pydantic request/response models
│   ├── routes/
│   │   ├── limiter.py             # /check, /check/bulk, /algorithms
│   │   ├── health.py              # /health
│   │   └── admin.py               # /admin/reset, /admin/redis/info
│   └── services/
│       └── redis_service.py       # Async Redis client + Lua executor
├── tests/
│   ├── conftest.py                # Fixtures (mock Redis, async client)
│   ├── unit/
│   │   └── test_algorithms.py     # All 4 algorithms, factory, headers
│   └── integration/
│       └── test_integration.py    # Real Redis + API end-to-end
├── scripts/
│   └── loadtest.py                # Locust load test
├── monitoring/
│   └── prometheus.yml
├── .github/workflows/ci.yml       # Unit → Integration → Lint → Docker
├── docker-compose.yml
├── Dockerfile
├── pytest.ini
├── requirements.txt
└── .env.example
```

---

## License

MIT
