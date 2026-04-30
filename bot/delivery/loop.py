"""Instant delivery dispatcher loop (DEL-01)."""

from __future__ import annotations

import asyncio

import structlog
from aiogram import Bot
from aiogram.exceptions import TelegramAPIError
from sqlalchemy import select
from sqlalchemy.orm import selectinload

from bot.delivery.formatter import format_vacancy_card
from shared.config import get_settings
from shared.database import async_session_factory
from shared.models import DeliveryLog, DeliveryQueue, RawMessage, Vacancy

log = structlog.get_logger()

PENDING_STATUS = "pending"
SENT_STATUS = "sent"
FAILED_STATUS = "failed"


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


async def _already_delivered(db, user_id: int, vacancy_id: int) -> bool:
    stmt = select(DeliveryLog.id).where(
        DeliveryLog.user_id == user_id,
        DeliveryLog.vacancy_id == vacancy_id,
    )
    return (await db.execute(stmt)).scalar_one_or_none() is not None


async def _send_one(bot: Bot, db, item: DeliveryQueue) -> None:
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
    try:
        await bot.send_message(chat_id=user.telegram_user_id, text=card)
    except TelegramAPIError as e:
        item.status = FAILED_STATUS
        log.error("delivery.failed", user_id=user.id, vacancy_id=vacancy.id, error=str(e))
        return
    item.status = SENT_STATUS
    db.add(DeliveryLog(user_id=user.id, vacancy_id=vacancy.id))
    log.info("delivery.sent", user_id=user.id, vacancy_id=vacancy.id)


async def _run_one_cycle(bot: Bot) -> None:
    settings = get_settings()
    async with async_session_factory() as db:
        pending = await _fetch_pending(db, settings.delivery_loop_batch_size)
        log.info("delivery.cycle", pending_count=len(pending))
        for item in pending:
            try:
                await _send_one(bot, db, item)
                await db.commit()
            except Exception:
                await db.rollback()
                log.error("delivery.item_failed", queue_id=item.id, exc_info=True)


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
