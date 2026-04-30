import asyncio
import sys
import traceback

import httpx
import structlog
from aiogram import Bot, Dispatcher
from aiogram import Router
from aiogram.filters import Command, StateFilter
from aiogram.fsm.context import FSMContext
from aiogram.types import Message
from aiogram.client.default import DefaultBotProperties
from aiogram.enums import ParseMode
from aiogram.fsm.storage.redis import RedisStorage
from redis.asyncio import Redis
from sqlalchemy import select

from shared.config import get_settings
from shared.database import async_session_factory
from shared.logging_config import configure_logging
from shared.models import Subscription, User
from bot.delivery.loop import run_delivery_loop
from bot.fsm.wizard import wizard_router
from bot.middleware import CorrelationIDMiddleware

settings = get_settings()
configure_logging(service_name="bot", level=settings.log_level)
log = structlog.get_logger()

HELP_TEXT = (
    "Команды:\n"
    "/start — регистрация\n"
    "/settings — настройка фильтров\n"
    "/pause — поставить подписку на паузу\n"
    "/resume — возобновить подписку\n"
    "/stop — приостановить уведомления\n"
    "/digest — дайджест-режим (скоро)\n"
    "/help — этот список\n"
    "/cancel — выйти из мастера настройки"
)
CANCEL_IN_STATE_TEXT = "Настройка отменена. Изменения не сохранены."
CANCEL_OUT_OF_STATE_TEXT = "Нечего отменять."
STOP_TEXT = "Подписки приостановлены. /resume чтобы возобновить."
DIGEST_PLACEHOLDER_TEXT = "Дайджест-режим появится в Phase 5."


async def notify_operator(message: str) -> None:
    if not (settings.operator_chat_id and settings.telegram_bot_token):
        return
    url = f"https://api.telegram.org/bot{settings.telegram_bot_token}/sendMessage"
    try:
        async with httpx.AsyncClient(timeout=10.0) as client:
            await client.post(
                url,
                json={"chat_id": settings.operator_chat_id, "text": f"BOT ERROR:\n{message[:3500]}"},
            )
    except Exception as e:
        log.error("operator_notify_failed", error=str(e))


async def build_dispatcher() -> tuple[Bot, Dispatcher]:
    if not settings.telegram_bot_token:
        raise RuntimeError("TELEGRAM_BOT_TOKEN is required to start the bot")
    redis = Redis.from_url(settings.redis_url, decode_responses=True)
    storage = RedisStorage(redis=redis)
    bot = Bot(
        token=settings.telegram_bot_token,
        default=DefaultBotProperties(parse_mode=ParseMode.HTML),
    )
    dp = Dispatcher(storage=storage)
    dp.update.outer_middleware(CorrelationIDMiddleware())
    user_router = Router()

    @dp.message(Command("cancel"), StateFilter("*"))
    async def cmd_cancel(message: Message, state: FSMContext):
        current = await state.get_state()
        await state.clear()
        if current:
            await message.answer(CANCEL_IN_STATE_TEXT)
        else:
            await message.answer(CANCEL_OUT_OF_STATE_TEXT)

    @user_router.message(Command("start"))
    async def cmd_start(message: Message):
        if message.from_user is None:
            return
        tg_id = message.from_user.id
        async with async_session_factory() as db:
            existing = await db.execute(select(User).where(User.telegram_user_id == tg_id))
            user = existing.scalar_one_or_none()
            if user is None:
                user = User(
                    telegram_user_id=tg_id,
                    username=message.from_user.username,
                    language=message.from_user.language_code or "en",
                )
                db.add(user)
            else:
                user.username = message.from_user.username
                if message.from_user.language_code:
                    user.language = message.from_user.language_code
            await db.commit()
        await message.answer("Профиль создан. Используйте /settings для настройки фильтров.")

    @user_router.message(Command("pause"))
    async def cmd_pause(message: Message):
        if message.from_user is None:
            return
        async with async_session_factory() as db:
            existing = await db.execute(select(User).where(User.telegram_user_id == message.from_user.id))
            user = existing.scalar_one_or_none()
            if user is None:
                await message.answer("Сначала отправьте /start.")
                return
            rows = await db.execute(select(Subscription).where(Subscription.user_id == user.id))
            updated = 0
            for sub in rows.scalars().all():
                if sub.is_active:
                    sub.is_active = False
                    updated += 1
            await db.commit()
        await message.answer(f"Подписки поставлены на паузу: {updated}.")

    @user_router.message(Command("resume"))
    async def cmd_resume(message: Message):
        if message.from_user is None:
            return
        async with async_session_factory() as db:
            existing = await db.execute(select(User).where(User.telegram_user_id == message.from_user.id))
            user = existing.scalar_one_or_none()
            if user is None:
                await message.answer("Сначала отправьте /start.")
                return
            rows = await db.execute(select(Subscription).where(Subscription.user_id == user.id))
            updated = 0
            for sub in rows.scalars().all():
                if not sub.is_active:
                    sub.is_active = True
                    updated += 1
            await db.commit()
        await message.answer(f"Подписки снова активны: {updated}.")

    @user_router.message(Command("help"))
    async def cmd_help(message: Message):
        await message.answer(HELP_TEXT)

    @user_router.message(Command("stop"))
    async def cmd_stop(message: Message):
        if message.from_user is None:
            return
        async with async_session_factory() as db:
            existing = await db.execute(select(User).where(User.telegram_user_id == message.from_user.id))
            user = existing.scalar_one_or_none()
            if user is None:
                await message.answer("Сначала отправьте /start.")
                return
            rows = await db.execute(select(Subscription).where(Subscription.user_id == user.id))
            for sub in rows.scalars().all():
                sub.is_active = False
            await db.commit()
        await message.answer(STOP_TEXT)

    @user_router.message(Command("digest"))
    async def cmd_digest(message: Message):
        await message.answer(DIGEST_PLACEHOLDER_TEXT)

    dp.include_router(user_router)
    dp.include_router(wizard_router)

    @dp.errors()
    async def on_error(event):
        tb = traceback.format_exc()
        log.error("bot.unhandled_exception", exc_info=True)
        if settings.is_production:
            await notify_operator(tb)
        return True

    return bot, dp


async def main() -> None:
    log.info("bot.startup", env=settings.env)
    bot, dp = await build_dispatcher()
    delivery_task = asyncio.create_task(run_delivery_loop(bot), name="delivery_loop")
    try:
        await dp.start_polling(bot)
    finally:
        delivery_task.cancel()
        try:
            await delivery_task
        except asyncio.CancelledError:
            pass
        await bot.session.close()
        log.info("bot.shutdown")


if __name__ == "__main__":
    try:
        asyncio.run(main())
    except KeyboardInterrupt:
        sys.exit(0)
