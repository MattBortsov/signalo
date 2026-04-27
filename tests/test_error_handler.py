import pytest
from fastapi import HTTPException


@pytest.mark.asyncio
async def test_health_endpoint(app_client):
    r = await app_client.get("/health")
    assert r.status_code == 200
    assert r.json() == {"data": {"status": "ok"}, "error": None}


@pytest.mark.asyncio
async def test_http_exception_envelope(app_client):
    from backend.main import app

    @app.get("/__test_404")
    async def _raise():
        raise HTTPException(status_code=404, detail="not found")

    r = await app_client.get("/__test_404")
    assert r.status_code == 404
    assert r.json() == {"data": None, "error": "not found"}


@pytest.mark.asyncio
async def test_unhandled_exception_returns_500_envelope(app_client):
    from backend.main import app

    @app.get("/__test_boom")
    async def _boom():
        raise RuntimeError("boom")

    r = await app_client.get("/__test_boom")
    assert r.status_code == 500
    body = r.json()
    assert body["data"] is None
    assert body["error"] == "Internal server error"


@pytest.mark.asyncio
async def test_correlation_id_in_response_header(app_client):
    r = await app_client.get("/health")
    assert "x-correlation-id" in r.headers or "X-Correlation-ID" in r.headers
