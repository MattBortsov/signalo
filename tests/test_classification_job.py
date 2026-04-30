"""Integration tests for classification job (CLS-01..CLS-04, VAC-01..VAC-03).

All tests use the real test DB (NullPool engine patched in conftest.py).
Gemini calls are mocked at the backend.classification.job module boundary.
"""
from __future__ import annotations

import asyncio
import os
import socket
import uuid
from unittest.mock import AsyncMock, patch

import pytest
from sqlalchemy import delete, func, select

from shared.database import async_session_factory
from shared.models import ClassificationStatus, RawMessage, Source, Vacancy, VacancyStatus


# ---------------------------------------------------------------------------
# Test DB availability guard
# ---------------------------------------------------------------------------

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


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

async def _clean_db():
    """Remove all Vacancy and RawMessage and Source rows before each test."""
    async with async_session_factory() as s:
        await s.execute(delete(Vacancy))
        await s.execute(delete(RawMessage))
        await s.execute(delete(Source))
        await s.commit()


async def _make_source(username: str | None = None) -> int:
    uname = username or f"@src_{uuid.uuid4().hex[:8]}"
    async with async_session_factory() as s:
        src = Source(username=uname, is_active=True)
        s.add(src)
        await s.commit()
        await s.refresh(src)
        return src.id


async def _make_raw_message(source_id: int, text: str | None = "We're hiring!") -> int:
    async with async_session_factory() as s:
        rm = RawMessage(
            source_id=source_id,
            telegram_message_id=uuid.uuid4().int % 10**9,
            text=text,
        )
        s.add(rm)
        await s.commit()
        await s.refresh(rm)
        return rm.id


def _fake_extraction(
    company: str = "Acme",
    title: str = "Senior Python Dev",
    confidence_score: float = 0.9,
    contact: str | None = "hr@acme.com",
):
    from backend.classification.extraction import VacancyExtraction
    return VacancyExtraction(
        title=title,
        company=company,
        seniority="senior",
        work_format="remote",
        location="Moscow",
        salary_min=150000,
        salary_max=200000,
        currency="USD",
        skills=["Python", "FastAPI"],
        contact=contact,
        apply_url=None,
        confidence_score=confidence_score,
    )


# ---------------------------------------------------------------------------
# Tests
# ---------------------------------------------------------------------------

@pytestmark_db
@pytest.mark.asyncio
async def test_classify_message_no_text_marks_classified():
    """RawMessage with text=None → not_vacancy, status=classified, no vacancy."""
    await _clean_db()
    src_id = await _make_source()
    rm_id = await _make_raw_message(src_id, text=None)

    from backend.classification.job import classify_message
    async with async_session_factory() as db:
        result = await classify_message(rm_id, db)

    assert result.action == "not_vacancy"

    async with async_session_factory() as db:
        rm = await db.get(RawMessage, rm_id)
        assert rm.classification_status == ClassificationStatus.classified
        count = (await db.execute(select(func.count()).select_from(Vacancy))).scalar()
        assert count == 0


@pytestmark_db
@pytest.mark.asyncio
async def test_classify_message_obvious_non_vacancy():
    """Plain non-job text → not_vacancy."""
    await _clean_db()
    src_id = await _make_source()
    rm_id = await _make_raw_message(src_id, text="cute cat picture, enjoy your day!")

    from backend.classification.job import classify_message
    async with async_session_factory() as db:
        result = await classify_message(rm_id, db)

    assert result.action == "not_vacancy"


@pytestmark_db
@pytest.mark.asyncio
async def test_classify_message_ambiguous_creates_vacancy():
    """Hiring text + mocked Gemini (confidence=0.9) → vacancy_created, status=new, fingerprint set."""
    await _clean_db()
    src_id = await _make_source()
    rm_id = await _make_raw_message(src_id, text="We're hiring senior python dev at Acme, remote, 200k USD")

    extraction = _fake_extraction()

    from backend.classification.job import classify_message
    with patch("backend.classification.job.extract_vacancy", new=AsyncMock(return_value=extraction)):
        async with async_session_factory() as db:
            result = await classify_message(rm_id, db)

    assert result.action == "vacancy_created"
    assert result.vacancy_id is not None
    assert result.confidence_score == 0.9

    async with async_session_factory() as db:
        vac = await db.get(Vacancy, result.vacancy_id)
        assert vac is not None
        assert vac.status == VacancyStatus.new
        assert vac.fingerprint
        assert vac.title == "Senior Python Dev"
        assert vac.company == "Acme"
        rm = await db.get(RawMessage, rm_id)
        assert rm.classification_status == ClassificationStatus.classified


@pytestmark_db
@pytest.mark.asyncio
async def test_classify_message_low_confidence_stored_rejected():
    """Gemini confidence=0.2 (below 0.5 threshold) → low_confidence_stored, vacancy.status=rejected."""
    await _clean_db()
    src_id = await _make_source()
    rm_id = await _make_raw_message(src_id, text="We're hiring senior python dev at Acme, remote, 200k USD")

    extraction = _fake_extraction(confidence_score=0.2)

    from backend.classification.job import classify_message
    with patch("backend.classification.job.extract_vacancy", new=AsyncMock(return_value=extraction)):
        async with async_session_factory() as db:
            result = await classify_message(rm_id, db)

    assert result.action == "low_confidence_stored"
    assert result.vacancy_id is not None

    async with async_session_factory() as db:
        vac = await db.get(Vacancy, result.vacancy_id)
        assert vac.status == VacancyStatus.rejected
        # CLS-04: nullable fields preserved even at low confidence
        assert vac.title == "Senior Python Dev"
        assert vac.company == "Acme"


@pytestmark_db
@pytest.mark.asyncio
async def test_classify_message_gemini_error_leaves_pending():
    """GeminiExtractionError → action=gemini_error_pending, status stays pending, no vacancy row."""
    await _clean_db()
    src_id = await _make_source()
    rm_id = await _make_raw_message(src_id, text="We're hiring senior python dev at Acme, remote, 200k USD")

    from backend.classification.extraction import GeminiExtractionError
    from backend.classification.job import classify_message
    with patch(
        "backend.classification.job.extract_vacancy",
        new=AsyncMock(side_effect=GeminiExtractionError("timeout")),
    ):
        async with async_session_factory() as db:
            result = await classify_message(rm_id, db)

    assert result.action == "gemini_error_pending"
    assert result.error is not None

    async with async_session_factory() as db:
        rm = await db.get(RawMessage, rm_id)
        assert rm.classification_status == ClassificationStatus.pending
        count = (await db.execute(select(func.count()).select_from(Vacancy))).scalar()
        assert count == 0


@pytestmark_db
@pytest.mark.asyncio
async def test_classify_message_cross_channel_duplicate():
    """Same vacancy from two sources → first wins; second is duplicate_skipped; total Vacancy count=1."""
    await _clean_db()
    src_a_id = await _make_source()
    src_b_id = await _make_source()
    job_text = "We're hiring senior python dev at Acme, remote, 200k USD"
    rm_a_id = await _make_raw_message(src_a_id, text=job_text)
    rm_b_id = await _make_raw_message(src_b_id, text=job_text)

    extraction = _fake_extraction()

    from backend.classification.job import classify_message
    with patch("backend.classification.job.extract_vacancy", new=AsyncMock(return_value=extraction)):
        async with async_session_factory() as db:
            result_a = await classify_message(rm_a_id, db)
        async with async_session_factory() as db:
            result_b = await classify_message(rm_b_id, db)

    assert result_a.action == "vacancy_created"
    assert result_b.action == "duplicate_skipped"
    assert result_b.vacancy_id == result_a.vacancy_id

    async with async_session_factory() as db:
        count = (await db.execute(select(func.count()).select_from(Vacancy))).scalar()
        assert count == 1


@pytestmark_db
@pytest.mark.asyncio
async def test_classify_message_idempotent():
    """Calling classify_message twice on same raw_message → second call returns already_classified."""
    await _clean_db()
    src_id = await _make_source()
    rm_id = await _make_raw_message(src_id, text="We're hiring senior python dev at Acme, remote, 200k USD")

    extraction = _fake_extraction()

    from backend.classification.job import classify_message
    with patch("backend.classification.job.extract_vacancy", new=AsyncMock(return_value=extraction)):
        async with async_session_factory() as db:
            r1 = await classify_message(rm_id, db)
        async with async_session_factory() as db:
            r2 = await classify_message(rm_id, db)

    assert r1.action == "vacancy_created"
    assert r2.action == "already_classified"

    async with async_session_factory() as db:
        count = (await db.execute(select(func.count()).select_from(Vacancy))).scalar()
        assert count == 1


@pytestmark_db
@pytest.mark.asyncio
async def test_run_classification_cycle_processes_batch():
    """Seed 3 pending raw_messages; run_classification_cycle returns 3 results."""
    await _clean_db()
    src_id = await _make_source()
    ids = [
        await _make_raw_message(src_id, text="cute cat picture"),
        await _make_raw_message(src_id, text="another cat photo"),
        await _make_raw_message(src_id, text="meow meow meow"),
    ]

    from backend.classification.job import run_classification_cycle
    async with async_session_factory() as db:
        results = await run_classification_cycle(db)

    assert len(results) == 3
    assert all(r.action == "not_vacancy" for r in results)
