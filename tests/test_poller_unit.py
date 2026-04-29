"""Unit tests for backend/ingestion/* — fully mocked Telethon."""
from __future__ import annotations

from datetime import datetime, timezone
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
import structlog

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
    monkeypatch.setenv("TELEGRAM_SESSION_STRING", "1Aaaaa")  # any non-empty
    monkeypatch.setenv("FLOOD_SLEEP_THRESHOLD", "0")
    get_settings.cache_clear()
    mock_session = MagicMock()
    patch_client = patch("backend.ingestion.telethon_client.TelegramClient")
    patch_session = patch(
        "backend.ingestion.telethon_client.StringSession",
        return_value=mock_session,
    )
    with patch_client as MockClient, patch_session as MockSession:
        from backend.ingestion.telethon_client import _build_client
        _build_client()
        assert MockClient.called
        kwargs = MockClient.call_args.kwargs
        assert kwargs["flood_sleep_threshold"] == 0
        assert kwargs["api_id"] == 12345
        assert kwargs["api_hash"] == "abc"
        MockSession.assert_called_once_with("1Aaaaa")


@pytest.mark.asyncio
async def test_build_telethon_client_connects_and_disconnects():
    mock_client = MagicMock()
    mock_client.connect = AsyncMock()
    mock_client.disconnect = AsyncMock()
    mock_me = MagicMock(id=42)
    mock_client.get_me = AsyncMock(return_value=mock_me)
    patch_build = patch(
        "backend.ingestion.telethon_client._build_client",
        return_value=mock_client,
    )
    with patch_build:
        from backend.ingestion.telethon_client import build_telethon_client
        async with build_telethon_client() as c:
            assert c is mock_client
        assert mock_client.connect.await_count == 1
        assert mock_client.disconnect.await_count == 1


@pytest.mark.asyncio
async def test_build_telethon_client_raises_if_not_authorized():
    mock_client = MagicMock()
    mock_client.connect = AsyncMock()
    mock_client.disconnect = AsyncMock()
    mock_client.get_me = AsyncMock(return_value=None)
    patch_build = patch(
        "backend.ingestion.telethon_client._build_client",
        return_value=mock_client,
    )
    with patch_build:
        from backend.ingestion.telethon_client import build_telethon_client
        with pytest.raises(RuntimeError, match="not authorized"):
            async with build_telethon_client():
                pass
        # disconnect must still fire even on error
        assert mock_client.disconnect.await_count == 1


# ---------------------------------------------------------------------------
# Poller helpers
# ---------------------------------------------------------------------------

def _make_msg(
    msg_id: int,
    text: str = "hello",
    grouped_id: int | None = None,
    date=None,
) -> SimpleNamespace:
    return SimpleNamespace(
        id=msg_id,
        message=text,
        grouped_id=grouped_id,
        date=date or datetime.now(timezone.utc),
        to_dict=lambda: {"id": msg_id, "message": text},
    )


class _AsyncIter:
    def __init__(self, items):
        self._items = list(items)

    def __aiter__(self):
        return self

    async def __anext__(self):
        if not self._items:
            raise StopAsyncIteration
        return self._items.pop(0)


class _RaisingAsyncIter:
    """Async iterator whose first __anext__ raises a given exception."""

    def __init__(self, exc):
        self._exc = exc

    def __aiter__(self):
        return self

    async def __anext__(self):
        raise self._exc


@pytest.fixture
def mock_source():
    s = MagicMock()
    s.id = 1
    s.username = "@example"
    s.channel_id = 1234567890
    s.access_hash = 987654321
    s.title = "Example"
    s.last_message_id = 10
    s.last_checked_at = None
    s.flood_wait_until = None
    return s


@pytest.fixture
def mock_db():
    db = MagicMock()
    db.execute = AsyncMock()
    db.add = MagicMock()
    db.flush = AsyncMock()
    db.commit = AsyncMock()
    db.rollback = AsyncMock()
    # Default: SELECT existing returns None (no duplicates)
    scalar = MagicMock()
    scalar.scalar_one_or_none.return_value = None
    db.execute.return_value = scalar
    return db


@pytest.fixture
def mock_client():
    c = MagicMock()
    c.iter_messages = MagicMock()
    c.get_entity = AsyncMock()
    return c


# ---------------------------------------------------------------------------
# Poller tests
# ---------------------------------------------------------------------------

@pytest.mark.asyncio
async def test_poll_source_advances_last_message_id(
    mock_source, mock_db, mock_client
):
    from backend.ingestion.poller import poll_source
    msgs = [_make_msg(11), _make_msg(12), _make_msg(13)]
    mock_client.iter_messages.return_value = _AsyncIter(msgs)

    result = await poll_source(mock_source, mock_client, mock_db)

    assert result.messages_fetched == 3
    assert result.duplicates_skipped == 0
    assert result.retry_count == 0
    assert result.error is None
    assert result.flood_wait_seconds is None
    assert mock_source.last_message_id == 13
    assert mock_source.last_checked_at is not None
    assert mock_db.commit.await_count >= 1


@pytest.mark.asyncio
async def test_poll_source_returns_required_log_fields(
    mock_source, mock_db, mock_client
):
    from backend.ingestion.poller import poll_source
    mock_client.iter_messages.return_value = _AsyncIter([_make_msg(11)])
    result = await poll_source(mock_source, mock_client, mock_db)
    d = result.to_dict()
    for key in (
        "job_run_id",
        "source_id",
        "channel_id",
        "messages_fetched",
        "duplicates_skipped",
        "retry_count",
    ):
        assert key in d, key
    assert len(result.job_run_id) == 32  # uuid4().hex


@pytest.mark.asyncio
async def test_poll_source_dedup_at_app_layer(
    mock_source, mock_db, mock_client
):
    from backend.ingestion.poller import poll_source
    scalar_existing = MagicMock()
    scalar_existing.scalar_one_or_none = MagicMock(return_value=99)
    scalar_new = MagicMock()
    scalar_new.scalar_one_or_none = MagicMock(return_value=None)
    mock_db.execute = AsyncMock(
        side_effect=[scalar_existing, scalar_new]
    )
    mock_client.iter_messages.return_value = _AsyncIter(
        [_make_msg(11), _make_msg(12)]
    )

    result = await poll_source(mock_source, mock_client, mock_db)
    assert result.messages_fetched == 1
    assert result.duplicates_skipped == 1


@pytest.mark.asyncio
async def test_poll_source_dedup_on_integrity_error(
    mock_source, mock_db, mock_client
):
    from sqlalchemy.exc import IntegrityError
    from backend.ingestion.poller import poll_source
    scalar_new = MagicMock()
    scalar_new.scalar_one_or_none = MagicMock(return_value=None)
    mock_db.execute = AsyncMock(return_value=scalar_new)
    mock_db.flush = AsyncMock(
        side_effect=IntegrityError("dup", {}, Exception())
    )
    mock_client.iter_messages.return_value = _AsyncIter([_make_msg(20)])

    result = await poll_source(mock_source, mock_client, mock_db)
    assert result.messages_fetched == 0
    assert result.duplicates_skipped == 1


@pytest.mark.asyncio
async def test_poll_source_handles_flood_wait(
    mock_source, mock_db, mock_client
):
    from telethon.errors import FloodWaitError
    from backend.ingestion.poller import poll_source
    try:
        err = FloodWaitError(request=None)
    except TypeError:
        err = FloodWaitError.__new__(FloodWaitError)
    err.seconds = 42
    mock_client.iter_messages.return_value = _RaisingAsyncIter(err)

    result = await poll_source(mock_source, mock_client, mock_db)
    assert result.flood_wait_seconds == 42
    assert result.retry_count == 1
    assert result.messages_fetched == 0
    assert result.error is None
    assert mock_source.flood_wait_until is not None


@pytest.mark.asyncio
async def test_poll_source_emits_structured_log_fields(
    mock_source, mock_db, mock_client
):
    from backend.ingestion.poller import poll_source
    mock_client.iter_messages.return_value = _AsyncIter([_make_msg(11)])
    with structlog.testing.capture_logs() as caplog:
        await poll_source(mock_source, mock_client, mock_db)
    cycle_logs = [e for e in caplog if e.get("event") == "poller.cycle"]
    assert len(cycle_logs) == 1
    entry = cycle_logs[0]
    for key in (
        "job_run_id",
        "source_id",
        "channel_id",
        "messages_fetched",
        "duplicates_skipped",
        "retry_count",
    ):
        assert key in entry, key


@pytest.mark.asyncio
async def test_poll_source_skips_get_entity_when_cached(
    mock_source, mock_db, mock_client
):
    from backend.ingestion.poller import poll_source
    mock_source.channel_id = 1234567890
    mock_source.access_hash = 987654321
    mock_client.iter_messages.return_value = _AsyncIter([_make_msg(11)])
    await poll_source(mock_source, mock_client, mock_db)
    assert mock_client.get_entity.await_count == 0


@pytest.mark.asyncio
async def test_poll_source_resolves_entity_when_unknown(
    mock_source, mock_db, mock_client
):
    from backend.ingestion.poller import poll_source
    mock_source.channel_id = None
    mock_source.access_hash = None
    entity = SimpleNamespace(id=42, access_hash=99, title="Resolved")
    mock_client.get_entity = AsyncMock(return_value=entity)
    mock_client.iter_messages.return_value = _AsyncIter([])
    result = await poll_source(mock_source, mock_client, mock_db)
    assert mock_source.channel_id == 42
    assert mock_source.access_hash == 99
    assert result.channel_id == 42


@pytest.mark.asyncio
async def test_poll_source_catches_general_exception(
    mock_source, mock_db, mock_client
):
    from backend.ingestion.poller import poll_source
    mock_client.iter_messages.return_value = _RaisingAsyncIter(
        RuntimeError("boom")
    )
    with structlog.testing.capture_logs() as caplog:
        result = await poll_source(mock_source, mock_client, mock_db)
    assert result.error == "boom"
    assert result.messages_fetched == 0
    error_logs = [e for e in caplog if e.get("event") == "poller.error"]
    assert len(error_logs) == 1
