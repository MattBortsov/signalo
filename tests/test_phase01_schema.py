"""Phase 1 schema tests — Source + RawMessage ORM models, migration chain, and settings.

Most tests run without a live DB (ORM metadata introspection only).
Live-DB tests are guarded by _testdb_reachable() and skip if the test
DB is not running.
"""
import os
import socket

import pytest


# ---------------------------------------------------------------------------
# DB reachability helper (mirrors test_migrations.py pattern)
# ---------------------------------------------------------------------------

def _testdb_reachable() -> bool:
    """Return True if the DATABASE_URL host:port accepts TCP connections."""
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


# ---------------------------------------------------------------------------
# Model registration tests (no DB needed)
# ---------------------------------------------------------------------------

def test_source_model_registers_with_metadata():
    from shared.models import Source, Base  # noqa: F401
    assert "sources" in Base.metadata.tables


def test_raw_message_model_registers_with_metadata():
    from shared.models import RawMessage, Base  # noqa: F401
    assert "raw_messages" in Base.metadata.tables


# ---------------------------------------------------------------------------
# Column spec tests (no DB needed)
# ---------------------------------------------------------------------------

def test_source_columns_match_spec():
    from shared.models import Base
    from sqlalchemy import BigInteger, Boolean, String, Text
    from sqlalchemy import DateTime

    table = Base.metadata.tables["sources"]
    cols = table.columns

    # Primary key
    assert "id" in cols
    assert cols["id"].primary_key

    # channel_id: BigInteger, nullable, unique
    assert "channel_id" in cols
    assert isinstance(cols["channel_id"].type, BigInteger)
    assert cols["channel_id"].nullable is True

    # username: String(255), not null, unique
    assert "username" in cols
    assert isinstance(cols["username"].type, String)
    assert cols["username"].nullable is False

    # title: nullable
    assert "title" in cols
    assert cols["title"].nullable is True

    # is_active: Boolean, not null
    assert "is_active" in cols
    assert isinstance(cols["is_active"].type, Boolean)
    assert cols["is_active"].nullable is False

    # access_hash: BigInteger, nullable
    assert "access_hash" in cols
    assert isinstance(cols["access_hash"].type, BigInteger)
    assert cols["access_hash"].nullable is True

    # last_message_id: BigInteger, nullable
    assert "last_message_id" in cols
    assert isinstance(cols["last_message_id"].type, BigInteger)
    assert cols["last_message_id"].nullable is True

    # last_checked_at: DateTime tz, nullable
    assert "last_checked_at" in cols
    assert isinstance(cols["last_checked_at"].type, DateTime)
    assert cols["last_checked_at"].nullable is True

    # next_poll_at: DateTime tz, nullable
    assert "next_poll_at" in cols
    assert isinstance(cols["next_poll_at"].type, DateTime)
    assert cols["next_poll_at"].nullable is True

    # flood_wait_until: DateTime tz, nullable
    assert "flood_wait_until" in cols
    assert isinstance(cols["flood_wait_until"].type, DateTime)
    assert cols["flood_wait_until"].nullable is True

    # session_string: Text, nullable
    assert "session_string" in cols
    assert isinstance(cols["session_string"].type, Text)
    assert cols["session_string"].nullable is True

    # created_at / updated_at: DateTime tz, not null
    assert "created_at" in cols
    assert isinstance(cols["created_at"].type, DateTime)
    assert cols["created_at"].nullable is False

    assert "updated_at" in cols
    assert isinstance(cols["updated_at"].type, DateTime)
    assert cols["updated_at"].nullable is False


def test_raw_message_columns_match_spec():
    from shared.models import Base
    from sqlalchemy import BigInteger, Text, DateTime

    table = Base.metadata.tables["raw_messages"]
    cols = table.columns

    # Primary key
    assert "id" in cols
    assert cols["id"].primary_key

    # source_id: Integer FK, not null
    assert "source_id" in cols
    assert cols["source_id"].nullable is False

    # telegram_message_id: BigInteger, not null
    assert "telegram_message_id" in cols
    assert isinstance(cols["telegram_message_id"].type, BigInteger)
    assert cols["telegram_message_id"].nullable is False

    # text: Text, nullable
    assert "text" in cols
    assert isinstance(cols["text"].type, Text)
    assert cols["text"].nullable is True

    # raw_payload: nullable
    assert "raw_payload" in cols
    assert cols["raw_payload"].nullable is True

    # grouped_id: BigInteger, nullable
    assert "grouped_id" in cols
    assert isinstance(cols["grouped_id"].type, BigInteger)
    assert cols["grouped_id"].nullable is True

    # posted_at: DateTime tz, nullable
    assert "posted_at" in cols
    assert isinstance(cols["posted_at"].type, DateTime)
    assert cols["posted_at"].nullable is True

    # fetched_at: DateTime tz, not null
    assert "fetched_at" in cols
    assert isinstance(cols["fetched_at"].type, DateTime)
    assert cols["fetched_at"].nullable is False


def test_raw_message_unique_constraint_declared():
    from shared.models import RawMessage
    from sqlalchemy import UniqueConstraint

    table_args = RawMessage.__table_args__
    uc = None
    for arg in table_args:
        if isinstance(arg, UniqueConstraint):
            col_names = {c.name for c in arg.columns}
            if col_names == {"source_id", "telegram_message_id"}:
                uc = arg
                break
    assert uc is not None, "UniqueConstraint on (source_id, telegram_message_id) not found"
    assert uc.name == "uq_raw_messages_source_msg"


def test_source_has_raw_messages_relationship():
    from shared.models import Source
    assert hasattr(Source, "raw_messages"), "Source.raw_messages relationship missing"


def test_existing_source_channel_unchanged():
    from shared.models import SourceChannel, Base
    from sqlalchemy import BigInteger, Boolean, DateTime, String

    assert SourceChannel.__tablename__ == "source_channels"
    table = Base.metadata.tables["source_channels"]
    cols = table.columns

    # Key columns preserved
    assert "id" in cols
    assert "channel_id" in cols
    assert isinstance(cols["channel_id"].type, BigInteger)
    assert "username" in cols
    assert isinstance(cols["username"].type, String)
    assert "is_active" in cols
    assert isinstance(cols["is_active"].type, Boolean)
    assert "last_message_id" in cols
    assert "last_checked_at" in cols
    assert "created_at" in cols
    assert "updated_at" in cols


# ---------------------------------------------------------------------------
# Alembic migration tests (live DB required)
# ---------------------------------------------------------------------------

def _cfg():
    from alembic.config import Config
    cfg = Config("backend/alembic.ini")
    cfg.set_main_option("script_location", "backend/alembic")
    return cfg


@pytest.mark.skipif(not _testdb_reachable(), reason="Test DB unreachable — start `docker compose --profile test up -d db_test` first")
def test_alembic_upgrade_head_creates_phase1_tables():
    import asyncio
    from alembic import command
    from sqlalchemy.ext.asyncio import create_async_engine

    cfg = _cfg()
    command.upgrade(cfg, "head")

    async def _get_tables() -> set:
        from sqlalchemy import inspect as sa_inspect
        engine = create_async_engine(os.environ["DATABASE_URL"])
        async with engine.connect() as conn:
            names = await conn.run_sync(lambda sync_conn: set(sa_inspect(sync_conn).get_table_names()))
        await engine.dispose()
        return names

    names = asyncio.run(_get_tables())
    assert "sources" in names
    assert "raw_messages" in names
    assert "source_channels" in names  # Phase 0 table not removed


@pytest.mark.skipif(not _testdb_reachable(), reason="Test DB unreachable — start `docker compose --profile test up -d db_test` first")
def test_alembic_downgrade_then_upgrade_idempotent():
    from alembic import command

    cfg = _cfg()
    command.upgrade(cfg, "head")
    command.downgrade(cfg, "-1")
    command.upgrade(cfg, "head")


# ---------------------------------------------------------------------------
# Settings tests (no DB needed)
# ---------------------------------------------------------------------------

def test_settings_has_phase1_telegram_session_fields(settings_factory):
    s = settings_factory()
    assert hasattr(s, "telegram_session_name")
    assert hasattr(s, "telegram_session_string")
    assert s.telegram_session_name == "tgmonitor"
    assert s.telegram_session_string == ""


def test_settings_has_phase1_poller_fields(settings_factory):
    s = settings_factory()
    assert s.poller_interval_sec == 300
    assert s.poller_jitter_sec == 30
    assert s.poller_backfill_default == 50
    assert s.poller_max_concurrent == 1
    assert s.flood_sleep_threshold == 0


def test_settings_phase1_overrides_via_env(settings_factory):
    s = settings_factory(POLLER_INTERVAL_SEC="120", FLOOD_SLEEP_THRESHOLD="60", TELEGRAM_SESSION_STRING="abc")
    assert s.poller_interval_sec == 120
    assert s.flood_sleep_threshold == 60
    assert s.telegram_session_string == "abc"


def test_env_example_documents_phase1_vars():
    from pathlib import Path
    text = Path(".env.example").read_text()
    for key in [
        "TELEGRAM_SESSION_NAME",
        "TELEGRAM_SESSION_STRING",
        "POLLER_INTERVAL_SEC",
        "POLLER_JITTER_SEC",
        "POLLER_BACKFILL_DEFAULT",
        "POLLER_MAX_CONCURRENT",
        "FLOOD_SLEEP_THRESHOLD",
        "GEMINI_API_KEY",
        "GEMINI_MODEL",
    ]:
        assert key in text, f"Missing env var documentation: {key}"
