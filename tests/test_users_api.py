"""Integration tests for POST /api/users and DELETE /api/users/{telegram_user_id}."""
from __future__ import annotations

import asyncio
import os
import socket

import pytest
from sqlalchemy import delete, select

from shared.database import async_session_factory
from shared.models import DeliveryLog, DeliveryQueue, Subscription, User


# ---------------------------------------------------------------------------
# Test DB availability guard
# ---------------------------------------------------------------------------

def _testdb_reachable() -> bool:
    url = os.environ.get("DATABASE_URL", "")
    try:
        host_part = url.split("@", 1)[1].split("/", 1)[0]
        host, _, port = host_part.partition(":")
        port = int(port or "5432")
    except Exception:
        return False
    try:
        with socket.create_connection((host, port), timeout=1.0):
            return True
    except OSError:
        return False


pytestmark_db = pytest.mark.skipif(
    not _testdb_reachable(),
    reason="Test DB unreachable — start docker compose --profile test up -d db_test",
)


@pytest.fixture(autouse=True)
async def _ensure_schema():
    if not _testdb_reachable():
        return
    from alembic.config import Config
    from alembic import command
    cfg = Config("backend/alembic.ini")
    cfg.set_main_option("script_location", "backend/alembic")
    await asyncio.to_thread(command.upgrade, cfg, "head")


@pytest.fixture(autouse=True)
async def _cleanup_users_range():
    if not _testdb_reachable():
        return
    user_ids_subquery = (
        select(User.id)
        .where(User.telegram_user_id >= 100000)
        .where(User.telegram_user_id < 101000)
    )
    async with async_session_factory() as db:
        await db.execute(delete(DeliveryLog).where(DeliveryLog.user_id.in_(user_ids_subquery)))
        await db.execute(delete(DeliveryQueue).where(DeliveryQueue.user_id.in_(user_ids_subquery)))
        await db.execute(delete(Subscription).where(Subscription.user_id.in_(user_ids_subquery)))
        await db.execute(
            delete(User)
            .where(User.telegram_user_id >= 100000)
            .where(User.telegram_user_id < 101000)
        )
        await db.commit()


# ---------------------------------------------------------------------------
# Tests
# ---------------------------------------------------------------------------

@pytestmark_db
@pytest.mark.asyncio
async def test_create_user_returns_201(app_client):
    """POST /api/users with telegram_user_id returns 201 with id and telegram_user_id."""
    r = await app_client.post("/api/users", json={"telegram_user_id": 100001})
    assert r.status_code == 201
    body = r.json()
    assert body["error"] is None
    assert body["data"]["telegram_user_id"] == 100001
    assert isinstance(body["data"]["id"], int)


@pytestmark_db
@pytest.mark.asyncio
async def test_create_user_idempotent_returns_200(app_client):
    """POST /api/users with same telegram_user_id a second time returns 200 with same id."""
    r1 = await app_client.post("/api/users", json={"telegram_user_id": 100002})
    assert r1.status_code == 201
    first_id = r1.json()["data"]["id"]

    r2 = await app_client.post("/api/users", json={"telegram_user_id": 100002})
    assert r2.status_code == 200
    assert r2.json()["data"]["id"] == first_id


@pytestmark_db
@pytest.mark.asyncio
async def test_create_user_stores_optional_fields(app_client):
    """POST /api/users with username and language stores all provided fields."""
    r = await app_client.post(
        "/api/users",
        json={"telegram_user_id": 100003, "username": "testuser", "language": "ru"},
    )
    assert r.status_code == 201
    data = r.json()["data"]
    assert data["username"] == "testuser"
    assert data["language"] == "ru"


@pytestmark_db
@pytest.mark.asyncio
async def test_delete_user_returns_200_then_404(app_client):
    """DELETE /api/users/{tg_id} returns 200; second DELETE returns 404."""
    r = await app_client.post("/api/users", json={"telegram_user_id": 100004})
    assert r.status_code == 201

    r_del = await app_client.delete("/api/users/100004")
    assert r_del.status_code == 200
    assert r_del.json()["data"]["deleted"] is True

    r_del2 = await app_client.delete("/api/users/100004")
    assert r_del2.status_code == 404


@pytest.mark.asyncio
async def test_create_user_missing_telegram_user_id_returns_422(app_client):
    """POST /api/users without telegram_user_id returns 422."""
    r = await app_client.post("/api/users", json={})
    assert r.status_code == 422
