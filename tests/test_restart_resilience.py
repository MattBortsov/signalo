"""Phase 6 restart-resilience tests."""

from __future__ import annotations

import os
import socket
import uuid

import pytest
from apscheduler.jobstores.memory import MemoryJobStore
from sqlalchemy import delete, select

from bot.delivery.loop import PENDING_STATUS, SENT_STATUS, _run_one_cycle
from shared.config import get_settings
from shared.database import async_session_factory
from shared.models import DeliveryLog, DeliveryQueue, RawMessage, Source, User, Vacancy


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


class _FakeBot:
    def __init__(self) -> None:
        self.sent: list[tuple[int, str]] = []

    async def send_message(self, chat_id, text):
        self.sent.append((chat_id, text))


async def _noop_notify(_message: str) -> None:
    return None


@pytest.fixture(autouse=True)
async def _cleanup_restart_rows():
    if not _testdb_reachable():
        return
    async with async_session_factory() as db:
        await db.execute(delete(DeliveryLog))
        await db.execute(delete(DeliveryQueue))
        await db.execute(delete(User).where(User.telegram_user_id >= 700000))
        await db.execute(delete(Vacancy).where(Vacancy.fingerprint.like("restart%")))
        await db.execute(delete(RawMessage).where(RawMessage.telegram_message_id >= 700000))
        await db.execute(delete(Source).where(Source.username.like("restart%")))
        await db.commit()


async def _seed_pending_delivery() -> dict[str, int]:
    async with async_session_factory() as db:
        source = Source(username=f"restart{uuid.uuid4().hex[:8]}", title="restart")
        db.add(source)
        await db.flush()
        raw = RawMessage(
            source_id=source.id,
            telegram_message_id=700000 + int(uuid.uuid4().hex[:4], 16),
            text="python vacancy",
        )
        db.add(raw)
        await db.flush()
        vacancy = Vacancy(
            raw_message_id=raw.id,
            source_id=source.id,
            fingerprint="restart" + uuid.uuid4().hex[:25],
            raw_text="python vacancy",
        )
        db.add(vacancy)
        user = User(telegram_user_id=700000 + int(uuid.uuid4().hex[:4], 16))
        db.add(user)
        await db.flush()
        db.add(
            DeliveryQueue(
                user_id=user.id,
                vacancy_id=vacancy.id,
                matched_criteria=["python"],
                status=PENDING_STATUS,
            )
        )
        await db.commit()
        return {"user_id": user.id, "vacancy_id": vacancy.id, "tg_id": user.telegram_user_id}


@pytestmark_db
@pytest.mark.asyncio
async def test_pending_delivery_survives_scheduler_recreation_and_sends_once():
    from bot.main import build_bot_scheduler

    ids = await _seed_pending_delivery()
    scheduler = build_bot_scheduler(_FakeBot(), operator_notifier=None)
    del scheduler

    bot = _FakeBot()
    await _run_one_cycle(bot)
    assert len(bot.sent) == 1

    async with async_session_factory() as db:
        item = (
            await db.execute(
                select(DeliveryQueue).where(
                    DeliveryQueue.user_id == ids["user_id"],
                    DeliveryQueue.vacancy_id == ids["vacancy_id"],
                )
            )
        ).scalar_one()
        assert item.status == SENT_STATUS
        logs = (
            await db.execute(
                select(DeliveryLog).where(
                    DeliveryLog.user_id == ids["user_id"],
                    DeliveryLog.vacancy_id == ids["vacancy_id"],
                )
            )
        ).scalars().all()
        assert len(logs) == 1

    second_bot = _FakeBot()
    await _run_one_cycle(second_bot)
    assert second_bot.sent == []
    async with async_session_factory() as db:
        logs = (
            await db.execute(
                select(DeliveryLog).where(
                    DeliveryLog.user_id == ids["user_id"],
                    DeliveryLog.vacancy_id == ids["vacancy_id"],
                )
            )
        ).scalars().all()
        assert len(logs) == 1


@pytestmark_db
@pytest.mark.asyncio
async def test_existing_delivery_log_blocks_redelivery_after_restart():
    ids = await _seed_pending_delivery()
    async with async_session_factory() as db:
        db.add(DeliveryLog(user_id=ids["user_id"], vacancy_id=ids["vacancy_id"]))
        await db.commit()

    bot = _FakeBot()
    await _run_one_cycle(bot)
    assert bot.sent == []

    async with async_session_factory() as db:
        item = (
            await db.execute(
                select(DeliveryQueue).where(
                    DeliveryQueue.user_id == ids["user_id"],
                    DeliveryQueue.vacancy_id == ids["vacancy_id"],
                )
            )
        ).scalar_one()
        assert item.status == SENT_STATUS


async def test_scheduler_uses_memory_job_store_only(monkeypatch):
    from fastapi import FastAPI
    from backend import scheduler as backend_scheduler
    from backend.classification import scheduler as classification_scheduler
    from bot.main import start_bot_scheduler

    monkeypatch.setenv("TELEGRAM_SESSION_STRING", "session")
    monkeypatch.setenv("TELEGRAM_API_ID", "123")
    monkeypatch.setenv("TELEGRAM_API_HASH", "hash")
    monkeypatch.setenv("GEMINI_API_KEY", "fake-key")
    get_settings.cache_clear()
    monkeypatch.setattr(classification_scheduler, "build_genai_client", lambda: object())

    backend = await backend_scheduler.start_backend_scheduler(FastAPI(), operator_notifier=_noop_notify)
    bot = start_bot_scheduler(_FakeBot(), operator_notifier=None)
    try:
        assert set(backend._jobstores) == {"default"}
        assert set(bot._jobstores) == {"default"}
        assert isinstance(backend._jobstores["default"], MemoryJobStore)
        assert isinstance(bot._jobstores["default"], MemoryJobStore)
    finally:
        backend.shutdown(wait=False)
        bot.shutdown(wait=False)
