"""Migration 0004 tests — users, subscriptions, delivery_queue, delivery_log.

Live-DB tests guarded by _testdb_reachable(); skip if test DB not running.
Run: docker compose --profile test up db_test -d first.
"""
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
    reason="Test DB unreachable — start `docker compose --profile test up -d db_test` first",
)


def _cfg():
    from alembic.config import Config
    cfg = Config("backend/alembic.ini")
    cfg.set_main_option("script_location", "backend/alembic")
    return cfg


def _upgrade_head():
    from alembic import command
    command.upgrade(_cfg(), "head")


def test_migration_0004_tables_exist():
    """After upgrade head, all 4 Phase 3 tables are present."""
    from sqlalchemy.ext.asyncio import create_async_engine
    from sqlalchemy import inspect as sa_inspect

    _upgrade_head()

    async def _get_tables() -> set:
        engine = create_async_engine(os.environ["DATABASE_URL"])
        async with engine.connect() as conn:
            tables = await conn.run_sync(lambda c: set(sa_inspect(c).get_table_names()))
        await engine.dispose()
        return tables

    tables = asyncio.run(_get_tables())
    for expected in ("users", "subscriptions", "delivery_queue", "delivery_log"):
        assert expected in tables, f"Table '{expected}' not found after migration 0004"


def test_subscriptions_unique_constraint():
    """subscriptions has unique constraint for profile uniqueness per user."""
    from sqlalchemy.ext.asyncio import create_async_engine
    from sqlalchemy import inspect as sa_inspect

    _upgrade_head()

    async def _get_uqs() -> list:
        engine = create_async_engine(os.environ["DATABASE_URL"])
        async with engine.connect() as conn:
            uqs = await conn.run_sync(lambda c: sa_inspect(c).get_unique_constraints("subscriptions"))
        await engine.dispose()
        return uqs

    uqs = asyncio.run(_get_uqs())
    names = {u["name"] for u in uqs}
    assert (
        "uq_subscriptions_user_id" in names
        or "uq_subscriptions_user_profile_name" in names
    ), f"Expected subscription unique constraint, got: {names}"


def test_delivery_log_unique_constraint():
    """delivery_log has unique constraint on (user_id, vacancy_id) named uq_delivery_log_user_vacancy."""
    from sqlalchemy.ext.asyncio import create_async_engine
    from sqlalchemy import inspect as sa_inspect

    _upgrade_head()

    async def _get_uqs() -> list:
        engine = create_async_engine(os.environ["DATABASE_URL"])
        async with engine.connect() as conn:
            uqs = await conn.run_sync(lambda c: sa_inspect(c).get_unique_constraints("delivery_log"))
        await engine.dispose()
        return uqs

    uqs = asyncio.run(_get_uqs())
    uq_map = {u["name"]: u for u in uqs}
    assert "uq_delivery_log_user_vacancy" in uq_map, f"Expected uq_delivery_log_user_vacancy, got: {set(uq_map)}"
    col_names = set(uq_map["uq_delivery_log_user_vacancy"]["column_names"])
    assert col_names == {"user_id", "vacancy_id"}


def test_subscriptions_include_keywords_is_array():
    """subscriptions.include_keywords column type is ARRAY of TEXT."""
    from sqlalchemy.ext.asyncio import create_async_engine
    from sqlalchemy import inspect as sa_inspect

    _upgrade_head()

    async def _get_col_type() -> str:
        engine = create_async_engine(os.environ["DATABASE_URL"])
        async with engine.connect() as conn:
            cols = await conn.run_sync(
                lambda c: {col["name"]: col for col in sa_inspect(c).get_columns("subscriptions")}
            )
        await engine.dispose()
        return cols

    cols = asyncio.run(_get_col_type())
    assert "include_keywords" in cols, "include_keywords column not found in subscriptions"
    col_type = type(cols["include_keywords"]["type"]).__name__
    assert col_type == "ARRAY", f"Expected ARRAY, got {col_type}"


def test_alembic_downgrade_then_upgrade_0004():
    """Downgrade -1 then upgrade head succeeds without error."""
    from alembic import command

    cfg = _cfg()
    command.upgrade(cfg, "head")
    command.downgrade(cfg, "-1")
    command.upgrade(cfg, "head")
