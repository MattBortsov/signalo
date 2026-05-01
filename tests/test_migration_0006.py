"""0006_dispatcher_reliability: digest_schedule + retry_count columns."""
from __future__ import annotations

import asyncio
import os
import socket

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


def _cfg():
    from alembic.config import Config

    cfg = Config("backend/alembic.ini")
    cfg.set_main_option("script_location", "backend/alembic")
    return cfg


def test_users_has_digest_schedule_column():
    from alembic import command
    from sqlalchemy import inspect as sa_inspect
    from sqlalchemy.ext.asyncio import create_async_engine

    command.upgrade(_cfg(), "head")

    async def _collect():
        engine = create_async_engine(os.environ["DATABASE_URL"])
        async with engine.connect() as conn:
            cols = await conn.run_sync(
                lambda c: {col["name"] for col in sa_inspect(c).get_columns("users")}
            )
        await engine.dispose()
        return cols

    cols = asyncio.run(_collect())
    assert "digest_schedule" in cols


def test_delivery_queue_has_retry_count_column():
    from alembic import command
    from sqlalchemy import inspect as sa_inspect
    from sqlalchemy.ext.asyncio import create_async_engine

    command.upgrade(_cfg(), "head")

    async def _collect():
        engine = create_async_engine(os.environ["DATABASE_URL"])
        async with engine.connect() as conn:
            cols = await conn.run_sync(
                lambda c: {col["name"] for col in sa_inspect(c).get_columns("delivery_queue")}
            )
        await engine.dispose()
        return cols

    cols = asyncio.run(_collect())
    assert "retry_count" in cols
