import pytest


@pytest.mark.asyncio
async def test_health_returns_envelope(app_client):
    r = await app_client.get("/health")
    assert r.status_code == 200
    body = r.json()
    assert body["data"]["status"] == "ok"
    assert body["error"] is None
