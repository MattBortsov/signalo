"""Integration tests for the polling scheduler + lifespan wiring."""
from __future__ import annotations

import asyncio
import os
import socket
import uuid
from contextlib import asynccontextmanager
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, patch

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


# ---------- Scheduler unit-ish tests (no live Telegram) ----------

@pytest.mark.asyncio
async def test_start_polling_task_returns_none_without_session(monkeypatch):
    from fastapi import FastAPI
    from shared.config import get_settings
    monkeypatch.setenv("TELEGRAM_SESSION_STRING", "")
    get_settings.cache_clear()
    from backend.ingestion.scheduler import start_polling_task
    app = FastAPI()
    task = await start_polling_task(app)
    assert task is None
    assert app.state.polling_task is None


@pytest.mark.asyncio
async def test_start_polling_task_returns_task_with_credentials(monkeypatch):
    from fastapi import FastAPI
    from shared.config import get_settings
    monkeypatch.setenv("TELEGRAM_API_ID", "12345")
    monkeypatch.setenv("TELEGRAM_API_HASH", "abc")
    monkeypatch.setenv("TELEGRAM_SESSION_STRING", "1Aaaaa")
    get_settings.cache_clear()
    from backend.ingestion.scheduler import start_polling_task
    app = FastAPI()
    task = await start_polling_task(app)
    try:
        assert task is not None
        assert not task.done()
    finally:
        task.cancel()
        try:
            await task
        except asyncio.CancelledError:
            pass


@pytestmark_db
@pytest.mark.asyncio
async def test_run_one_cycle_skips_flood_waited_and_inactive(monkeypatch):
    """Insert 3 sources in DB; only the one that is active and not flood-waited should be polled."""
    from sqlalchemy import delete
    from shared.database import async_session_factory
    from shared.models import Source

    # Clean slate
    async with async_session_factory() as s:
        await s.execute(delete(Source))
        await s.commit()

    future = datetime.now(timezone.utc) + timedelta(hours=1)
    async with async_session_factory() as s:
        s.add(Source(username=f"@a_{uuid.uuid4().hex[:6]}", is_active=True))    # should poll
        s.add(Source(username=f"@b_{uuid.uuid4().hex[:6]}", is_active=False))   # skip (inactive)
        s.add(Source(username=f"@c_{uuid.uuid4().hex[:6]}", is_active=True, flood_wait_until=future))  # skip (flood)
        await s.commit()

    called_with: list[int] = []

    async def fake_poll_source(source, client, db, backfill_limit=None):
        called_with.append(source.id)
        from backend.ingestion.poller import JobRunResult
        return JobRunResult(
            job_run_id="x", source_id=source.id, channel_id=None,
            messages_fetched=0, duplicates_skipped=0, retry_count=0,
        )

    @asynccontextmanager
    async def fake_client():
        yield MagicMock()

    with patch("backend.ingestion.scheduler.build_telethon_client", fake_client), \
         patch("backend.ingestion.scheduler.poll_source", fake_poll_source), \
         patch("backend.ingestion.scheduler.INTER_SOURCE_DELAY_SEC", 0):
        from backend.ingestion.scheduler import _run_one_cycle
        await _run_one_cycle()

    assert len(called_with) == 1, called_with


# ---------- Live-DB integration tests (ING-02, ING-03, ING-04) ----------

def _make_msg(msg_id: int, text: str = "hello"):
    return SimpleNamespace(
        id=msg_id, message=text, grouped_id=None,
        date=datetime.now(timezone.utc),
        to_dict=lambda: {"id": msg_id, "message": text},
    )


class _AsyncIter:
    def __init__(self, items):
        self._items = list(items)

    def __aiter__(self):
        return self

    async def __anext__(self):
        if not self._items:
            raise StopAsyncIteration
        return self._items.pop(0)


@pytestmark_db
@pytest.mark.asyncio
async def test_poll_source_idempotent_against_live_db(monkeypatch):
    """Quality gate: poll twice against same message range -> no duplicates."""
    from sqlalchemy import delete, select
    from shared.database import async_session_factory
    from shared.models import RawMessage, Source
    from backend.ingestion.poller import poll_source

    async with async_session_factory() as s:
        await s.execute(delete(RawMessage))
        await s.execute(delete(Source))
        await s.commit()
        src = Source(username=f"@idem_{uuid.uuid4().hex[:6]}", is_active=True,
                     channel_id=1234567890, access_hash=987654321)
        s.add(src)
        await s.commit()
        await s.refresh(src)
        src_id = src.id

    client = MagicMock()
    client.iter_messages = MagicMock(return_value=_AsyncIter([_make_msg(100), _make_msg(101), _make_msg(102)]))

    # First poll: 3 inserts
    async with async_session_factory() as session:
        src = await session.get(Source, src_id)
        r1 = await poll_source(src, client, session)
    assert r1.messages_fetched == 3
    assert r1.duplicates_skipped == 0

    # Second poll: same messages -> 0 inserts, 3 duplicates
    # (ING-02 advances last_message_id so iter_messages would be called with min_id=102;
    # our mock ignores min_id and returns the same messages — application-layer dedup catches them)
    client.iter_messages = MagicMock(return_value=_AsyncIter([_make_msg(100), _make_msg(101), _make_msg(102)]))
    async with async_session_factory() as session:
        src = await session.get(Source, src_id)
        r2 = await poll_source(src, client, session)
    assert r2.messages_fetched == 0
    assert r2.duplicates_skipped == 3

    # raw_messages count is 3, not 6
    async with async_session_factory() as session:
        count = (await session.execute(select(RawMessage).where(RawMessage.source_id == src_id))).scalars().all()
        assert len(count) == 3


@pytestmark_db
@pytest.mark.asyncio
async def test_poll_source_advances_last_message_id_in_db():
    from sqlalchemy import delete
    from shared.database import async_session_factory
    from shared.models import RawMessage, Source
    from backend.ingestion.poller import poll_source

    async with async_session_factory() as s:
        await s.execute(delete(RawMessage))
        await s.execute(delete(Source))
        await s.commit()
        src = Source(username=f"@adv_{uuid.uuid4().hex[:6]}", is_active=True,
                     channel_id=12345, access_hash=99, last_message_id=10)
        s.add(src)
        await s.commit()
        await s.refresh(src)
        src_id = src.id

    client = MagicMock()
    client.iter_messages = MagicMock(return_value=_AsyncIter([_make_msg(11), _make_msg(12), _make_msg(13)]))

    async with async_session_factory() as session:
        src = await session.get(Source, src_id)
        await poll_source(src, client, session)

    async with async_session_factory() as session:
        src = await session.get(Source, src_id)
        assert src.last_message_id == 13
        assert src.last_checked_at is not None


@pytestmark_db
@pytest.mark.asyncio
async def test_poll_source_persists_flood_wait_until():
    from sqlalchemy import delete
    from telethon.errors import FloodWaitError
    from shared.database import async_session_factory
    from shared.models import RawMessage, Source
    from backend.ingestion.poller import poll_source

    async with async_session_factory() as s:
        await s.execute(delete(RawMessage))
        await s.execute(delete(Source))
        await s.commit()
        src = Source(username=f"@fw_{uuid.uuid4().hex[:6]}", is_active=True,
                     channel_id=12345, access_hash=99)
        s.add(src)
        await s.commit()
        await s.refresh(src)
        src_id = src.id

    try:
        err = FloodWaitError(request=None)
    except TypeError:
        err = FloodWaitError.__new__(FloodWaitError)
    err.seconds = 60

    class _Raiser:
        def __aiter__(self):
            return self

        async def __anext__(self):
            raise err

    client = MagicMock()
    client.iter_messages = MagicMock(return_value=_Raiser())

    async with async_session_factory() as session:
        src = await session.get(Source, src_id)
        r = await poll_source(src, client, session)

    assert r.flood_wait_seconds == 60
    async with async_session_factory() as session:
        src = await session.get(Source, src_id)
        assert src.flood_wait_until is not None
        assert src.flood_wait_until > datetime.now(timezone.utc) + timedelta(seconds=55)
