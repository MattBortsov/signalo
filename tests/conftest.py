"""Shared fixtures for the Phase 0 test suite.

Uses environment variable injection (no real DB needed for unit tests).
Integration tests that need Postgres should use the docker-compose `test`
profile DB (port 15433 by default) and import this conftest.
"""
import os
import pytest
import pytest_asyncio

# Set sane defaults BEFORE any shared.* import so get_settings() doesn't fail
os.environ.setdefault("DATABASE_URL", "postgresql+asyncpg://postgres:changeme@localhost:15433/tgmonitor_test")
os.environ.setdefault("REDIS_URL", "redis://localhost:6379/1")
os.environ.setdefault("TELEGRAM_BOT_TOKEN", "test-token")
os.environ.setdefault("ADMIN_USER_IDS", "111,222")
os.environ.setdefault("ENV", "development")
os.environ.setdefault("LOG_LEVEL", "INFO")

# Patch shared.database to use NullPool BEFORE any import of shared.database so
# asyncpg connections are never held in a pool between tests. Without NullPool,
# each async test function gets its own event loop (pytest-asyncio default) but
# the module-level engine's connection pool retains connections from previous
# loops, causing "Task got Future attached to a different loop" errors.
from sqlalchemy.pool import NullPool  # noqa: E402
import shared.database as _db_module  # noqa: E402
from sqlalchemy.ext.asyncio import create_async_engine, async_sessionmaker, AsyncSession  # noqa: E402
from shared.config import get_settings as _get_settings  # noqa: E402
from aiogram.fsm.context import FSMContext  # noqa: E402
from aiogram.fsm.storage.base import StorageKey  # noqa: E402
from aiogram.fsm.storage.memory import MemoryStorage  # noqa: E402
_settings = _get_settings()
_db_module.engine = create_async_engine(
    _settings.database_url, echo=False, poolclass=NullPool
)
_db_module.async_session_factory = async_sessionmaker(
    _db_module.engine, expire_on_commit=False, class_=AsyncSession
)


@pytest.fixture
def settings_factory():
    """Build a fresh Settings (bypasses lru_cache)."""
    from shared.config import Settings
    def _make(**overrides):
        env_backup = {}
        for k, v in overrides.items():
            env_key = k.upper()
            env_backup[env_key] = os.environ.get(env_key)
            os.environ[env_key] = str(v)
        try:
            return Settings()
        finally:
            for k, original in env_backup.items():
                if original is None:
                    os.environ.pop(k, None)
                else:
                    os.environ[k] = original
    return _make


@pytest.fixture
async def app_client():
    """ASGI client against backend.main.app — no live DB, no live HTTP."""
    import httpx
    from backend.main import app
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
        yield client


@pytest_asyncio.fixture
async def fsm_storage():
    storage = MemoryStorage()
    yield storage
    await storage.close()


@pytest_asyncio.fixture
async def fsm_context(fsm_storage):
    key = StorageKey(bot_id=1, chat_id=1, user_id=1)
    return FSMContext(storage=fsm_storage, key=key)
