"""Instant delivery dispatcher loop (DEL-01)."""

from __future__ import annotations

import asyncio
from collections import deque
from dataclasses import dataclass
from time import monotonic

import structlog
from aiogram import Bot
from aiogram.exceptions import TelegramAPIError, TelegramRetryAfter
from sqlalchemy import select
from sqlalchemy.orm import selectinload

from bot.delivery.formatter import format_vacancy_card
from bot.delivery.token_bucket import TokenBucket
from shared.config import get_settings
from shared.database import async_session_factory
from shared.models import DeliveryLog, DeliveryQueue, RawMessage, Vacancy

log = structlog.get_logger()

PENDING_STATUS = "pending"
SENT_STATUS = "sent"
FAILED_STATUS = "failed"
DEFAULT_RATE_WINDOW_SEC = 1.0

_token_bucket: TokenBucket | None = None


def _get_token_bucket() -> TokenBucket:
    global _token_bucket
    if _token_bucket is None:
        _token_bucket = TokenBucket(rate=get_settings().token_bucket_rate)
    return _token_bucket


def _reset_token_bucket_for_tests() -> None:
    """Test hook: drop the module-level singleton."""
    global _token_bucket
    _token_bucket = None


async def _fetch_pending(db, batch_size: int) -> list[DeliveryQueue]:
    stmt = (
        select(DeliveryQueue)
        .where(DeliveryQueue.status == PENDING_STATUS)
        .options(
            selectinload(DeliveryQueue.vacancy)
            .selectinload(Vacancy.raw_message)
            .selectinload(RawMessage.source),
            selectinload(DeliveryQueue.user),
        )
        .order_by(DeliveryQueue.id)
        .limit(batch_size)
    )
    result = await db.execute(stmt)
    return list(result.scalars().all())


@dataclass
class TokenBucketLimiter:
    max_events: int
    window_sec: float = DEFAULT_RATE_WINDOW_SEC

    def __post_init__(self) -> None:
        self._events: deque[float] = deque()

    def allow_now(self) -> bool:
        now = monotonic()
        cutoff = now - self.window_sec
        while self._events and self._events[0] <= cutoff:
            self._events.popleft()
        if len(self._events) >= self.max_events:
            return False
        self._events.append(now)
        return True


def _extract_retry_after(exc: TelegramAPIError, default_retry_after_sec: int) -> int:
    retry_after = getattr(exc, "retry_after", None)
    if retry_after is None:
        return default_retry_after_sec
    try:
        value = int(retry_after)
    except (TypeError, ValueError):
        return default_retry_after_sec
    return max(1, value)


async def _already_delivered(db, user_id: int, vacancy_id: int) -> bool:
    stmt = select(DeliveryLog.id).where(
        DeliveryLog.user_id == user_id,
        DeliveryLog.vacancy_id == vacancy_id,
    )
    return (await db.execute(stmt)).scalar_one_or_none() is not None


async def _send_one(bot: Bot, db, item: DeliveryQueue, max_retry_attempts: int, default_retry_after_sec: int) -> None:
    user = item.user
    vacancy = item.vacancy
    if user is None or vacancy is None:
        item.status = FAILED_STATUS
        log.error("delivery.failed", reason="missing_relation", queue_id=item.id)
        return
    if await _already_delivered(db, user.id, vacancy.id):
        item.status = SENT_STATUS
        log.info("delivery.skip_already_logged", user_id=user.id, vacancy_id=vacancy.id)
        return
    raw_msg = vacancy.raw_message
    source = raw_msg.source if raw_msg is not None else None
    source_username = source.username if source is not None else "unknown"
    telegram_message_id = raw_msg.telegram_message_id if raw_msg is not None else 0
    body_text = (raw_msg.text if raw_msg is not None else None) or vacancy.raw_text
    card = format_vacancy_card(
        raw_text=body_text,
        source_username=source_username,
        telegram_message_id=telegram_message_id,
        matched_criteria=item.matched_criteria or [],
    )
    await _get_token_bucket().acquire()
    for attempt_idx in range(max_retry_attempts + 1):
        try:
            await bot.send_message(chat_id=user.telegram_user_id, text=card)
            break
        except TelegramRetryAfter as e:
            if attempt_idx < max_retry_attempts:
                retry_after = _extract_retry_after(e, default_retry_after_sec)
                item.retry_count += 1
                log.warning(
                    "delivery.retry_after",
                    user_id=user.id,
                    vacancy_id=vacancy.id,
                    retry_after=retry_after,
                    retry_count=item.retry_count,
                )
                await asyncio.sleep(retry_after)
                continue
            item.status = FAILED_STATUS
            log.error(
                "delivery.failed",
                user_id=user.id,
                vacancy_id=vacancy.id,
                reason="max_retries",
                retry_count=item.retry_count,
            )
            return
        except TelegramAPIError as e:
            item.status = FAILED_STATUS
            log.error(
                "delivery.failed",
                user_id=user.id,
                vacancy_id=vacancy.id,
                error=str(e),
                retry_count=item.retry_count,
            )
            return
    item.status = SENT_STATUS
    db.add(DeliveryLog(user_id=user.id, vacancy_id=vacancy.id))
    log.info("delivery.sent", user_id=user.id, vacancy_id=vacancy.id)


async def _run_one_cycle(bot: Bot) -> None:
    settings = get_settings()
    limiter = TokenBucketLimiter(max_events=settings.delivery_rate_limit_per_sec)
    rate_limited_count = 0
    async with async_session_factory() as db:
        pending = await _fetch_pending(db, settings.delivery_loop_batch_size)
        bucket = _get_token_bucket()
        log.info(
            "delivery.cycle",
            pending_count=len(pending),
            tokens_available=bucket.tokens_available,
            rate_limited_count=bucket.rate_limited_count,
        )
        bucket.reset_rate_limited_count()
        for item in pending:
            if item.user is not None and item.user.delivery_mode == "digest":
                continue
            try:
                if not limiter.allow_now():
                    rate_limited_count += 1
                    log.info(
                        "delivery.rate_limited",
                        queue_id=item.id,
                        max_per_sec=settings.delivery_rate_limit_per_sec,
                        rate_limited_count=rate_limited_count,
                    )
                    break
                await _send_one(
                    bot,
                    db,
                    item,
                    max_retry_attempts=settings.delivery_retry_max_attempts,
                    default_retry_after_sec=settings.delivery_retry_default_after_sec,
                )
                await db.commit()
            except Exception:
                await db.rollback()
                log.error("delivery.item_failed", queue_id=item.id, exc_info=True)
    log.info(
        "delivery.cycle.done",
        tokens_available=_get_token_bucket().tokens_available,
        rate_limited_count=rate_limited_count,
    )


async def run_delivery_loop(bot: Bot) -> None:
    settings = get_settings()
    log.info("delivery.loop.start", interval_sec=settings.delivery_loop_interval_sec)
    try:
        while True:
            try:
                await _run_one_cycle(bot)
            except asyncio.CancelledError:
                raise
            except Exception:
                log.error("delivery.cycle_failed", exc_info=True)
            await asyncio.sleep(settings.delivery_loop_interval_sec)
    except asyncio.CancelledError:
        log.info("delivery.loop.cancelled")
        raise
