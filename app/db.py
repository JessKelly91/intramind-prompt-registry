"""Async SQLAlchemy database setup."""

from __future__ import annotations

from collections.abc import AsyncIterator

from sqlalchemy.ext.asyncio import (
    AsyncSession,
    async_sessionmaker,
    create_async_engine,
)
from sqlalchemy.orm import DeclarativeBase

from app.config import get_settings


class Base(DeclarativeBase):
    """Base class for ORM models."""


settings = get_settings()
engine = create_async_engine(settings.database_url, pool_pre_ping=True)
SessionLocal = async_sessionmaker(
    bind=engine,
    class_=AsyncSession,
    expire_on_commit=False,
)


async def get_session() -> AsyncIterator[AsyncSession]:
    """FastAPI dependency yielding an async database session."""

    async with SessionLocal() as session:
        yield session


async def create_schema() -> None:
    """Create tables directly for local/dev/test runs.

    Production deployments should use Alembic migrations; this is intentionally
    gated by PROMPT_REGISTRY_AUTO_CREATE_SCHEMA.
    """

    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
