import asyncio
import os
import sys
from logging.config import fileConfig

from alembic import context
from alembic.ddl import impl as _alembic_ddl_impl
from sqlalchemy import Column, MetaData, PrimaryKeyConstraint, String, Table
from sqlalchemy.ext.asyncio import create_async_engine


def _version_table_impl_wide(
    self,
    *,
    version_table: str,
    version_table_schema,
    version_table_pk: bool,
    **kw,
) -> Table:
    """Override Alembic's default VARCHAR(32) version column to VARCHAR(64).

    Alembic hardcodes String(32) for alembic_version.version_num, which is
    too short for descriptive revision IDs like '0003_vacancies_classification_status'
    (37 chars). This patch widens the column to VARCHAR(64).
    """
    vt = Table(
        version_table,
        MetaData(),
        Column("version_num", String(64), nullable=False),
        schema=version_table_schema,
    )
    if version_table_pk:
        vt.append_constraint(
            PrimaryKeyConstraint("version_num", name=f"{version_table}_pkc")
        )
    return vt


_alembic_ddl_impl.DefaultImpl.version_table_impl = _version_table_impl_wide

# Make sure /app (project root) is on sys.path so `shared.*` resolves
# In container PYTHONPATH=/app handles this; locally we walk up from backend/alembic/env.py
_here = os.path.dirname(os.path.abspath(__file__))
_project_root = os.path.abspath(os.path.join(_here, "..", ".."))
if _project_root not in sys.path:
    sys.path.insert(0, _project_root)

from shared.config import get_settings  # noqa: E402
from shared.models import Base  # noqa: E402  — registers all models with Base.metadata

config = context.config
settings = get_settings()

# Override the placeholder in alembic.ini with the real DSN at runtime
config.set_main_option("sqlalchemy.url", settings.database_url)

if config.config_file_name is not None:
    fileConfig(config.config_file_name)

target_metadata = Base.metadata


def run_migrations_offline() -> None:
    context.configure(
        url=settings.database_url,
        target_metadata=target_metadata,
        literal_binds=True,
        dialect_opts={"paramstyle": "named"},
    )
    with context.begin_transaction():
        context.run_migrations()


def do_run_migrations(connection) -> None:
    context.configure(connection=connection, target_metadata=target_metadata)
    with context.begin_transaction():
        context.run_migrations()


async def run_async_migrations() -> None:
    engine = create_async_engine(settings.database_url)
    async with engine.begin() as conn:
        await conn.run_sync(do_run_migrations)
    await engine.dispose()


def run_migrations_online() -> None:
    asyncio.run(run_async_migrations())


if context.is_offline_mode():
    run_migrations_offline()
else:
    run_migrations_online()
