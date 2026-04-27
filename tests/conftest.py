"""Shared fixtures for the Phase 0 test suite.

Uses environment variable injection (no real DB needed for unit tests).
Integration tests that need Postgres should use the docker-compose `test`
profile DB (ports 5433) and import this conftest.
"""
import os
import pytest

# Set sane defaults BEFORE any shared.* import so get_settings() doesn't fail
os.environ.setdefault("DATABASE_URL", "postgresql+asyncpg://postgres:changeme@localhost:5432/tgmonitor_test")
os.environ.setdefault("REDIS_URL", "redis://localhost:6379/1")
os.environ.setdefault("TELEGRAM_BOT_TOKEN", "test-token")
os.environ.setdefault("ADMIN_USER_IDS", "111,222")
os.environ.setdefault("ENV", "development")
os.environ.setdefault("LOG_LEVEL", "INFO")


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
