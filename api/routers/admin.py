"""Admin-only user management routes (/v1/admin/users)."""

from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from api.auth import Actor, require_roles
from api.db import get_db, hash_password
from api.models import User
from api.schemas import AdminUserCreateRequest, AdminUserOut, AdminUserUpdateRequest

router = APIRouter(prefix="/v1/admin", tags=["admin"])


def _to_admin_out(user: User) -> AdminUserOut:
    return AdminUserOut(
        id=user.id,
        email=user.email,
        full_name=user.full_name,
        role=user.role,
        is_active=user.is_active,
        created_at=user.created_at.isoformat(),
    )


@router.get("/users", response_model=list[AdminUserOut])
def list_users(
    _actor: Actor = Depends(require_roles("admin")),
    db: Session = Depends(get_db),
) -> list[AdminUserOut]:
    users = db.scalars(select(User).order_by(User.id.asc())).all()
    return [_to_admin_out(u) for u in users]


@router.post("/users", response_model=AdminUserOut, status_code=status.HTTP_201_CREATED)
def create_user(
    body: AdminUserCreateRequest,
    _actor: Actor = Depends(require_roles("admin")),
    db: Session = Depends(get_db),
) -> AdminUserOut:
    normalized_email = body.email.strip().lower()
    existing = db.scalar(select(User).where(User.email == normalized_email))
    if existing is not None:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"User with email '{normalized_email}' already exists.",
        )

    user = User(
        email=normalized_email,
        full_name=body.full_name.strip(),
        hashed_password=hash_password(body.password),
        role=body.role,
        is_active=True,
    )
    db.add(user)
    db.commit()
    db.refresh(user)
    return _to_admin_out(user)


@router.patch("/users/{user_id}", response_model=AdminUserOut)
def update_user(
    user_id: int,
    body: AdminUserUpdateRequest,
    actor: Actor = Depends(require_roles("admin")),
    db: Session = Depends(get_db),
) -> AdminUserOut:
    user = db.get(User, user_id)
    if user is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="User not found.")

    if actor.user_id == user_id and body.is_active is False:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Admins cannot deactivate their own account.",
        )

    if body.role is not None:
        user.role = body.role
    if body.is_active is not None:
        user.is_active = body.is_active

    db.commit()
    db.refresh(user)
    return _to_admin_out(user)
