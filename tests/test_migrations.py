"""Tests for INF-02: Alembic migrations run automatically on startup.

Run against the docker-compose `test` profile DB (db_test on port 15433 by default).
Skips automatically if the test DB is unreachable.
"""
import os
import socket
import pytest

from alembic.config import Config
from alembic import command


def _testdb_reachable() -> bool:
    """Check whether the configured DATABASE_URL host:port accepts TCP connections."""
    url = os.environ.get("DATABASE_URL", "")
    # Crude parse: postgresql+asyncpg://user:pass@host:port/db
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


pytestmark = pytest.mark.skipif(
    not _testdb_reachable(),
    reason="Test DB unreachable — start `docker compose --profile test up -d db_test` first",
)


def _cfg() -> Config:
    cfg = Config("backend/alembic.ini")
    cfg.set_main_option("script_location", "backend/alembic")
    return cfg


def test_alembic_upgrade_head_runs_clean():
    """Phase 0 has no migrations yet, so upgrade head is a no-op — must not raise."""
    cfg = _cfg()
    command.upgrade(cfg, "head")  # idempotent


def test_alembic_upgrade_head_idempotent():
    cfg = _cfg()
    command.upgrade(cfg, "head")
    command.upgrade(cfg, "head")  # second run must also succeed
