"""Integration tests for Phase 3 matching job (MAT-01..MAT-04)."""
from __future__ import annotations

import asyncio
import os
import socket
import uuid

import pytest
from sqlalchemy import delete, select

from backend.matching.job import run_matching_cycle
from shared.database import async_session_factory
from shared.models import DeliveryLog, DeliveryQueue, OpportunityCategory, Subscription, User, Vacancy, VacancyStatus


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


@pytest.fixture(autouse=True)
async def _cleanup_matching_fixture_rows():
    if not _testdb_reachable():
        yield
        return

    async def _cleanup() -> None:
        user_ids_subquery = (
            select(User.id)
            .where(User.telegram_user_id >= 300000)
            .where(User.telegram_user_id < 301000)
        )
        async with async_session_factory() as db:
            await db.execute(delete(DeliveryLog).where(DeliveryLog.user_id.in_(user_ids_subquery)))
            await db.execute(delete(DeliveryQueue).where(DeliveryQueue.user_id.in_(user_ids_subquery)))
            await db.execute(delete(Subscription).where(Subscription.user_id.in_(user_ids_subquery)))
            await db.execute(
                delete(User)
                .where(User.telegram_user_id >= 300000)
                .where(User.telegram_user_id < 301000)
            )
            await db.commit()

    await _cleanup()
    yield
    await _cleanup()


def _fp() -> str:
    return uuid.uuid4().hex[:32]


async def _seed_user_and_subscription(
    tg_id: int,
    *,
    include_keywords: list[str] | None = None,
    exclude_keywords: list[str] | None = None,
    work_formats: list[str] | None = None,
    seniority_levels: list[str] | None = None,
    salary_min_usd: int | None = None,
    salary_min_rub: int | None = None,
    categories: list[str] | None = None,
    is_active: bool = True,
) -> User:
    async with async_session_factory() as db:
        user = User(telegram_user_id=tg_id)
        db.add(user)
        await db.flush()
        db.add(
            Subscription(
                user_id=user.id,
                is_active=is_active,
                categories=categories or [],
                include_keywords=include_keywords or [],
                exclude_keywords=exclude_keywords or [],
                skills=[],
                locations=[],
                work_formats=work_formats or [],
                seniority_levels=seniority_levels or [],
                salary_min_usd=salary_min_usd,
                salary_min_rub=salary_min_rub,
            )
        )
        await db.commit()
        return user


async def _seed_vacancy(
    *,
    title: str = "Python backend engineer",
    raw_text: str = "FastAPI and SQLAlchemy",
    work_format: str | None = None,
    seniority: str | None = None,
    salary_min: int | None = None,
    currency: str | None = None,
    opportunity_category: str = OpportunityCategory.job.value,
    status: VacancyStatus = VacancyStatus.new,
) -> Vacancy:
    async with async_session_factory() as db:
        vacancy = Vacancy(
            fingerprint=_fp(),
            title=title,
            raw_text=raw_text,
            work_format=work_format,
            seniority=seniority,
            salary_min=salary_min,
            currency=currency,
            opportunity_category=opportunity_category,
            status=status,
        )
        db.add(vacancy)
        await db.commit()
        await db.refresh(vacancy)
        return vacancy


@pytestmark_db
@pytest.mark.asyncio
async def test_matching_applies_hard_filters_exclude_workformat_seniority_salary():
    user = await _seed_user_and_subscription(
        300001,
        include_keywords=["python"],
        exclude_keywords=["php"],
        work_formats=["remote"],
        seniority_levels=["senior"],
        salary_min_usd=3000,
    )
    await _seed_vacancy(
        title="Senior Python developer",
        raw_text="Remote role with python stack",
        work_format="remote",
        seniority="senior",
        salary_min=2500,
        currency="USD",
    )
    await _seed_vacancy(
        title="Senior PHP developer",
        raw_text="Remote role php stack",
        work_format="remote",
        seniority="senior",
        salary_min=5000,
        currency="USD",
    )

    async with async_session_factory() as db:
        await run_matching_cycle(db)
        rows = await db.execute(select(DeliveryQueue).where(DeliveryQueue.user_id == user.id))
        queue = rows.scalars().all()
    assert len(queue) == 0


@pytestmark_db
@pytest.mark.asyncio
async def test_matching_does_not_reject_when_salary_missing():
    user = await _seed_user_and_subscription(300002, include_keywords=["python"], salary_min_usd=5000)
    vacancy = await _seed_vacancy(
        title="Python engineer",
        raw_text="python async role",
        salary_min=None,
        currency=None,
    )
    async with async_session_factory() as db:
        await run_matching_cycle(db)
        rows = await db.execute(
            select(DeliveryQueue)
            .where(DeliveryQueue.user_id == user.id)
            .where(DeliveryQueue.vacancy_id == vacancy.id)
        )
        queue_row = rows.scalar_one_or_none()
    assert queue_row is not None


@pytestmark_db
@pytest.mark.asyncio
async def test_matching_is_idempotent_for_queue():
    user = await _seed_user_and_subscription(300003, include_keywords=["python"])
    vacancy = await _seed_vacancy(title="Python role", raw_text="python backend")
    async with async_session_factory() as db:
        await run_matching_cycle(db)
        await run_matching_cycle(db)
        rows = await db.execute(
            select(DeliveryQueue)
            .where(DeliveryQueue.user_id == user.id)
            .where(DeliveryQueue.vacancy_id == vacancy.id)
        )
        queue = rows.scalars().all()
    assert len(queue) == 1


@pytestmark_db
@pytest.mark.asyncio
async def test_matching_skips_when_delivery_log_exists():
    user = await _seed_user_and_subscription(300004, include_keywords=["python"])
    vacancy = await _seed_vacancy(title="Python role", raw_text="python backend")

    async with async_session_factory() as db:
        persisted_user = await db.get(User, user.id)
        db.add(DeliveryLog(user_id=persisted_user.id, vacancy_id=vacancy.id))
        await db.commit()
        await run_matching_cycle(db)
        rows = await db.execute(
            select(DeliveryQueue).where(
                DeliveryQueue.user_id == persisted_user.id,
                DeliveryQueue.vacancy_id == vacancy.id,
            )
        )
        queue_row = rows.scalar_one_or_none()
    assert queue_row is None


@pytestmark_db
@pytest.mark.asyncio
async def test_matching_supports_blogger_opportunities_category():
    user = await _seed_user_and_subscription(
        300005,
        categories=[OpportunityCategory.blogger_opportunities.value],
    )
    vacancy = await _seed_vacancy(
        title="Influencer partnership manager",
        raw_text="Ищем блогеров для коллабораций",
        opportunity_category=OpportunityCategory.blogger_opportunities.value,
    )
    async with async_session_factory() as db:
        await run_matching_cycle(db)
        rows = await db.execute(
            select(DeliveryQueue)
            .where(DeliveryQueue.user_id == user.id)
            .where(DeliveryQueue.vacancy_id == vacancy.id)
        )
        queue_row = rows.scalar_one_or_none()
    assert queue_row is not None


@pytestmark_db
@pytest.mark.asyncio
async def test_empty_subscription_never_matches():
    user = await _seed_user_and_subscription(300006)
    vacancy = await _seed_vacancy(title="Generic role", raw_text="just a role")
    async with async_session_factory() as db:
        await run_matching_cycle(db)
        rows = await db.execute(
            select(DeliveryQueue)
            .where(DeliveryQueue.user_id == user.id)
            .where(DeliveryQueue.vacancy_id == vacancy.id)
        )
        queue_row = rows.scalar_one_or_none()
    assert queue_row is None


@pytestmark_db
@pytest.mark.asyncio
async def test_paused_subscription_does_not_match():
    user = await _seed_user_and_subscription(
        300007,
        include_keywords=["python"],
        is_active=False,
    )
    vacancy = await _seed_vacancy(title="Python role", raw_text="python backend")
    async with async_session_factory() as db:
        await run_matching_cycle(db)
        rows = await db.execute(
            select(DeliveryQueue)
            .where(DeliveryQueue.user_id == user.id)
            .where(DeliveryQueue.vacancy_id == vacancy.id)
        )
        queue_row = rows.scalar_one_or_none()
    assert queue_row is None


@pytestmark_db
@pytest.mark.asyncio
async def test_matching_transitions_vacancy_status_to_active():
    await _seed_user_and_subscription(300010, include_keywords=["python"])
    vacancy = await _seed_vacancy(
        title="Python backend engineer",
        raw_text="python FastAPI",
        status=VacancyStatus.new,
    )
    async with async_session_factory() as db:
        await run_matching_cycle(db)
        refreshed = await db.get(Vacancy, vacancy.id)
        assert refreshed.status == VacancyStatus.active


@pytestmark_db
@pytest.mark.asyncio
async def test_matching_transitions_status_even_when_no_subscriptions_match():
    # Vacancy with an exclude_keyword that filters it out — no match, but status must still flip.
    await _seed_user_and_subscription(300011, include_keywords=["python"], exclude_keywords=["php"])
    vacancy = await _seed_vacancy(
        title="PHP developer",
        raw_text="php laravel",
        status=VacancyStatus.new,
    )
    async with async_session_factory() as db:
        await run_matching_cycle(db)
        refreshed = await db.get(Vacancy, vacancy.id)
        assert refreshed.status == VacancyStatus.active


@pytestmark_db
@pytest.mark.asyncio
async def test_matching_does_not_reprocess_active_vacancies():
    await _seed_user_and_subscription(300012, include_keywords=["python"])
    _vac_new = await _seed_vacancy(
        title="Python new role",
        raw_text="python async",
        status=VacancyStatus.new,
    )
    _vac_active = await _seed_vacancy(
        title="Python active role",
        raw_text="python sync",
        status=VacancyStatus.active,
    )
    async with async_session_factory() as db:
        result = await run_matching_cycle(db)
    assert result.processed_vacancies == 1
