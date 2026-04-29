"""Dependency-injection helpers for FastAPI routes."""
from __future__ import annotations

from fastapi import Header, HTTPException
from sqlalchemy.ext.asyncio import AsyncSession

from shared.config import get_settings
from shared.database import async_session_factory


async def get_db():
    """Yield an async SQLAlchemy session, scoped per request."""
    async with async_session_factory() as session:
        yield session


async def require_admin(x_admin_id: str | None = Header(default=None, alias="X-Admin-Id")) -> int:
    """Validate the X-Admin-Id header against ADMIN_USER_IDS.

    Phase 1 only: this is a placeholder until the aiogram bot is built (Phase 4),
    at which point real Telegram identity replaces this header-based check.
    """
    if x_admin_id is None:
        raise HTTPException(status_code=401, detail="missing admin credentials")
    try:
        admin_id = int(x_admin_id)
    except ValueError:
        raise HTTPException(status_code=401, detail="invalid admin credentials")
    settings = get_settings()
    if admin_id not in settings.admin_ids:
        raise HTTPException(status_code=403, detail="not authorized")
    return admin_id
