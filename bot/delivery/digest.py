"""Digest dispatcher loop (DEL-02)."""

from __future__ import annotations

import asyncio
from datetime import datetime

import structlog
from aiogram import Bot
from sqlalchemy import select
from sqlalchemy.orm import selectinload

from bot.delivery.formatter import format_vacancy_card
from shared.config import get_settings
from shared.database import async_session_factory
from shared.models import DeliveryLog, DeliveryQueue, RawMessage, User, Vacancy

log = structlog.get_logger()

MAX_DIGEST_SLOTS_PER_DAY = 4
MIN_DIGEST_SLOTS_PER_DAY = 1
PENDING_STATUS = "pending"
SENT_STATUS = "sent"


def parse_digest_schedule(schedule: str) -> set[str]:
    parts = [part.strip() for part in schedule.split(",") if part.strip()]
    if not (MIN_DIGEST_SLOTS_PER_DAY <= len(parts) <= MAX_DIGEST_SLOTS_PER_DAY):
        raise ValueError("digest schedule must contain between 1 and 4 times")
    validated: set[str] = set()
    for part in parts:
        datetime.strptime(part, "%H:%M")
        validated.add(part)
    return validated


def _is_digest_due(now: datetime, schedule: str) -> bool:
    try:
        slots = parse_digest_schedule(schedule)
    except ValueError:
        slots = parse_digest_schedule("09:00")
    return now.strftime("%H:%M") in slots


async def _already_delivered(db, user_id: int, vacancy_id: int) -> bool:
    stmt = select(DeliveryLog.id).where(
        DeliveryLog.user_id == user_id,
        DeliveryLog.vacancy_id == vacancy_id,
    )
    return (await db.execute(stmt)).scalar_one_or_none() is not None


async def _fetch_digest_users(db) -> list[User]:
    rows = await db.execute(
        select(User).where(
            User.delivery_mode == "digest",
            User.notifications_enabled.is_(True),
        )
    )
    return list(rows.scalars().all())


async def _fetch_pending_for_user(db, user_id: int) -> list[DeliveryQueue]:
    rows = await db.execute(
        select(DeliveryQueue)
        .where(
            DeliveryQueue.user_id == user_id,
            DeliveryQueue.status == PENDING_STATUS,
        )
        .options(
            selectinload(DeliveryQueue.vacancy)
            .selectinload(Vacancy.raw_message)
            .selectinload(RawMessage.source),
        )
        .order_by(DeliveryQueue.id.asc())
    )
    return list(rows.scalars().all())


def _build_digest_text(items: list[DeliveryQueue]) -> str:
    lines = [f"Дайджест вакансий: {len(items)} шт."]
    for index, item in enumerate(items, start=1):
        vacancy = item.vacancy
        if vacancy is None:
            continue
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
        lines.append(f"\n{index}) {card}")
    return "\n".join(lines)


async def _process_user_digest(bot: Bot, db, user: User, now: datetime) -> None:
    schedule = user.digest_schedule or "09:00"
    if not _is_digest_due(now, schedule):
        return
    queue_items = await _fetch_pending_for_user(db, user.id)
    if not queue_items:
        return
    pending_to_send: list[DeliveryQueue] = []
    for item in queue_items:
        if await _already_delivered(db, user.id, item.vacancy_id):
            item.status = SENT_STATUS
            continue
        pending_to_send.append(item)
    if not pending_to_send:
        await db.commit()
        return
    await bot.send_message(chat_id=user.telegram_user_id, text=_build_digest_text(pending_to_send))
    for item in pending_to_send:
        item.status = SENT_STATUS
        db.add(DeliveryLog(user_id=user.id, vacancy_id=item.vacancy_id))
    await db.commit()
    log.info("delivery.digest.sent", user_id=user.id, items=len(pending_to_send))


async def _run_digest_cycle(bot: Bot, now: datetime | None = None) -> None:
    run_at = now or datetime.utcnow()
    async with async_session_factory() as db:
        users = await _fetch_digest_users(db)
        for user in users:
            await _process_user_digest(bot, db, user, run_at)


async def run_digest_loop(bot: Bot) -> None:
    settings = get_settings()
    log.info("delivery.digest.start", interval_sec=settings.digest_loop_interval_sec)
    try:
        while True:
            try:
                await _run_digest_cycle(bot)
            except asyncio.CancelledError:
                raise
            except Exception:
                log.error("delivery.digest.cycle_failed", exc_info=True)
            await asyncio.sleep(settings.digest_loop_interval_sec)
    except asyncio.CancelledError:
        log.info("delivery.digest.cancelled")
        raise
