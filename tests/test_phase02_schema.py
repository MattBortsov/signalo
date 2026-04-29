"""Phase 2 schema tests — Vacancy model, classification_status on RawMessage, migration 0003.

Most tests run without a live DB (ORM metadata introspection only).
Live-DB tests are guarded by _testdb_reachable() and skip if the test
DB is not running.
"""
import os
import socket

import pytest


# ---------------------------------------------------------------------------
# DB reachability helper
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


# ---------------------------------------------------------------------------
# Model import tests (no DB needed)
# ---------------------------------------------------------------------------

def test_vacancy_model_imports():
    from shared.models import Vacancy, ClassificationStatus, VacancyStatus  # noqa: F401
    assert Vacancy.__tablename__ == "vacancies"


def test_classification_status_enum_values():
    from shared.models import ClassificationStatus
    assert set(ClassificationStatus) == {
        ClassificationStatus.pending,
        ClassificationStatus.classified,
        ClassificationStatus.skipped,
    }


def test_vacancy_status_enum_values():
    from shared.models import VacancyStatus
    assert set(VacancyStatus) == {
        VacancyStatus.new,
        VacancyStatus.active,
        VacancyStatus.archived,
        VacancyStatus.rejected,
    }


def test_raw_message_has_classification_status_column():
    from shared.models import Base
    table = Base.metadata.tables["raw_messages"]
    assert "classification_status" in table.columns


def test_vacancy_has_fingerprint_unique_constraint():
    from shared.models import Vacancy
    from sqlalchemy import UniqueConstraint

    table_args = Vacancy.__table_args__
    uc = None
    for arg in table_args:
        if isinstance(arg, UniqueConstraint):
            col_names = {c.name for c in arg.columns}
            if "fingerprint" in col_names:
                uc = arg
                break
    assert uc is not None, "UniqueConstraint on fingerprint not found"
    assert uc.name == "uq_vacancies_fingerprint"


def test_vacancy_columns_present_in_metadata():
    from shared.models import Base
    table = Base.metadata.tables["vacancies"]
    expected_cols = {
        "id", "raw_message_id", "source_id", "fingerprint", "status",
        "title", "company", "seniority", "work_format", "location",
        "salary_min", "salary_max", "currency", "skills", "contact",
        "apply_url", "confidence_score", "raw_text", "extracted_at",
        "created_at", "updated_at",
    }
    actual = set(table.columns.keys())
    assert expected_cols <= actual, f"Missing columns: {expected_cols - actual}"


# ---------------------------------------------------------------------------
# Live-DB tests (require test DB)
# ---------------------------------------------------------------------------

def _cfg():
    from alembic.config import Config
    cfg = Config("backend/alembic.ini")
    cfg.set_main_option("script_location", "backend/alembic")
    return cfg


@pytest.mark.skipif(not _testdb_reachable(), reason="Test DB unreachable — start `docker compose --profile test up -d db_test` first")
def test_vacancy_table_columns():
    """Assert vacancies table has all expected columns after migration upgrade head."""
    import asyncio
    from alembic import command
    from sqlalchemy.ext.asyncio import create_async_engine
    from sqlalchemy import inspect as sa_inspect

    cfg = _cfg()
    command.upgrade(cfg, "head")

    async def _get_columns() -> set:
        engine = create_async_engine(os.environ["DATABASE_URL"])
        async with engine.connect() as conn:
            cols = await conn.run_sync(
                lambda sync_conn: {c["name"] for c in sa_inspect(sync_conn).get_columns("vacancies")}
            )
        await engine.dispose()
        return cols

    cols = asyncio.run(_get_columns())
    expected = {
        "id", "raw_message_id", "source_id", "fingerprint", "status",
        "title", "company", "seniority", "work_format", "location",
        "salary_min", "salary_max", "currency", "skills", "contact",
        "apply_url", "confidence_score", "raw_text", "extracted_at",
        "created_at", "updated_at",
    }
    assert expected <= cols, f"Missing columns in vacancies: {expected - cols}"


@pytest.mark.skipif(not _testdb_reachable(), reason="Test DB unreachable — start `docker compose --profile test up -d db_test` first")
def test_classification_status_column():
    """Assert raw_messages.classification_status exists with default 'pending'."""
    import asyncio
    from alembic import command
    from sqlalchemy.ext.asyncio import create_async_engine
    from sqlalchemy import inspect as sa_inspect

    cfg = _cfg()
    command.upgrade(cfg, "head")

    async def _get_col():
        engine = create_async_engine(os.environ["DATABASE_URL"])
        async with engine.connect() as conn:
            cols = await conn.run_sync(
                lambda sync_conn: {c["name"]: c for c in sa_inspect(sync_conn).get_columns("raw_messages")}
            )
        await engine.dispose()
        return cols

    cols = asyncio.run(_get_col())
    assert "classification_status" in cols, "classification_status column missing from raw_messages"
    col = cols["classification_status"]
    default = str(col.get("default", "")).lower()
    assert "pending" in default, f"Expected default 'pending', got: {col.get('default')}"


@pytest.mark.skipif(not _testdb_reachable(), reason="Test DB unreachable — start `docker compose --profile test up -d db_test` first")
def test_fingerprint_unique():
    """Inserting two vacancies with same fingerprint raises IntegrityError."""
    import asyncio
    from alembic import command
    from sqlalchemy.ext.asyncio import create_async_engine, async_sessionmaker, AsyncSession
    from sqlalchemy.exc import IntegrityError
    from sqlalchemy.pool import NullPool

    cfg = _cfg()
    command.upgrade(cfg, "head")

    async def _run():
        from shared.models import Vacancy
        engine = create_async_engine(os.environ["DATABASE_URL"], poolclass=NullPool)
        session_factory = async_sessionmaker(engine, expire_on_commit=False, class_=AsyncSession)
        async with session_factory() as session:
            async with session.begin():
                session.add(Vacancy(fingerprint="abc123", raw_text="first vacancy"))
            async with session.begin():
                session.add(Vacancy(fingerprint="abc123", raw_text="duplicate fingerprint"))
                with pytest.raises(IntegrityError):
                    await session.flush()
        await engine.dispose()

    asyncio.run(_run())


@pytest.mark.skipif(not _testdb_reachable(), reason="Test DB unreachable — start `docker compose --profile test up -d db_test` first")
def test_alembic_downgrade_then_upgrade_idempotent_0003():
    from alembic import command

    cfg = _cfg()
    command.upgrade(cfg, "head")
    command.downgrade(cfg, "-1")
    command.upgrade(cfg, "head")
