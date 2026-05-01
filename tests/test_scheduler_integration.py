"""Phase 6 scheduler integration tests."""

from __future__ import annotations

import asyncio
import os
import socket
import uuid
from unittest.mock import AsyncMock, patch

import pytest
from sqlalchemy import delete, select

from shared.config import get_settings
from shared.database import async_session_factory
from shared.models import (
    DeliveryLog,
    DeliveryQueue,
    RawMessage,
    Source,
    Subscription,
    User,
    Vacancy,
)

PIPELINE_RAW_TEXT = "We're hiring senior python backend developer, remote"
PIPELINE_TITLE = "Senior Python Developer"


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


async def _noop_notify(_message: str) -> None:
    return None


async def test_backend_scheduler_registers_required_jobs(monkeypatch):
    from fastapi import FastAPI
    from backend import scheduler as backend_scheduler
    from backend.classification import scheduler as classification_scheduler

    monkeypatch.setenv("TELEGRAM_SESSION_STRING", "session")
    monkeypatch.setenv("TELEGRAM_API_ID", "123")
    monkeypatch.setenv("TELEGRAM_API_HASH", "hash")
    monkeypatch.setenv("GEMINI_API_KEY", "fake-key")
    get_settings.cache_clear()
    monkeypatch.setattr(classification_scheduler, "build_genai_client", lambda: object())

    app = FastAPI()
    scheduler = await backend_scheduler.start_backend_scheduler(app, operator_notifier=_noop_notify)
    try:
        job_ids = {job.id for job in scheduler.get_jobs()}
        assert {
            "backend.poller",
            "backend.classification",
            "backend.matching",
            "backend_job_health_summary",
        }.issubset(job_ids)
    finally:
        scheduler.shutdown(wait=False)


def test_bot_scheduler_registers_required_jobs():
    from bot.main import build_bot_scheduler

    scheduler = build_bot_scheduler(object(), operator_notifier=None)
    job_ids = {job.id for job in scheduler.get_jobs()}
    assert {
        "bot.instant_delivery",
        "bot.digest_delivery",
        "bot_job_health_summary",
    }.issubset(job_ids)


def _fp() -> str:
    return uuid.uuid4().hex[:32]


async def _clean_pipeline_rows() -> None:
    user_ids = select(User.id).where(User.telegram_user_id >= 600000)
    async with async_session_factory() as db:
        await db.execute(delete(DeliveryLog).where(DeliveryLog.user_id.in_(user_ids)))
        await db.execute(delete(DeliveryQueue).where(DeliveryQueue.user_id.in_(user_ids)))
        await db.execute(delete(Subscription).where(Subscription.user_id.in_(user_ids)))
        await db.execute(delete(User).where(User.telegram_user_id >= 600000))
        await db.execute(
            delete(Vacancy).where(
                (Vacancy.fingerprint.like("sched%"))
                | (Vacancy.raw_text == PIPELINE_RAW_TEXT)
                | (Vacancy.title == PIPELINE_TITLE)
            )
        )
        await db.execute(delete(RawMessage).where(RawMessage.telegram_message_id >= 600000))
        await db.execute(delete(Source).where(Source.username.like("@sched_%")))
        await db.commit()


@pytestmark_db
@pytest.mark.asyncio
async def test_full_pipeline_direct_cycles_seed_raw_to_delivery_queue():
    from backend.classification.extraction import VacancyExtraction
    from backend.classification.job import run_classification_cycle
    from backend.matching.job import run_matching_cycle

    await _clean_pipeline_rows()
    async with async_session_factory() as db:
        source = Source(username=f"@sched_{uuid.uuid4().hex[:8]}", is_active=True)
        db.add(source)
        await db.flush()
        raw = RawMessage(
            source_id=source.id,
            telegram_message_id=600000 + int(uuid.uuid4().hex[:4], 16),
            text=PIPELINE_RAW_TEXT,
        )
        db.add(raw)
        user = User(telegram_user_id=600000 + int(uuid.uuid4().hex[:4], 16))
        db.add(user)
        await db.flush()
        db.add(
            Subscription(
                user_id=user.id,
                include_keywords=["python"],
                skills=[],
                locations=[],
                work_formats=["remote"],
                seniority_levels=["senior"],
                exclude_keywords=[],
            )
        )
        await db.commit()

    extraction = VacancyExtraction(
        title=PIPELINE_TITLE,
        company="Acme",
        seniority="senior",
        work_format="remote",
        location="Remote",
        salary_min=None,
        salary_max=None,
        currency=None,
        skills=["python"],
        contact="hr@example.test",
        apply_url=None,
        confidence_score=0.95,
    )

    with patch("backend.classification.job.extract_vacancy", new=AsyncMock(return_value=extraction)):
        async with async_session_factory() as db:
            await run_classification_cycle(db, gemini_client=object())
        async with async_session_factory() as db:
            await run_matching_cycle(db)

    async with async_session_factory() as db:
        rows = await db.execute(
            select(DeliveryQueue)
            .join(User, User.id == DeliveryQueue.user_id)
            .where(User.telegram_user_id >= 600000)
            .where(DeliveryQueue.status == "pending")
        )
        queue_rows = rows.scalars().all()
    assert len(queue_rows) >= 1
