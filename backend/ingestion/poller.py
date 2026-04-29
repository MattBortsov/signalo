"""Single-source Telethon poll primitive.

Used by:
  - Plan 04 lifespan loop (continuous polling of all active sources)
  - Plan 04 manual backfill endpoint (SRC-03; admin triggers a one-shot poll)

Per-cycle structured log contract (phase success criteria):
  poller.cycle: job_run_id, source_id, channel_id, messages_fetched,
                duplicates_skipped, retry_count
  poller.flood_wait: job_run_id, source_id, channel_id, wait_seconds
  poller.error: job_run_id, source_id, exc_info=True
"""
from __future__ import annotations

import uuid
from dataclasses import asdict, dataclass
from datetime import datetime, timedelta, timezone

import structlog
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession
from telethon import TelegramClient
from telethon.errors import FloodWaitError

from shared.config import get_settings
from shared.models import RawMessage, Source

log = structlog.get_logger()


@dataclass
class JobRunResult:
    job_run_id: str
    source_id: int
    channel_id: int | None
    messages_fetched: int
    duplicates_skipped: int
    retry_count: int
    flood_wait_seconds: int | None = None
    error: str | None = None

    def to_dict(self) -> dict:
        return asdict(self)


async def _ensure_entity(
    source: Source, client: TelegramClient
) -> tuple[int, int]:
    """Return (channel_id, access_hash). Caches on the Source row.

    Avoids the get_entity()-in-hot-path pitfall — once resolved, the
    access_hash is stored on the Source row and reused on subsequent
    polls. Re-resolution only happens when both fields are None.
    """
    if source.channel_id is not None and source.access_hash is not None:
        return source.channel_id, source.access_hash
    entity = await client.get_entity(source.username)
    source.channel_id = int(entity.id)
    source.access_hash = (
        int(entity.access_hash) if entity.access_hash is not None else None
    )
    if source.title is None and getattr(entity, "title", None):
        source.title = entity.title
    return source.channel_id, source.access_hash or 0


async def _persist_message(
    db: AsyncSession, source_id: int, msg
) -> bool:
    """Insert one RawMessage if not already present.

    Returns True if a new row was inserted, False if it was a duplicate.
    Catches IntegrityError as the race-condition fallback for ING-03.
    """
    existing = await db.execute(
        select(RawMessage.id).where(
            RawMessage.source_id == source_id,
            RawMessage.telegram_message_id == int(msg.id),
        )
    )
    if existing.scalar_one_or_none() is not None:
        return False

    try:
        payload = msg.to_dict()
    except Exception:
        payload = None

    row = RawMessage(
        source_id=source_id,
        telegram_message_id=int(msg.id),
        text=getattr(msg, "message", None) or None,
        raw_payload=payload,
        grouped_id=(
            int(msg.grouped_id)
            if getattr(msg, "grouped_id", None)
            else None
        ),
        posted_at=getattr(msg, "date", None),
    )
    db.add(row)
    try:
        await db.flush()
        return True
    except IntegrityError:
        await db.rollback()
        return False


async def poll_source(
    source: Source,
    client: TelegramClient,
    db: AsyncSession,
    backfill_limit: int | None = None,
) -> JobRunResult:
    """Poll a single source: fetch new messages, dedup, persist, advance state.

    Args:
        source: SQLAlchemy Source row, attached to ``db`` session.
        client: connected TelegramClient (caller manages lifecycle).
        db: open AsyncSession; this function commits at the end (or rolls
            back on caught error and still commits the state changes done
            before the error).
        backfill_limit: if set, fetch up to this many newer messages; if
            None, uses settings.poller_backfill_default.

    Returns: JobRunResult with all per-cycle log fields. Never raises.
    """
    settings = get_settings()
    limit = (
        backfill_limit
        if backfill_limit is not None
        else settings.poller_backfill_default
    )
    job_run_id = uuid.uuid4().hex
    result = JobRunResult(
        job_run_id=job_run_id,
        source_id=source.id,
        channel_id=source.channel_id,
        messages_fetched=0,
        duplicates_skipped=0,
        retry_count=0,
    )

    try:
        channel_id, _ = await _ensure_entity(source, client)
        result.channel_id = channel_id

        min_id = source.last_message_id or 0
        max_seen_id = min_id

        # reverse=True iterates oldest-first so last_message_id advances
        # monotonically; a crash mid-fetch leaves a consistent state
        async for msg in client.iter_messages(
            source.channel_id,
            min_id=min_id,
            limit=limit,
            reverse=True,
        ):
            inserted = await _persist_message(db, source.id, msg)
            if inserted:
                result.messages_fetched += 1
            else:
                result.duplicates_skipped += 1
            if int(msg.id) > max_seen_id:
                max_seen_id = int(msg.id)

        if max_seen_id > (source.last_message_id or 0):
            source.last_message_id = max_seen_id
        source.last_checked_at = datetime.now(timezone.utc)
        await db.commit()

    except FloodWaitError as exc:
        wait_seconds = int(exc.seconds)
        result.retry_count += 1
        result.flood_wait_seconds = wait_seconds
        source.flood_wait_until = datetime.now(timezone.utc) + timedelta(
            seconds=wait_seconds
        )
        try:
            await db.commit()
        except Exception:
            await db.rollback()
        log.warning(
            "poller.flood_wait",
            job_run_id=job_run_id,
            source_id=source.id,
            channel_id=result.channel_id,
            wait_seconds=wait_seconds,
            exc_info=True,
        )
    except Exception as exc:
        await db.rollback()
        result.error = str(exc)
        log.error(
            "poller.error",
            job_run_id=job_run_id,
            source_id=source.id,
            channel_id=result.channel_id,
            exc_info=True,
        )

    log.info(
        "poller.cycle",
        job_run_id=result.job_run_id,
        source_id=result.source_id,
        channel_id=result.channel_id,
        messages_fetched=result.messages_fetched,
        duplicates_skipped=result.duplicates_skipped,
        retry_count=result.retry_count,
        flood_wait_seconds=result.flood_wait_seconds,
        error=result.error,
    )
    return result
