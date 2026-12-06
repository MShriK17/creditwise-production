"""JWT and API-key authentication with RBAC guards for CreditWise."""

from __future__ import annotations

import hashlib
import secrets
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from typing import Callable

import jwt
from fastapi import Depends, Header, HTTPException, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy import select
from sqlalchemy.orm import Session

from api.db import get_db
from api.models import ApiKey, User
from api.settings import APISettings

bearer_scheme = HTTPBearer(auto_error=False)


@dataclass(frozen=True)
class Actor:
    """Authenticated user or service client principal."""

    user_id: int | None
    email: str
    full_name: str
    role: str
    auth_type: str  # "jwt" | "api_key"


def hash_api_key(raw_key: str) -> str:
    return hashlib.sha256(raw_key.encode("utf-8")).hexdigest()


def generate_api_key() -> tuple[str, str, str]:
    """Return (raw_key, key_prefix, key_hash)."""
    raw_key = f"cw_live_{secrets.token_urlsafe(28)}"
    return raw_key, raw_key[:14], hash_api_key(raw_key)


def create_access_token(user: User, settings: APISettings | None = None) -> tuple[str, int]:
    cfg = settings or APISettings.from_env()
    expires_delta = timedelta(minutes=cfg.jwt_expire_minutes)
    now = datetime.now(timezone.utc)
    payload = {
        "sub": str(user.id),
        "email": user.email,
        "full_name": user.full_name,
        "role": user.role,
        "iat": int(now.timestamp()),
        "exp": int((now + expires_delta).timestamp()),
    }
    token = jwt.encode(payload, cfg.jwt_secret_key, algorithm=cfg.jwt_algorithm)
    return token, cfg.jwt_expire_minutes * 60


def get_current_actor(
    credentials: HTTPAuthorizationCredentials | None = Depends(bearer_scheme),
    x_api_key: str | None = Header(default=None, alias="X-API-Key"),
    db: Session = Depends(get_db),
) -> Actor:
    """Authenticate caller via Bearer JWT or X-API-Key header."""
    if credentials is not None and credentials.credentials:
        cfg = APISettings.from_env()
        try:
            decoded = jwt.decode(
                credentials.credentials,
                cfg.jwt_secret_key,
                algorithms=[cfg.jwt_algorithm],
            )
        except jwt.PyJWTError as exc:
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="Invalid or expired bearer token.",
                headers={"WWW-Authenticate": "Bearer"},
            ) from exc

        user_id = int(decoded["sub"])
        user = db.get(User, user_id)
        if user is None or not user.is_active:
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="User account is inactive or missing.",
            )
        return Actor(
            user_id=user.id,
            email=user.email,
            full_name=user.full_name,
            role=user.role,
            auth_type="jwt",
        )

    if x_api_key:
        key_hash = hash_api_key(x_api_key.strip())
        api_key = db.scalar(select(ApiKey).where(ApiKey.key_hash == key_hash, ApiKey.is_active.is_(True)))
        if api_key is None or api_key.owner is None or not api_key.owner.is_active:
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="Invalid or revoked API key.",
            )
        api_key.last_used_at = datetime.now(timezone.utc)
        db.commit()
        return Actor(
            user_id=api_key.owner_id,
            email=api_key.owner.email,
            full_name=f"{api_key.name} (API Key)",
            role=api_key.role,
            auth_type="api_key",
        )

    raise HTTPException(
        status_code=status.HTTP_401_UNAUTHORIZED,
        detail="Authentication required. Provide Bearer token or X-API-Key header.",
        headers={"WWW-Authenticate": "Bearer"},
    )


def require_roles(*allowed_roles: str) -> Callable[[Actor], Actor]:
    """Build a FastAPI dependency enforcing role membership."""

    def _guard(actor: Actor = Depends(get_current_actor)) -> Actor:
        if actor.role not in allowed_roles:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail=f"Role '{actor.role}' lacks permission. Required: {', '.join(allowed_roles)}.",
            )
        return actor

    return _guard
