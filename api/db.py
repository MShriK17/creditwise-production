"""Database engine, session lifecycle, and dev seeding for CreditWise."""

from __future__ import annotations

import os
from collections.abc import Generator
from pathlib import Path
from typing import Any

import bcrypt
from sqlalchemy import create_engine, select, text
from sqlalchemy.engine import Engine
from sqlalchemy.orm import Session, sessionmaker

from api.models import Base, User
from api.settings import APISettings, get_logs_dir


def normalize_database_url(database_url: str) -> str:
    """Normalize postgres:// / postgresql:// URLs to postgresql+psycopg:// for SQLAlchemy 2.0."""
    url = database_url.strip()
    if url.startswith("postgres://"):
        return url.replace("postgres://", "postgresql+psycopg://", 1)
    if url.startswith("postgresql://") and "+psycopg" not in url:
        return url.replace("postgresql://", "postgresql+psycopg://", 1)
    return url


def create_db_engine(database_url: str) -> Engine:
    normalized_url = normalize_database_url(database_url)
    kwargs: dict[str, Any] = {"pool_pre_ping": True}
    if normalized_url.startswith("sqlite"):
        kwargs["connect_args"] = {"check_same_thread": False}
    return create_engine(normalized_url, **kwargs)


class DatabaseManager:
    """Holds the active SQLAlchemy engine and session factory."""

    def __init__(self, database_url: str | None = None) -> None:
        settings = APISettings.from_env()
        self.database_url = normalize_database_url(database_url or settings.database_url)
        if self.database_url.startswith("sqlite:///"):
            db_file = Path(self.database_url.replace("sqlite:///", "", 1))
            if str(db_file) != ":memory:":
                db_file.parent.mkdir(parents=True, exist_ok=True)
        else:
            get_logs_dir()

        self.engine = create_db_engine(self.database_url)
        self.SessionLocal = sessionmaker(bind=self.engine, autoflush=False, autocommit=False, expire_on_commit=False)

    def configure(self, database_url: str) -> None:
        self.dispose()
        self.database_url = normalize_database_url(database_url)
        if self.database_url.startswith("sqlite:///"):
            db_file = Path(self.database_url.replace("sqlite:///", "", 1))
            if str(db_file) != ":memory:":
                db_file.parent.mkdir(parents=True, exist_ok=True)
        self.engine = create_db_engine(self.database_url)
        self.SessionLocal = sessionmaker(bind=self.engine, autoflush=False, autocommit=False, expire_on_commit=False)

    def create_tables(self) -> None:
        Base.metadata.create_all(bind=self.engine)

    def health_check(self) -> bool:
        try:
            with self.engine.connect() as conn:
                conn.execute(text("SELECT 1"))
            return True
        except Exception:
            return False

    def dispose(self) -> None:
        self.engine.dispose()


db_manager = DatabaseManager()


def get_db() -> Generator[Session, None, None]:
    session = db_manager.SessionLocal()
    try:
        yield session
    finally:
        session.close()


def hash_password(password: str) -> str:
    return bcrypt.hashpw(password.encode("utf-8"), bcrypt.gensalt()).decode("utf-8")


def verify_password(plain_password: str, hashed_password: str) -> bool:
    return bcrypt.checkpw(plain_password.encode("utf-8"), hashed_password.encode("utf-8"))


def seed_default_users(session: Session) -> None:
    """Idempotently seed local development accounts when enabled."""
    existing = session.scalar(select(User.id).limit(1))
    if existing is not None:
        return

    admin_pw = os.getenv("CREDITWISE_DEV_ADMIN_PASSWORD", "Admin123!")
    officer_pw = os.getenv("CREDITWISE_DEV_OFFICER_PASSWORD", "Officer123!")
    underwriter_pw = os.getenv("CREDITWISE_DEV_UNDERWRITER_PASSWORD", "Underwriter123!")

    users = [
        User(
            email="admin@securetrust.bank",
            full_name="Platform Admin",
            hashed_password=hash_password(admin_pw),
            role="admin",
            is_active=True,
        ),
        User(
            email="officer@securetrust.bank",
            full_name="Senior Credit Officer",
            hashed_password=hash_password(officer_pw),
            role="senior_officer",
            is_active=True,
        ),
        User(
            email="underwriter@securetrust.bank",
            full_name="Loan Underwriter",
            hashed_password=hash_password(underwriter_pw),
            role="underwriter",
            is_active=True,
        ),
    ]
    session.add_all(users)
    session.commit()
