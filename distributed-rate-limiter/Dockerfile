# ---- Build stage ----
FROM python:3.12-slim AS builder

WORKDIR /build

# Install dependencies into a venv for cleaner layering
RUN python -m venv /opt/venv
ENV PATH="/opt/venv/bin:$PATH"

COPY requirements.txt .
RUN pip install --no-cache-dir --upgrade pip && \
    pip install --no-cache-dir -r requirements.txt


# ---- Runtime stage ----
FROM python:3.12-slim AS runtime

# Non-root user for security
RUN addgroup --system app && adduser --system --group app
USER app

WORKDIR /app

# Copy venv from builder
COPY --from=builder /opt/venv /opt/venv
ENV PATH="/opt/venv/bin:$PATH"

# Copy application code
COPY --chown=app:app app/ ./app/

EXPOSE 8000

# Use multiple workers in production; tune based on CPU count
CMD ["uvicorn", "app.main:app", \
     "--host", "0.0.0.0", \
     "--port", "8000", \
     "--workers", "4", \
     "--loop", "uvloop", \
     "--access-log"]
