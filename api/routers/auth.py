"""Authentication, registration, and API key management routes."""

from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from api.auth import (
    Actor,
    create_access_token,
    generate_api_key,
    get_current_actor,
    require_roles,
)
from api.db import get_db, hash_password, verify_password
from api.models import ApiKey, User
from api.schemas import (
    ApiKeyCreateRequest,
    ApiKeyCreateResponse,
    LoginRequest,
    RegisterRequest,
    TokenResponse,
    UserProfile,
)

router = APIRouter(prefix="/v1/auth", tags=["auth"])


def _build_token_response(user: User) -> TokenResponse:
    token, expires_in = create_access_token(user)
    return TokenResponse(
        access_token=token,
        expires_in=expires_in,
        user=UserProfile(
            id=user.id,
            email=user.email,
            full_name=user.full_name,
            role=user.role,
            auth_type="jwt",
        ),
    )


@router.post("/register", response_model=TokenResponse, status_code=status.HTTP_201_CREATED)
def register(body: RegisterRequest, db: Session = Depends(get_db)) -> TokenResponse:
    normalized_email = body.email.strip().lower()
    if "@" not in normalized_email or "." not in normalized_email.split("@", 1)[-1]:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="Please enter a valid work email address.",
        )

    existing = db.scalar(select(User).where(User.email == normalized_email))
    if existing is not None:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="An account with this email already exists. Please sign in.",
        )

    user = User(
        email=normalized_email,
        full_name=body.full_name.strip(),
        hashed_password=hash_password(body.password),
        role="underwriter",
        is_active=True,
    )
    db.add(user)
    db.commit()
    db.refresh(user)
    return _build_token_response(user)


@router.post("/login", response_model=TokenResponse)
def login(body: LoginRequest, db: Session = Depends(get_db)) -> TokenResponse:
    normalized_email = body.email.strip().lower()
    user = db.scalar(select(User).where(User.email == normalized_email))
    if user is None:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid email or password.",
        )
    if not user.is_active:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="This account has been deactivated. Contact an administrator.",
        )
    try:
        valid = verify_password(body.password, user.hashed_password)
    except Exception:
        valid = False
    if not valid:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid email or password.",
        )

    return _build_token_response(user)


@router.get("/me", response_model=UserProfile)
def me(actor: Actor = Depends(get_current_actor)) -> UserProfile:
    return UserProfile(
        id=actor.user_id,
        email=actor.email,
        full_name=actor.full_name,
        role=actor.role,
        auth_type=actor.auth_type,
    )


@router.post("/api-keys", response_model=ApiKeyCreateResponse, status_code=status.HTTP_201_CREATED)
def create_api_key(
    body: ApiKeyCreateRequest,
    actor: Actor = Depends(require_roles("admin")),
    db: Session = Depends(get_db),
) -> ApiKeyCreateResponse:
    if actor.user_id is None:
        raise HTTPException(status_code=400, detail="API key creation requires a user account.")

    raw_key, key_prefix, key_hash = generate_api_key()
    record = ApiKey(
        name=body.name,
        key_prefix=key_prefix,
        key_hash=key_hash,
        role=body.role,
        owner_id=actor.user_id,
        is_active=True,
    )
    db.add(record)
    db.commit()
    db.refresh(record)

    return ApiKeyCreateResponse(
        id=record.id,
        name=record.name,
        key_prefix=record.key_prefix,
        api_key=raw_key,
        role=record.role,
        created_at=record.created_at.isoformat(),
    )
