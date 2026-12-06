# Lightweight production Dockerfile for CreditWise FastAPI Underwriting Service (Render / Cloud Run)
FROM python:3.12-slim

WORKDIR /app
ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    CREDITWISE_ENV=production \
    PORT=8000

RUN apt-get update && apt-get install -y --no-install-recommends libpq5 libgomp1 curl \
    && rm -rf /var/lib/apt/lists/* \
    && useradd --create-home --shell /bin/bash appuser

COPY requirements-api.txt .
RUN pip install --no-cache-dir --default-timeout=120 --retries=5 -r requirements-api.txt

COPY . .

# Reuse tracked artifacts/model_bundle.joblib when present; train only as fallback
RUN if [ ! -f artifacts/model_bundle.joblib ]; then python -m src.train; fi && chown -R appuser:appuser /app

USER appuser
EXPOSE 8000

HEALTHCHECK --interval=30s --timeout=5s --start-period=20s --retries=3 \
    CMD sh -c "curl -fsS http://localhost:${PORT:-8000}/health || exit 1"

CMD ["sh", "-c", "alembic upgrade head && uvicorn api.main:app --host 0.0.0.0 --port ${PORT:-8000} --workers ${WEB_CONCURRENCY:-1}"]
