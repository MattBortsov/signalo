"""Phase 3 extension API tests: multi-profile subscriptions and click signals."""
from __future__ import annotations

import asyncio
import os
import socket
import uuid

import pytest
from sqlalchemy import delete, select

from shared.database import async_session_factory
from shared.models import PreferenceSignal, Subscription, User, Vacancy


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
    from alembic import command
    from alembic.config import Config

    cfg = Config("backend/alembic.ini")
    cfg.set_main_option("script_location", "backend/alembic")
    await asyncio.to_thread(command.upgrade, cfg, "head")


@pytest.fixture(autouse=True)
async def _cleanup_rows():
    if not _testdb_reachable():
        return
    async with async_session_factory() as db:
        user_ids = (
            select(User.id)
            .where(User.telegram_user_id >= 500000)
            .where(User.telegram_user_id < 501000)
        )
        await db.execute(delete(PreferenceSignal).where(PreferenceSignal.user_id.in_(user_ids)))
        await db.execute(delete(Subscription).where(Subscription.user_id.in_(user_ids)))
        await db.execute(
            delete(User)
            .where(User.telegram_user_id >= 500000)
            .where(User.telegram_user_id < 501000)
        )
        await db.commit()


async def _create_user(client, tg_id: int) -> dict:
    r = await client.post("/api/users", json={"telegram_user_id": tg_id})
    assert r.status_code in (200, 201)
    return r.json()["data"]


async def _create_vacancy() -> Vacancy:
    async with async_session_factory() as db:
        vacancy = Vacancy(
            fingerprint=uuid.uuid4().hex[:32],
            title="Blogger collab manager",
            raw_text="ищем блогеров",
            opportunity_category="blogger_opportunities",
        )
        db.add(vacancy)
        await db.commit()
        await db.refresh(vacancy)
        return vacancy


@pytestmark_db
@pytest.mark.asyncio
async def test_multi_profile_subscription_endpoints(app_client):
    tg_id = 500001
    await _create_user(app_client, tg_id)
    create_a = await app_client.post(
        f"/api/users/{tg_id}/subscriptions",
        json={"profile_name": "default", "include_keywords": ["python"]},
    )
    assert create_a.status_code == 201
    create_b = await app_client.post(
        f"/api/users/{tg_id}/subscriptions",
        json={"profile_name": "bloggers", "categories": ["blogger_opportunities"]},
    )
    assert create_b.status_code == 201
    list_resp = await app_client.get(f"/api/users/{tg_id}/subscriptions")
    assert list_resp.status_code == 200
    profiles = list_resp.json()["data"]
    assert len(profiles) == 2


@pytestmark_db
@pytest.mark.asyncio
async def test_click_signal_endpoint_persists_preference(app_client):
    tg_id = 500002
    user = await _create_user(app_client, tg_id)
    vacancy = await _create_vacancy()

    click_resp = await app_client.post(
        f"/api/users/{tg_id}/preferences/click",
        json={"vacancy_id": vacancy.id, "click_source": "card_button"},
    )
    assert click_resp.status_code == 200

    async with async_session_factory() as db:
        rows = await db.execute(
            select(PreferenceSignal).where(
                PreferenceSignal.user_id == user["id"],
                PreferenceSignal.vacancy_id == vacancy.id,
            )
        )
        signal = rows.scalar_one_or_none()
    assert signal is not None
    assert signal.signal_type == "click"
