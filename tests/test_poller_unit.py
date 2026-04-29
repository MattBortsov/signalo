"""Unit tests for backend/ingestion/* — fully mocked Telethon."""
from __future__ import annotations

from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from shared.config import get_settings


@pytest.fixture(autouse=True)
def _reset_settings_cache():
    get_settings.cache_clear()
    yield
    get_settings.cache_clear()


def test_build_client_raises_without_credentials(monkeypatch):
    monkeypatch.setenv("TELEGRAM_API_ID", "0")
    monkeypatch.setenv("TELEGRAM_API_HASH", "")
    monkeypatch.setenv("TELEGRAM_SESSION_STRING", "")
    get_settings.cache_clear()
    from backend.ingestion.telethon_client import _build_client
    with pytest.raises(RuntimeError, match="TELEGRAM_API_ID"):
        _build_client()


def test_build_client_raises_without_session(monkeypatch):
    monkeypatch.setenv("TELEGRAM_API_ID", "12345")
    monkeypatch.setenv("TELEGRAM_API_HASH", "abc")
    monkeypatch.setenv("TELEGRAM_SESSION_STRING", "")
    get_settings.cache_clear()
    from backend.ingestion.telethon_client import _build_client
    with pytest.raises(RuntimeError, match="TELEGRAM_SESSION_STRING"):
        _build_client()


def test_build_client_uses_flood_sleep_threshold_zero(monkeypatch):
    monkeypatch.setenv("TELEGRAM_API_ID", "12345")
    monkeypatch.setenv("TELEGRAM_API_HASH", "abc")
    # Use a syntactically valid (empty) StringSession that Telethon accepts
    monkeypatch.setenv("TELEGRAM_SESSION_STRING", "1Aaaaa")  # any non-empty
    monkeypatch.setenv("FLOOD_SLEEP_THRESHOLD", "0")
    get_settings.cache_clear()
    with patch("backend.ingestion.telethon_client.TelegramClient") as MockClient:
        from backend.ingestion.telethon_client import _build_client
        _build_client()
        assert MockClient.called
        kwargs = MockClient.call_args.kwargs
        assert kwargs["flood_sleep_threshold"] == 0
        assert kwargs["api_id"] == 12345
        assert kwargs["api_hash"] == "abc"


@pytest.mark.asyncio
async def test_build_telethon_client_connects_and_disconnects(monkeypatch):
    monkeypatch.setenv("TELEGRAM_API_ID", "12345")
    monkeypatch.setenv("TELEGRAM_API_HASH", "abc")
    monkeypatch.setenv("TELEGRAM_SESSION_STRING", "1Aaaaa")
    get_settings.cache_clear()
    mock_client = MagicMock()
    mock_client.connect = AsyncMock()
    mock_client.disconnect = AsyncMock()
    mock_me = MagicMock(id=42)
    mock_client.get_me = AsyncMock(return_value=mock_me)
    with patch("backend.ingestion.telethon_client.TelegramClient", return_value=mock_client):
        from backend.ingestion.telethon_client import build_telethon_client
        async with build_telethon_client() as c:
            assert c is mock_client
        assert mock_client.connect.await_count == 1
        assert mock_client.disconnect.await_count == 1


@pytest.mark.asyncio
async def test_build_telethon_client_raises_if_not_authorized(monkeypatch):
    monkeypatch.setenv("TELEGRAM_API_ID", "12345")
    monkeypatch.setenv("TELEGRAM_API_HASH", "abc")
    monkeypatch.setenv("TELEGRAM_SESSION_STRING", "1Aaaaa")
    get_settings.cache_clear()
    mock_client = MagicMock()
    mock_client.connect = AsyncMock()
    mock_client.disconnect = AsyncMock()
    mock_client.get_me = AsyncMock(return_value=None)
    with patch("backend.ingestion.telethon_client.TelegramClient", return_value=mock_client):
        from backend.ingestion.telethon_client import build_telethon_client
        with pytest.raises(RuntimeError, match="not authorized"):
            async with build_telethon_client():
                pass
        # disconnect must still fire even on error
        assert mock_client.disconnect.await_count == 1
