"""Integration tests for GET /api/vacancies and GET /api/vacancies/{id} (VAC-01)."""
from __future__ import annotations

import asyncio
import os
import socket
import uuid

import pytest
from sqlalchemy import delete

from shared.database import async_session_factory
from shared.models import RawMessage, Source, Vacancy, VacancyStatus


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


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _admin_headers(admin_id: int = 111) -> dict:
    return {"X-Admin-Id": str(admin_id)}


async def _seed_vacancy(
    status: VacancyStatus = VacancyStatus.new,
    title: str = "Python Dev",
    company: str = "Acme",
) -> int:
    """Insert a Vacancy row directly and return its id."""
    async with async_session_factory() as s:
        src = Source(username=f"@vac_{uuid.uuid4().hex[:8]}", is_active=True)
        s.add(src)
        await s.flush()
        rm = RawMessage(
            source_id=src.id,
            telegram_message_id=uuid.uuid4().int % 10**9,
            text="We're hiring",
        )
        s.add(rm)
        await s.flush()
        vac = Vacancy(
            raw_message_id=rm.id,
            source_id=src.id,
            fingerprint=uuid.uuid4().hex[:16],
            status=status,
            title=title,
            company=company,
            raw_text="We're hiring",
            confidence_score=0.9,
        )
        s.add(vac)
        await s.commit()
        await s.refresh(vac)
        return vac.id


# ---------------------------------------------------------------------------
# Tests
# ---------------------------------------------------------------------------

@pytest.mark.asyncio
async def test_list_vacancies_requires_admin(app_client):
    """No X-Admin-Id header → 401."""
    from shared.config import get_settings
    get_settings.cache_clear()
    r = await app_client.get("/api/vacancies")
    assert r.status_code == 401
    assert r.json()["data"] is None


@pytestmark_db
@pytest.mark.asyncio
async def test_list_vacancies_returns_seeded(app_client):
    """Seed two vacancies, GET /api/vacancies returns both with correct envelope."""
    from shared.config import get_settings
    get_settings.cache_clear()
    id1 = await _seed_vacancy(title="Dev A")
    id2 = await _seed_vacancy(title="Dev B")

    r = await app_client.get("/api/vacancies", headers=_admin_headers())
    assert r.status_code == 200
    body = r.json()
    assert body["error"] is None
    ids = {v["id"] for v in body["data"]}
    assert id1 in ids
    assert id2 in ids


@pytestmark_db
@pytest.mark.asyncio
async def test_list_vacancies_filter_by_status(app_client):
    """Seed mixed statuses; ?status=rejected returns only rejected ones."""
    from shared.config import get_settings
    get_settings.cache_clear()
    rej_id = await _seed_vacancy(status=VacancyStatus.rejected, title="Rejected Job")
    new_id = await _seed_vacancy(status=VacancyStatus.new, title="New Job")

    r = await app_client.get("/api/vacancies?status=rejected", headers=_admin_headers())
    assert r.status_code == 200
    ids = {v["id"] for v in r.json()["data"]}
    assert rej_id in ids
    assert new_id not in ids
    # All returned items have rejected status
    assert all(v["status"] == "rejected" for v in r.json()["data"])


@pytestmark_db
@pytest.mark.asyncio
async def test_get_vacancy_by_id(app_client):
    """GET /api/vacancies/{id} returns 200 with full payload."""
    from shared.config import get_settings
    get_settings.cache_clear()
    vac_id = await _seed_vacancy(title="Target Job", company="TargetCo")

    r = await app_client.get(f"/api/vacancies/{vac_id}", headers=_admin_headers())
    assert r.status_code == 200
    body = r.json()
    assert body["error"] is None
    assert body["data"]["id"] == vac_id
    assert body["data"]["title"] == "Target Job"
    assert body["data"]["company"] == "TargetCo"
    assert "fingerprint" in body["data"]
    assert "confidence_score" in body["data"]


@pytest.mark.asyncio
async def test_get_vacancy_404(app_client):
    """Unknown vacancy id → 404 with envelope error message."""
    from shared.config import get_settings
    get_settings.cache_clear()
    r = await app_client.get("/api/vacancies/9999999", headers=_admin_headers())
    assert r.status_code == 404
    body = r.json()
    assert body["data"] is None
    assert body["error"] == "vacancy not found"
