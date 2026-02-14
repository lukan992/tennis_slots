from __future__ import annotations

import asyncio
import logging

from aiogram import Bot, Dispatcher

from app.bot import create_router
from app.scheduler import SlotScheduler
from app.storage import Storage
from config import Settings


async def main() -> None:
    settings = Settings.from_env()
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s | %(levelname)s | %(name)s | %(message)s",
    )

    storage = Storage(settings.db_path)
    await storage.init()

    bot = Bot(token=settings.bot_token)
    dispatcher = Dispatcher()
    dispatcher.include_router(create_router(storage))

    scheduler = SlotScheduler(bot=bot, storage=storage, settings=settings)
    await scheduler.start()

    try:
        await dispatcher.start_polling(bot, allowed_updates=dispatcher.resolve_used_update_types())
    finally:
        await scheduler.stop()
        await storage.close()
        await bot.session.close()


if __name__ == "__main__":
    try:
        asyncio.run(main())
    except KeyboardInterrupt:
        pass

