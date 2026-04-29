"""Telethon client wrapper with explicit flood-wait surfacing.

Pitfall guarded: per .planning/research/PITFALLS.md Pitfall 1, we set
`flood_sleep_threshold=0` so every FloodWaitError surfaces as an exception
rather than auto-sleeping silently inside the SDK call stack. The poller
then propagates the backoff signal via `source.flood_wait_until` instead
of blocking the asyncio loop.
"""
from __future__ import annotations

from contextlib import asynccontextmanager
from typing import AsyncIterator

import structlog
from telethon import TelegramClient
from telethon.sessions import StringSession

from shared.config import get_settings

log = structlog.get_logger()


def _build_client() -> TelegramClient:
    settings = get_settings()
    if settings.telegram_api_id == 0 or not settings.telegram_api_hash:
        raise RuntimeError(
            "Telethon credentials missing — set TELEGRAM_API_ID and TELEGRAM_API_HASH"
        )
    if not settings.telegram_session_string:
        raise RuntimeError(
            "Telethon session missing — set TELEGRAM_SESSION_STRING "
            "(generate once via Telethon login flow; never commit)"
        )
    return TelegramClient(
        session=StringSession(settings.telegram_session_string),
        api_id=settings.telegram_api_id,
        api_hash=settings.telegram_api_hash,
        flood_sleep_threshold=settings.flood_sleep_threshold,
    )


@asynccontextmanager
async def build_telethon_client() -> AsyncIterator[TelegramClient]:
    """Async context manager: connect on enter, disconnect on exit.

    Usage:
        async with build_telethon_client() as client:
            await poll_source(source, client, db)
    """
    client = _build_client()
    log.info("telethon.connect.start")
    await client.connect()
    try:
        me = await client.get_me()
        if me is None:
            raise RuntimeError(
                "Telethon session is not authorized — re-generate TELEGRAM_SESSION_STRING"
            )
        log.info("telethon.connect.ok", user_id=me.id)
        yield client
    finally:
        log.info("telethon.disconnect")
        await client.disconnect()
