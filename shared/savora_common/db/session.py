"""Async SQLAlchemy engine/session helpers shared by every service that
touches Postgres directly (guest-experience, kitchen-ops, pricing-promo,
guest-care, logistics). Connection pooling is tuned conservatively per-pod
since each service scales horizontally — see deploy/helm values for
replica counts and infra/terraform for the RDS instance's max_connections
plus PgBouncer sizing.
"""

from __future__ import annotations

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from functools import lru_cache

from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession, async_sessionmaker, create_async_engine

from savora_common.config import settings as default_settings


@lru_cache
def get_engine(database_url: str | None = None) -> AsyncEngine:
    settings = default_settings
    url = database_url or settings.database_url
    return create_async_engine(url, pool_size=5, max_overflow=5, pool_pre_ping=True, future=True)


@lru_cache
def get_sessionmaker(database_url: str | None = None) -> async_sessionmaker[AsyncSession]:
    return async_sessionmaker(get_engine(database_url), expire_on_commit=False)


@asynccontextmanager
async def session_scope(database_url: str | None = None) -> AsyncIterator[AsyncSession]:
    sessionmaker = get_sessionmaker(database_url)
    async with sessionmaker() as session:
        try:
            yield session
            await session.commit()
        except Exception:
            await session.rollback()
            raise
