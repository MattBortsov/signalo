"""DEL-02: digest delivery loop."""
import os
import socket
import uuid
from datetime import datetime, timezone

import pytest
from asyncpg.exceptions import InvalidCatalogNameError
from sqlalchemy.exc import DBAPIError
from sqlalchemy import delete, select

from bot.delivery.loop import (
    PENDING_STATUS,
    SENT_STATUS,
    _run_digest_cycle,
    _schedule_matches_now,
)
from shared.database import async_session_factory
from shared.models import (
    DeliveryLog,
    DeliveryQueue,
    RawMessage,
    Source,
    User,
    Vacancy,
)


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
    reason="Test DB unreachable",
)


def _fp() -> str:
    return uuid.uuid4().hex[:32]


class _DigestFakeBot:
    def __init__(self):
        self.sent: list[tuple[int, str]] = []

    async def send_message(self, chat_id, text):
        self.sent.append((chat_id, text))


@pytest.fixture()
async def _cleanup():
    if not _testdb_reachable():
        pytest.skip("Test DB unreachable")
        return
    try:
        async with async_session_factory() as db:
            await db.execute(delete(DeliveryLog).where(DeliveryLog.user_id >= 500000))
            await db.execute(delete(DeliveryQueue).where(DeliveryQueue.user_id >= 500000))
            await db.execute(delete(User).where(User.telegram_user_id >= 500000))
            await db.commit()
    except (InvalidCatalogNameError, DBAPIError):
        pytest.skip("Test database does not exist; start db_test profile first")


async def _seed_user_with_items(*, mode: str, schedule: str, n_items: int) -> dict:
    async with async_session_factory() as db:
        src = Source(username=f"dch{uuid.uuid4().hex[:8]}", title="t")
        db.add(src)
        await db.flush()
        user = User(
            telegram_user_id=500000 + int(uuid.uuid4().hex[:4], 16),
            delivery_mode=mode,
            digest_schedule=schedule,
        )
        db.add(user)
        await db.flush()
        vacancy_ids: list[int] = []
        for i in range(n_items):
            raw = RawMessage(source_id=src.id, telegram_message_id=200 + i, text="post")
            db.add(raw)
            await db.flush()
            vac = Vacancy(
                raw_message_id=raw.id, source_id=src.id,
                fingerprint=_fp(), raw_text="post",
                title=f"Job {i}", work_format="remote",
            )
            db.add(vac)
            await db.flush()
            db.add(DeliveryQueue(
                user_id=user.id, vacancy_id=vac.id,
                matched_criteria=["python"], status=PENDING_STATUS,
            ))
            vacancy_ids.append(vac.id)
        await db.commit()
        return {"user_id": user.id, "tg_id": user.telegram_user_id, "vacancy_ids": vacancy_ids}


def test_schedule_matches_now_hits_and_misses():
    t = datetime(2026, 1, 1, 9, 0, tzinfo=timezone.utc)
    assert _schedule_matches_now("09:00,21:00", now=t) is True
    assert _schedule_matches_now("09:00,21:00", now=datetime(2026, 1, 1, 9, 1, tzinfo=timezone.utc)) is False
    assert _schedule_matches_now("", now=t) is False
    assert _schedule_matches_now("  09:00 , 21:00 ", now=t) is True


@pytestmark_db
@pytest.mark.asyncio
async def test_digest_groups_pending_per_user(_cleanup, monkeypatch):
    from bot.delivery import loop as loop_mod  # noqa: PLC0415
    monkeypatch.setattr(loop_mod, "_schedule_matches_now", lambda *a, **k: True)
    u1 = await _seed_user_with_items(mode="digest", schedule="09:00", n_items=2)
    u2 = await _seed_user_with_items(mode="digest", schedule="09:00", n_items=2)
    bot = _DigestFakeBot()
    await _run_digest_cycle(bot)
    assert len(bot.sent) == 2
    tg_ids = {chat for chat, _ in bot.sent}
    assert tg_ids == {u1["tg_id"], u2["tg_id"]}
    for _, text in bot.sent:
        assert text.count("•") == 2
    async with async_session_factory() as db:
        sent_count = (await db.execute(
            select(DeliveryQueue).where(
                DeliveryQueue.user_id.in_([u1["user_id"], u2["user_id"]]),
                DeliveryQueue.status == SENT_STATUS,
            )
        )).scalars().all()
        assert len(sent_count) == 4
        log_rows = (await db.execute(
            select(DeliveryLog).where(
                DeliveryLog.user_id.in_([u1["user_id"], u2["user_id"]])
            )
        )).scalars().all()
        assert len(log_rows) == 4


@pytestmark_db
@pytest.mark.asyncio
async def test_digest_skips_instant_mode_users(_cleanup, monkeypatch):
    from bot.delivery import loop as loop_mod  # noqa: PLC0415
    monkeypatch.setattr(loop_mod, "_schedule_matches_now", lambda *a, **k: True)
    instant = await _seed_user_with_items(mode="instant", schedule="09:00", n_items=1)
    digest = await _seed_user_with_items(mode="digest", schedule="09:00", n_items=1)
    bot = _DigestFakeBot()
    await _run_digest_cycle(bot)
    assert len(bot.sent) == 1
    assert bot.sent[0][0] == digest["tg_id"]
    async with async_session_factory() as db:
        instant_item = (await db.execute(
            select(DeliveryQueue).where(DeliveryQueue.user_id == instant["user_id"])
        )).scalar_one()
        assert instant_item.status == PENDING_STATUS
        instant_logs = (await db.execute(
            select(DeliveryLog).where(DeliveryLog.user_id == instant["user_id"])
        )).scalars().all()
        assert instant_logs == []


@pytestmark_db
@pytest.mark.asyncio
async def test_digest_idempotency_skips_already_logged(_cleanup, monkeypatch):
    from bot.delivery import loop as loop_mod  # noqa: PLC0415
    monkeypatch.setattr(loop_mod, "_schedule_matches_now", lambda *a, **k: True)
    u = await _seed_user_with_items(mode="digest", schedule="09:00", n_items=2)
    async with async_session_factory() as db:
        db.add(DeliveryLog(user_id=u["user_id"], vacancy_id=u["vacancy_ids"][0]))
        await db.commit()
    bot = _DigestFakeBot()
    await _run_digest_cycle(bot)
    assert len(bot.sent) == 1
    assert bot.sent[0][1].count("•") == 1
    async with async_session_factory() as db:
        logs = (await db.execute(
            select(DeliveryLog).where(DeliveryLog.user_id == u["user_id"])
        )).scalars().all()
        assert len(logs) == 2


@pytestmark_db
@pytest.mark.asyncio
async def test_digest_skips_when_schedule_does_not_match(_cleanup, monkeypatch):
    from bot.delivery import loop as loop_mod  # noqa: PLC0415
    monkeypatch.setattr(loop_mod, "_schedule_matches_now", lambda *a, **k: False)
    u = await _seed_user_with_items(mode="digest", schedule="03:00", n_items=1)
    bot = _DigestFakeBot()
    await _run_digest_cycle(bot)
    assert bot.sent == []
    async with async_session_factory() as db:
        item = (await db.execute(
            select(DeliveryQueue).where(DeliveryQueue.user_id == u["user_id"])
        )).scalar_one()
        assert item.status == PENDING_STATUS
