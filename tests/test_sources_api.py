"""API contract tests for /api/sources (Phase 1 SRC-01, SRC-02, SRC-04)."""
import os
import socket
import uuid

import pytest
from fastapi import HTTPException

from backend.deps import require_admin
from backend.schemas.sources import SourceCreate
from backend.routers import sources as sources_router_mod


# ---------------------------------------------------------------------------
# Foundation / unit tests (Task 1)
# ---------------------------------------------------------------------------

@pytest.mark.asyncio
async def test_require_admin_missing_header():
    with pytest.raises(HTTPException) as exc:
        await require_admin(x_admin_id=None)
    assert exc.value.status_code == 401
    assert "missing" in exc.value.detail.lower()


@pytest.mark.asyncio
async def test_require_admin_invalid_header():
    with pytest.raises(HTTPException) as exc:
        await require_admin(x_admin_id="abc")
    assert exc.value.status_code == 401
    assert "invalid" in exc.value.detail.lower()


@pytest.mark.asyncio
async def test_require_admin_not_in_list():
    # conftest sets ADMIN_USER_IDS=111,222; lru_cache may cache. Force-clear.
    from shared.config import get_settings
    get_settings.cache_clear()
    with pytest.raises(HTTPException) as exc:
        await require_admin(x_admin_id="999")
    assert exc.value.status_code == 403


@pytest.mark.asyncio
async def test_require_admin_authorized():
    from shared.config import get_settings
    get_settings.cache_clear()
    result = await require_admin(x_admin_id="111")
    assert result == 111


def test_source_create_rejects_empty_username():
    from pydantic import ValidationError
    with pytest.raises(ValidationError):
        SourceCreate(username="")


def test_source_create_accepts_username_only():
    s = SourceCreate(username="@foo")
    assert s.username == "@foo"
    assert s.title is None


def test_router_prefix_and_tag():
    assert sources_router_mod.router.prefix == "/api/sources"
    assert "sources" in sources_router_mod.router.tags


# ---------------------------------------------------------------------------
# Integration tests (Task 2) — skipped when test DB is unreachable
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
    reason="Test DB unreachable — start `docker compose --profile test up -d db_test`",
)


@pytest.fixture(autouse=True)
async def _ensure_schema():
    if not _testdb_reachable():
        return
    import asyncio
    from alembic.config import Config
    from alembic import command
    cfg = Config("backend/alembic.ini")
    cfg.set_main_option("script_location", "backend/alembic")
    await asyncio.to_thread(command.upgrade, cfg, "head")


def _admin_headers(admin_id: int = 111) -> dict:
    return {"X-Admin-Id": str(admin_id)}


def _unique_username() -> str:
    return f"@test_{uuid.uuid4().hex[:8]}"


@pytestmark_db
@pytest.mark.asyncio
async def test_post_create_source_happy_path(app_client):
    from shared.config import get_settings
    get_settings.cache_clear()
    body = {"username": _unique_username(), "title": "Test Channel"}
    r = await app_client.post("/api/sources", json=body, headers=_admin_headers())
    assert r.status_code == 201, r.text
    env = r.json()
    assert env["error"] is None
    assert env["data"]["username"] == body["username"]
    assert env["data"]["is_active"] is True
    assert "id" in env["data"]


@pytestmark_db
@pytest.mark.asyncio
async def test_post_create_source_missing_admin(app_client):
    r = await app_client.post("/api/sources", json={"username": _unique_username()})
    assert r.status_code == 401
    assert r.json()["error"] == "missing admin credentials"
    assert r.json()["data"] is None


@pytestmark_db
@pytest.mark.asyncio
async def test_post_create_source_not_authorized(app_client):
    from shared.config import get_settings
    get_settings.cache_clear()
    r = await app_client.post(
        "/api/sources",
        json={"username": _unique_username()},
        headers=_admin_headers(admin_id=999),
    )
    assert r.status_code == 403
    assert r.json()["error"] == "not authorized"


@pytestmark_db
@pytest.mark.asyncio
async def test_post_create_source_duplicate(app_client):
    from shared.config import get_settings
    get_settings.cache_clear()
    u = _unique_username()
    r1 = await app_client.post("/api/sources", json={"username": u}, headers=_admin_headers())
    assert r1.status_code == 201
    r2 = await app_client.post("/api/sources", json={"username": u}, headers=_admin_headers())
    assert r2.status_code == 409
    assert "already exists" in r2.json()["error"]


@pytestmark_db
@pytest.mark.asyncio
async def test_get_list_sources(app_client):
    from shared.config import get_settings
    get_settings.cache_clear()
    u1, u2 = _unique_username(), _unique_username()
    await app_client.post("/api/sources", json={"username": u1}, headers=_admin_headers())
    await app_client.post("/api/sources", json={"username": u2}, headers=_admin_headers())
    r = await app_client.get("/api/sources", headers=_admin_headers())
    assert r.status_code == 200
    usernames = {s["username"] for s in r.json()["data"]}
    assert u1 in usernames and u2 in usernames


@pytestmark_db
@pytest.mark.asyncio
async def test_patch_deactivate(app_client):
    from shared.config import get_settings
    get_settings.cache_clear()
    u = _unique_username()
    r1 = await app_client.post("/api/sources", json={"username": u}, headers=_admin_headers())
    sid = r1.json()["data"]["id"]
    r2 = await app_client.patch(f"/api/sources/{sid}", json={"is_active": False}, headers=_admin_headers())
    assert r2.status_code == 200
    assert r2.json()["data"]["is_active"] is False


@pytestmark_db
@pytest.mark.asyncio
async def test_patch_unknown_id(app_client):
    from shared.config import get_settings
    get_settings.cache_clear()
    r = await app_client.patch("/api/sources/9999999", json={"is_active": False}, headers=_admin_headers())
    assert r.status_code == 404
    assert r.json()["error"] == "source not found"


@pytestmark_db
@pytest.mark.asyncio
async def test_delete_source(app_client):
    from shared.config import get_settings
    get_settings.cache_clear()
    u = _unique_username()
    r1 = await app_client.post("/api/sources", json={"username": u}, headers=_admin_headers())
    sid = r1.json()["data"]["id"]
    r2 = await app_client.delete(f"/api/sources/{sid}", headers=_admin_headers())
    assert r2.status_code == 200
    assert r2.json()["data"]["deleted"] is True
    r3 = await app_client.get("/api/sources", headers=_admin_headers())
    assert all(s["id"] != sid for s in r3.json()["data"])


@pytestmark_db
@pytest.mark.asyncio
async def test_delete_unknown_id(app_client):
    from shared.config import get_settings
    get_settings.cache_clear()
    r = await app_client.delete("/api/sources/9999999", headers=_admin_headers())
    assert r.status_code == 404
