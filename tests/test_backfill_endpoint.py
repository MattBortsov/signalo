"""Contract tests for POST /api/sources/{id}/backfill (SRC-03)."""
from __future__ import annotations

import os
import socket
import uuid
from contextlib import asynccontextmanager
from unittest.mock import MagicMock, patch

import pytest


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


pytestmark = pytest.mark.skipif(
    not _testdb_reachable(),
    reason="Test DB unreachable — start docker compose --profile test up -d db_test",
)


@pytest.fixture(autouse=True)
async def _ensure_schema():
    import asyncio
    from alembic.config import Config
    from alembic import command
    cfg = Config("backend/alembic.ini")
    cfg.set_main_option("script_location", "backend/alembic")
    await asyncio.to_thread(command.upgrade, cfg, "head")


def _admin() -> dict:
    return {"X-Admin-Id": "111"}


def _u() -> str:
    return f"@bf_{uuid.uuid4().hex[:8]}"


@pytest.mark.asyncio
async def test_backfill_unknown_id_returns_404(app_client):
    from shared.config import get_settings
    get_settings.cache_clear()
    r = await app_client.post("/api/sources/9999999/backfill", json={}, headers=_admin())
    assert r.status_code == 404
    assert r.json()["error"] == "source not found"


@pytest.mark.asyncio
async def test_backfill_requires_admin(app_client):
    r = await app_client.post("/api/sources/1/backfill", json={})
    assert r.status_code == 401


@pytest.mark.asyncio
async def test_backfill_happy_path_with_limit(app_client):
    from shared.config import get_settings
    get_settings.cache_clear()
    # Create a source first
    u = _u()
    r1 = await app_client.post("/api/sources", json={"username": u}, headers=_admin())
    assert r1.status_code == 201, r1.text
    sid = r1.json()["data"]["id"]

    from backend.ingestion.poller import JobRunResult

    captured = {}

    async def fake_poll_source(source, client, db, backfill_limit=None):
        captured["backfill_limit"] = backfill_limit
        return JobRunResult(
            job_run_id="abc123",
            source_id=source.id,
            channel_id=42,
            messages_fetched=3,
            duplicates_skipped=0,
            retry_count=0,
        )

    @asynccontextmanager
    async def fake_client():
        yield MagicMock()

    with patch("backend.routers.sources.build_telethon_client", fake_client), \
         patch("backend.routers.sources.poll_source", fake_poll_source):
        r = await app_client.post(
            f"/api/sources/{sid}/backfill", json={"limit": 5}, headers=_admin()
        )

    assert r.status_code == 200, r.text
    env = r.json()
    assert env["error"] is None
    assert env["data"]["messages_fetched"] == 3
    assert env["data"]["job_run_id"] == "abc123"
    assert captured["backfill_limit"] == 5


@pytest.mark.asyncio
async def test_backfill_default_limit(app_client):
    from shared.config import get_settings
    get_settings.cache_clear()
    u = _u()
    r1 = await app_client.post("/api/sources", json={"username": u}, headers=_admin())
    assert r1.status_code == 201, r1.text
    sid = r1.json()["data"]["id"]

    from backend.ingestion.poller import JobRunResult
    captured = {}

    async def fake_poll_source(source, client, db, backfill_limit=None):
        captured["backfill_limit"] = backfill_limit
        return JobRunResult(
            job_run_id="x", source_id=source.id, channel_id=None,
            messages_fetched=0, duplicates_skipped=0, retry_count=0,
        )

    @asynccontextmanager
    async def fake_client():
        yield MagicMock()

    with patch("backend.routers.sources.build_telethon_client", fake_client), \
         patch("backend.routers.sources.poll_source", fake_poll_source):
        r = await app_client.post(f"/api/sources/{sid}/backfill", headers=_admin())

    assert r.status_code == 200, r.text
    assert captured["backfill_limit"] is None  # default is delegated to poll_source
