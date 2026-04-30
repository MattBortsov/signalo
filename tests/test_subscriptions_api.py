"""Integration tests for subscription CRUD endpoints (SUB-01..04)."""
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
async def _cleanup_phase3_users_range():
    if not _testdb_reachable():
        return
    user_ids_subquery = (
        select(User.id)
        .where(User.telegram_user_id >= TG_ID_BASE)
        .where(User.telegram_user_id < TG_ID_BASE + 1000)
    )
    async with async_session_factory() as db:
        await db.execute(
            delete(DeliveryLog).where(
                DeliveryLog.user_id.in_(user_ids_subquery)
            )
        )
        await db.execute(
            delete(DeliveryQueue).where(DeliveryQueue.user_id.in_(user_ids_subquery))
        )
        await db.execute(
            delete(Subscription).where(Subscription.user_id.in_(user_ids_subquery))
        )
        await db.execute(
            delete(User)
            .where(User.telegram_user_id >= TG_ID_BASE)
            .where(User.telegram_user_id < TG_ID_BASE + 1000)
        )
        await db.commit()


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

TG_ID_BASE = 200000


async def _create_user(client, tg_id: int) -> dict:
    r = await client.post("/api/users", json={"telegram_user_id": tg_id})
    assert r.status_code in (200, 201)
    return r.json()["data"]


# ---------------------------------------------------------------------------
# Tests
# ---------------------------------------------------------------------------

@pytestmark_db
@pytest.mark.asyncio
async def test_create_subscription_returns_201(app_client):
    """POST /api/users/{tg_id}/subscription with full filter body returns 201 with arrays stored."""
    tg_id = TG_ID_BASE + 1
    await _create_user(app_client, tg_id)

    payload = {
        "include_keywords": ["python", "fastapi"],
        "exclude_keywords": ["php"],
        "skills": ["sqlalchemy"],
        "locations": ["remote"],
        "work_formats": ["remote", "hybrid"],
        "seniority_levels": ["middle", "senior"],
    }
    r = await app_client.post(f"/api/users/{tg_id}/subscription", json=payload)
    assert r.status_code == 201
    data = r.json()["data"]
    assert data["include_keywords"] == ["python", "fastapi"]
    assert data["exclude_keywords"] == ["php"]
    assert data["skills"] == ["sqlalchemy"]
    assert data["locations"] == ["remote"]
    assert data["work_formats"] == ["remote", "hybrid"]
    assert data["seniority_levels"] == ["middle", "senior"]
    assert data["is_active"] is True


@pytestmark_db
@pytest.mark.asyncio
async def test_create_subscription_duplicate_returns_409(app_client):
    """POST subscription for the same user a second time returns 409 (SUB-01 one-per-user)."""
    tg_id = TG_ID_BASE + 2
    await _create_user(app_client, tg_id)

    r1 = await app_client.post(f"/api/users/{tg_id}/subscription", json={})
    assert r1.status_code == 201

    r2 = await app_client.post(f"/api/users/{tg_id}/subscription", json={})
    assert r2.status_code == 409


@pytestmark_db
@pytest.mark.asyncio
async def test_get_subscription_returns_200(app_client):
    """GET /api/users/{tg_id}/subscription returns the subscription with all 6 array fields and is_active."""
    tg_id = TG_ID_BASE + 3
    await _create_user(app_client, tg_id)
    await app_client.post(f"/api/users/{tg_id}/subscription", json={"skills": ["go"]})

    r = await app_client.get(f"/api/users/{tg_id}/subscription")
    assert r.status_code == 200
    data = r.json()["data"]
    assert data["is_active"] is True
    assert data["skills"] == ["go"]
    # All array fields present
    for field in ("include_keywords", "exclude_keywords", "skills", "locations", "work_formats", "seniority_levels"):
        assert field in data


@pytestmark_db
@pytest.mark.asyncio
async def test_patch_subscription_pause_preserves_filters(app_client):
    """PATCH with is_active=false pauses subscription without losing filter data (SUB-04)."""
    tg_id = TG_ID_BASE + 4
    await _create_user(app_client, tg_id)
    await app_client.post(
        f"/api/users/{tg_id}/subscription",
        json={"include_keywords": ["rust"], "seniority_levels": ["lead"]},
    )

    r = await app_client.patch(f"/api/users/{tg_id}/subscription", json={"is_active": False})
    assert r.status_code == 200
    data = r.json()["data"]
    assert data["is_active"] is False
    # Filter data must be preserved
    assert data["include_keywords"] == ["rust"]
    assert data["seniority_levels"] == ["lead"]


@pytestmark_db
@pytest.mark.asyncio
async def test_patch_subscription_updates_only_supplied_field(app_client):
    """PATCH with include_keywords updates only that field; other arrays are preserved."""
    tg_id = TG_ID_BASE + 5
    await _create_user(app_client, tg_id)
    await app_client.post(
        f"/api/users/{tg_id}/subscription",
        json={"include_keywords": ["java"], "locations": ["moscow"]},
    )

    r = await app_client.patch(
        f"/api/users/{tg_id}/subscription",
        json={"include_keywords": ["python"]},
    )
    assert r.status_code == 200
    data = r.json()["data"]
    assert data["include_keywords"] == ["python"]
    assert data["locations"] == ["moscow"]  # unchanged


@pytestmark_db
@pytest.mark.asyncio
async def test_get_and_patch_unknown_user_returns_404(app_client):
    """GET and PATCH for unknown telegram_user_id return 404."""
    r_get = await app_client.get("/api/users/999999/subscription")
    assert r_get.status_code == 404

    r_patch = await app_client.patch("/api/users/999999/subscription", json={"is_active": True})
    assert r_patch.status_code == 404


@pytestmark_db
@pytest.mark.asyncio
async def test_create_subscription_with_salary_multi_currency(app_client):
    """POST subscription with salary_min_usd and salary_min_rub stores both (SUB-02)."""
    tg_id = TG_ID_BASE + 7
    await _create_user(app_client, tg_id)

    r = await app_client.post(
        f"/api/users/{tg_id}/subscription",
        json={"salary_min_usd": 2000, "salary_min_rub": 200000},
    )
    assert r.status_code == 201
    data = r.json()["data"]
    assert data["salary_min_usd"] == 2000
    assert data["salary_min_rub"] == 200000
