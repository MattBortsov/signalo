"""DEL-01: instant delivery dispatcher loop."""

import asyncio
import os
import socket
import uuid

import pytest
from aiogram.exceptions import TelegramAPIError, TelegramRetryAfter
from asyncpg.exceptions import InvalidCatalogNameError
from sqlalchemy.exc import DBAPIError
from sqlalchemy import delete, select

from bot.delivery.loop import (
    FAILED_STATUS,
    PENDING_STATUS,
    SENT_STATUS,
    TokenBucketLimiter,
    _fetch_pending,
    _run_one_cycle,
    run_delivery_loop,
)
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


def _fp() -> str:
    return uuid.uuid4().hex[:32]


class _FakeBot:
    def __init__(self, fail: bool = False, errors: list[Exception] | None = None):
        self.sent = []
        self.fail = fail
        self.errors = list(errors or [])

    async def send_message(self, chat_id, text):
        if self.errors:
            raise self.errors.pop(0)
        if self.fail:
            raise TelegramAPIError(method=None, message="boom")
        self.sent.append((chat_id, text))


class _SyntheticRetryAfter(TelegramRetryAfter):
    def __init__(self, retry_after: int):
        super().__init__(method=None, message="retry", retry_after=retry_after)


class _RetryFakeBot:
    def __init__(self, fail_count: int):
        self.fail_count = fail_count
        self.calls = 0
        self.sent = []

    async def send_message(self, chat_id, text):
        self.calls += 1
        if self.calls <= self.fail_count:
            raise TelegramRetryAfter(method=None, message="flood", retry_after=0)
        self.sent.append((chat_id, text))


@pytest.fixture(autouse=True)
def _reset_token_bucket():
    from bot.delivery.loop import _reset_token_bucket_for_tests  # noqa: PLC0415
    _reset_token_bucket_for_tests()
    yield
    _reset_token_bucket_for_tests()


@pytest.fixture(autouse=True)
async def _cleanup_delivery_fixture_rows(request):
    if request.node.name == "test_token_bucket_rejects_26th_event_within_one_second":
        return
    if not _testdb_reachable():
        return
    try:
        async with async_session_factory() as db:
            await db.execute(delete(DeliveryLog).where(DeliveryLog.user_id >= 400000))
            await db.execute(delete(DeliveryQueue).where(DeliveryQueue.user_id >= 400000))
            await db.execute(delete(User).where(User.telegram_user_id >= 400000))
            await db.commit()
    except (InvalidCatalogNameError, DBAPIError):
        pytest.skip("Test database does not exist; start db_test profile first")


async def _seed_graph():
    async with async_session_factory() as db:
        src = Source(username=f"testch{uuid.uuid4().hex[:8]}", title="t")
        db.add(src)
        await db.flush()
        raw = RawMessage(source_id=src.id, telegram_message_id=101, text="job post")
        db.add(raw)
        await db.flush()
        vac = Vacancy(raw_message_id=raw.id, source_id=src.id, fingerprint=_fp(), raw_text="job post")
        db.add(vac)
        user = User(telegram_user_id=400000 + int(uuid.uuid4().hex[:4], 16))
        db.add(user)
        await db.commit()
        await db.refresh(user)
        await db.refresh(vac)
        return {"user_id": user.id, "tg_id": user.telegram_user_id, "vacancy_id": vac.id}


@pytestmark_db
@pytest.mark.asyncio
async def test_fetch_pending_returns_only_pending_status():
    ids = await _seed_graph()
    async with async_session_factory() as db:
        db.add(
            DeliveryQueue(
                user_id=ids["user_id"],
                vacancy_id=ids["vacancy_id"],
                matched_criteria=["x"],
                status=PENDING_STATUS,
            )
        )
        await db.commit()
    async with async_session_factory() as db:
        items = await _fetch_pending(db, batch_size=10)
    assert len(items) == 1
    assert items[0].status == PENDING_STATUS


@pytestmark_db
@pytest.mark.asyncio
async def test_loop_marks_sent_and_inserts_delivery_log():
    ids = await _seed_graph()
    async with async_session_factory() as db:
        db.add(
            DeliveryQueue(
                user_id=ids["user_id"],
                vacancy_id=ids["vacancy_id"],
                matched_criteria=["python"],
                status=PENDING_STATUS,
            )
        )
        await db.commit()
    bot = _FakeBot()
    await _run_one_cycle(bot)
    assert len(bot.sent) == 1
    chat_id, text = bot.sent[0]
    assert chat_id == ids["tg_id"]
    assert "🔗 Источник: t.me/" in text
    assert "✅ Совпало: python" in text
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
        log_row = (
            await db.execute(
                select(DeliveryLog).where(
                    DeliveryLog.user_id == ids["user_id"],
                    DeliveryLog.vacancy_id == ids["vacancy_id"],
                )
            )
        ).scalar_one_or_none()
        assert log_row is not None


def test_token_bucket_rejects_26th_event_within_one_second():
    limiter = TokenBucketLimiter(max_events=25)
    allowed = [limiter.allow_now() for _ in range(26)]
    assert all(allowed[:25]) is True
    assert allowed[25] is False


@pytestmark_db
@pytest.mark.asyncio
async def test_loop_marks_failed_on_send_error():
    ids = await _seed_graph()
    async with async_session_factory() as db:
        db.add(
            DeliveryQueue(
                user_id=ids["user_id"],
                vacancy_id=ids["vacancy_id"],
                matched_criteria=["x"],
                status=PENDING_STATUS,
            )
        )
        await db.commit()
    await _run_one_cycle(_FakeBot(fail=True))
    async with async_session_factory() as db:
        item = (
            await db.execute(
                select(DeliveryQueue).where(
                    DeliveryQueue.user_id == ids["user_id"],
                    DeliveryQueue.vacancy_id == ids["vacancy_id"],
                )
            )
        ).scalar_one()
        assert item.status == FAILED_STATUS
        log_row = (
            await db.execute(
                select(DeliveryLog).where(
                    DeliveryLog.user_id == ids["user_id"],
                    DeliveryLog.vacancy_id == ids["vacancy_id"],
                )
            )
        ).scalar_one_or_none()
        assert log_row is None


@pytestmark_db
@pytest.mark.asyncio
async def test_429_retry_eventually_delivers_without_duplication(monkeypatch):
    ids = await _seed_graph()
    async with async_session_factory() as db:
        db.add(
            DeliveryQueue(
                user_id=ids["user_id"],
                vacancy_id=ids["vacancy_id"],
                matched_criteria=["python"],
                status=PENDING_STATUS,
            )
        )
        await db.commit()
    async def _sleep_stub(_seconds):
        return None
    monkeypatch.setattr("bot.delivery.loop.asyncio.sleep", _sleep_stub)
    bot = _FakeBot(errors=[_SyntheticRetryAfter(retry_after=1)])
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
        assert item.retry_count == 1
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
async def test_idempotency_skips_existing_delivery_log_row():
    ids = await _seed_graph()
    async with async_session_factory() as db:
        db.add(DeliveryLog(user_id=ids["user_id"], vacancy_id=ids["vacancy_id"]))
        db.add(
            DeliveryQueue(
                user_id=ids["user_id"],
                vacancy_id=ids["vacancy_id"],
                matched_criteria=["python"],
                status=PENDING_STATUS,
            )
        )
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


@pytestmark_db
@pytest.mark.asyncio
async def test_429_retry(monkeypatch):
    async def _sleep_stub(_seconds):
        return None
    monkeypatch.setattr("bot.delivery.loop.asyncio.sleep", _sleep_stub)
    ids = await _seed_graph()
    async with async_session_factory() as db:
        db.add(DeliveryQueue(
            user_id=ids["user_id"], vacancy_id=ids["vacancy_id"],
            matched_criteria=["x"], status=PENDING_STATUS,
        ))
        await db.commit()
    bot = _RetryFakeBot(fail_count=1)
    await _run_one_cycle(bot)
    assert bot.calls == 2
    assert len(bot.sent) == 1
    async with async_session_factory() as db:
        item = (await db.execute(
            select(DeliveryQueue).where(
                DeliveryQueue.user_id == ids["user_id"],
                DeliveryQueue.vacancy_id == ids["vacancy_id"],
            )
        )).scalar_one()
        assert item.status == SENT_STATUS
        assert item.retry_count == 1
        log_row = (await db.execute(
            select(DeliveryLog).where(
                DeliveryLog.user_id == ids["user_id"],
                DeliveryLog.vacancy_id == ids["vacancy_id"],
            )
        )).scalar_one_or_none()
        assert log_row is not None


@pytestmark_db
@pytest.mark.asyncio
async def test_max_retries_marks_failed(monkeypatch):
    async def _sleep_stub(_seconds):
        return None
    monkeypatch.setattr("bot.delivery.loop.asyncio.sleep", _sleep_stub)
    ids = await _seed_graph()
    async with async_session_factory() as db:
        db.add(DeliveryQueue(
            user_id=ids["user_id"], vacancy_id=ids["vacancy_id"],
            matched_criteria=["x"], status=PENDING_STATUS,
        ))
        await db.commit()
    settings = get_settings()
    bot = _RetryFakeBot(fail_count=settings.max_delivery_retries + 5)
    await _run_one_cycle(bot)
    assert bot.calls == settings.max_delivery_retries + 1  # max_retry_attempts+1 loop
    assert bot.sent == []
    async with async_session_factory() as db:
        item = (await db.execute(
            select(DeliveryQueue).where(
                DeliveryQueue.user_id == ids["user_id"],
                DeliveryQueue.vacancy_id == ids["vacancy_id"],
            )
        )).scalar_one()
        assert item.status == FAILED_STATUS
        log_row = (await db.execute(
            select(DeliveryLog).where(
                DeliveryLog.user_id == ids["user_id"],
                DeliveryLog.vacancy_id == ids["vacancy_id"],
            )
        )).scalar_one_or_none()
        assert log_row is None


@pytest.mark.asyncio
async def test_loop_never_raises_on_cycle_exception():
    from bot.delivery import loop as loop_mod

    call_count = {"n": 0}

    async def boom_cycle(bot):
        call_count["n"] += 1
        if call_count["n"] == 1:
            raise RuntimeError("synthetic failure")

    monkeypatch = pytest.MonkeyPatch()
    monkeypatch.setattr(loop_mod, "_run_one_cycle", boom_cycle)
    settings = get_settings()
    monkeypatch.setattr(settings, "delivery_loop_interval_sec", 0)
    task = asyncio.create_task(run_delivery_loop(bot=None))
    await asyncio.sleep(0.05)
    task.cancel()
    with pytest.raises(asyncio.CancelledError):
        await task
    monkeypatch.undo()
    assert call_count["n"] >= 2
