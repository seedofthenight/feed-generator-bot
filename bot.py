import asyncio
import logging

from aiogram import Bot, Dispatcher
from aiogram.fsm.storage.memory import MemoryStorage

from app.config import settings
from app.database import init_db
from app.handlers import start, settings_handler, products, feeds, imports, jobs, admin, plans, payments, support, tools, referrals, stores, history
from app.middlewares import AdminOnlyMiddleware, AntiSpamMiddleware, UserActivityMiddleware
from app.services.task_queue import start_workers
from app.utils.files import exports_cleanup_loop, cleanup_exports_once


async def main() -> None:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(name)s: %(message)s")
    await init_db()
    await cleanup_exports_once()

    bot = Bot(token=settings.bot_token)
    await start_workers(bot, settings.queue_workers)
    asyncio.create_task(exports_cleanup_loop())
    dp = Dispatcher(storage=MemoryStorage())
    # middleware order matters: log the user/action first, then gate on access/rate limits
    dp.message.middleware(UserActivityMiddleware())
    dp.callback_query.middleware(UserActivityMiddleware())
    dp.message.middleware(AdminOnlyMiddleware(settings.admin_ids))
    dp.callback_query.middleware(AdminOnlyMiddleware(settings.admin_ids))
    dp.message.middleware(AntiSpamMiddleware())
    dp.callback_query.middleware(AntiSpamMiddleware())

    dp.include_router(start.router)
    dp.include_router(settings_handler.router)
    dp.include_router(stores.router)
    dp.include_router(history.router)
    dp.include_router(products.router)
    dp.include_router(feeds.router)
    dp.include_router(imports.router)
    dp.include_router(jobs.router)
    dp.include_router(plans.router)
    dp.include_router(payments.router)
    dp.include_router(support.router)
    dp.include_router(tools.router)
    dp.include_router(referrals.router)
    dp.include_router(admin.router)

    await dp.start_polling(bot)


if __name__ == "__main__":
    asyncio.run(main())
