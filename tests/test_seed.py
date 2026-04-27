"""Tests for INF-02: admin bootstrap seed script.

Requires the test DB (docker compose --profile test up -d db_test).
Skips automatically if DATABASE_URL host:port is unreachable.
"""
import asyncio
import os
import socket
import uuid

import pytest
from sqlalchemy import select

from shared.database import async_session_factory
from shared.models import SourceChannel
from backend.manage import seed_channel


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
    reason="Test DB unreachable — start `docker compose --profile test up -d db_test` and run `alembic upgrade head` first",
)


@pytest.fixture(autouse=True)
async def _ensure_schema():
    """Make sure source_channels exists before each test."""
    from alembic.config import Config
    from alembic import command
    cfg = Config("backend/alembic.ini")
    cfg.set_main_option("script_location", "backend/alembic")
    await asyncio.to_thread(command.upgrade, cfg, "head")


@pytest.fixture
def unique_handle() -> str:
    return f"@test_{uuid.uuid4().hex[:8]}"


@pytest.mark.asyncio
async def test_seed_inserts_channel(unique_handle):
    rc = await seed_channel(unique_handle)
    assert rc == 0
    async with async_session_factory() as s:
        row = (await s.execute(
            select(SourceChannel).where(SourceChannel.username == unique_handle)
        )).scalar_one()
        assert row.username == unique_handle
        assert row.is_active is True


@pytest.mark.asyncio
async def test_seed_idempotent(unique_handle, capsys):
    rc1 = await seed_channel(unique_handle)
    rc2 = await seed_channel(unique_handle)
    assert rc1 == 0
    assert rc2 == 0
    captured = capsys.readouterr().out
    assert "already exists — skipping" in captured
    async with async_session_factory() as s:
        rows = (await s.execute(
            select(SourceChannel).where(SourceChannel.username == unique_handle)
        )).all()
        assert len(rows) == 1


@pytest.mark.asyncio
async def test_seed_empty_username_returns_error_code():
    rc = await seed_channel("")
    assert rc == 2
