"""Environment-driven settings for the CreditWise production API."""

from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path

from src.config import PROJECT_ROOT


@dataclass(frozen=True)
class APISettings:
    env: str
    database_url: str
    redis_url: str | None
    jwt_secret_key: str
    jwt_algorithm: str
    jwt_expire_minutes: int
    allowed_origins: list[str]
    rate_limit_default: str
    rate_limit_predict: str
    dev_seed_users: bool

    @classmethod
    def from_env(cls) -> "APISettings":
        env = os.getenv("CREDITWISE_ENV", "development").strip().lower()
        default_sqlite = f"sqlite:///{(PROJECT_ROOT / 'logs' / 'creditwise.db').as_posix()}"
        database_url = os.getenv("DATABASE_URL", default_sqlite).strip()
        if database_url.startswith("postgres://"):
            database_url = database_url.replace("postgres://", "postgresql+psycopg://", 1)
        elif database_url.startswith("postgresql://") and "+psycopg" not in database_url:
            database_url = database_url.replace("postgresql://", "postgresql+psycopg://", 1)

        origins_raw = (
            os.getenv("CORS_ORIGINS")
            or os.getenv("ALLOWED_ORIGINS")
            or "http://localhost:3000,http://127.0.0.1:3000"
        )
        allowed_origins = [o.strip().rstrip("/") for o in origins_raw.split(",") if o.strip()]

        jwt_secret = os.getenv("JWT_SECRET_KEY", "dev-insecure-change-me-in-production-32bytes")
        if env == "production" and jwt_secret.startswith("dev-insecure"):
            raise RuntimeError("JWT_SECRET_KEY must be explicitly set to a strong secret in production.")

        dev_seed_flag = os.getenv("CREDITWISE_SEED_DEV_USERS", "true" if env in {"development", "test"} else "false")
        return cls(
            env=env,
            database_url=database_url,
            redis_url=os.getenv("REDIS_URL") or None,
            jwt_secret_key=jwt_secret,
            jwt_algorithm="HS256",
            jwt_expire_minutes=int(os.getenv("JWT_EXPIRE_MINUTES", "480")),
            allowed_origins=allowed_origins,
            rate_limit_default=os.getenv("RATE_LIMIT_DEFAULT", "120/minute"),
            rate_limit_predict=os.getenv("RATE_LIMIT_PREDICT", "60/minute"),
            dev_seed_users=dev_seed_flag.strip().lower() in {"1", "true", "yes"},
        )


def get_logs_dir() -> Path:
    path = PROJECT_ROOT / "logs"
    path.mkdir(parents=True, exist_ok=True)
    return path
