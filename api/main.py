"""Real-time FastAPI inference server for CreditWise Loan System."""

from __future__ import annotations

import uuid
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from slowapi import Limiter, _rate_limit_exceeded_handler
from slowapi.errors import RateLimitExceeded
from slowapi.util import get_remote_address

from api.db import db_manager, seed_default_users
from api.registry import registry
from api.routers import admin, audit, auth, monitoring, underwriting
from api.schemas import HealthResponse
from api.settings import APISettings


def create_limiter(settings: APISettings) -> Limiter:
    storage_uri = settings.redis_url if settings.redis_url else "memory://"
    return Limiter(
        key_func=get_remote_address,
        default_limits=[settings.rate_limit_default],
        storage_uri=storage_uri,
    )


@asynccontextmanager
async def lifespan(_app: FastAPI):
    settings = APISettings.from_env()
    registry.load()
    db_manager.create_tables()
    if settings.dev_seed_users:
        with db_manager.SessionLocal() as session:
            seed_default_users(session)
    yield
    db_manager.dispose()


def create_app() -> FastAPI:
    settings = APISettings.from_env()
    limiter = create_limiter(settings)

    application = FastAPI(
        title="CreditWise Real-Time Loan Underwriting API",
        version="2.0.0",
        description=(
            "Production ML loan underwriting platform for SecureTrust Bank with "
            "PostgreSQL audit persistence, JWT/API-key RBAC, policy guardrails, "
            "SHAP explainability, and statistical drift monitoring."
        ),
        lifespan=lifespan,
    )
    application.state.limiter = limiter
    application.add_exception_handler(RateLimitExceeded, _rate_limit_exceeded_handler)  # type: ignore[arg-type]

    cors_regex = (
        r"^https?://(localhost|127\.0\.0\.1|192\.168\.\d+\.\d+|10\.\d+\.\d+\.\d+)(:\d+)?$"
        if settings.env != "production"
        else None
    )
    application.add_middleware(
        CORSMiddleware,
        allow_origins=settings.allowed_origins,
        allow_origin_regex=cors_regex,
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    @application.middleware("http")
    async def attach_request_id(request: Request, call_next):
        req_id = request.headers.get("X-Request-ID") or uuid.uuid4().hex
        response = await call_next(request)
        response.headers["X-Request-ID"] = req_id
        return response

    @application.get("/health", response_model=HealthResponse, tags=["health"])
    def health() -> HealthResponse:
        loaded = registry.bundle is not None
        db_ok = db_manager.health_check()
        return HealthResponse(
            status="ok" if (loaded and db_ok) else "degraded",
            model_loaded=loaded,
            database_connected=db_ok,
            model_version=str(registry.bundle.get("model_version", "unloaded")) if loaded and registry.bundle else "unloaded",
        )

    application.include_router(auth.router)
    application.include_router(admin.router)
    application.include_router(underwriting.router)
    application.include_router(audit.router)
    application.include_router(monitoring.router)
    return application


app = create_app()
