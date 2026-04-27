import asyncio
import sys
import traceback

import httpx
import structlog
from aiogram import Bot, Dispatcher
from aiogram.client.default import DefaultBotProperties
from aiogram.enums import ParseMode
from aiogram.fsm.storage.redis import RedisStorage
from redis.asyncio import Redis

from shared.config import get_settings
from shared.logging_config import configure_logging
from bot.middleware import CorrelationIDMiddleware

settings = get_settings()
configure_logging(service_name="bot", level=settings.log_level)
log = structlog.get_logger()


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
    try:
        await dp.start_polling(bot)
    finally:
        await bot.session.close()
        log.info("bot.shutdown")


if __name__ == "__main__":
    try:
        asyncio.run(main())
    except KeyboardInterrupt:
        sys.exit(0)
