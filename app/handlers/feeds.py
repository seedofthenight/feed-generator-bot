from aiogram import Router, F
from aiogram.types import CallbackQuery

from app.utils.telegram import edit_or_send
from app.utils.text import h
from app.config import settings
from app.database import get_current_store, PLATFORMS, create_job, count_active_user_jobs, count_jobs_before, can_generate_feed, get_user_plan
from app.keyboards import feed_menu, main_menu
from app.services.task_queue import enqueue_job

router = Router()


@router.callback_query(F.data == "feed:menu")
async def feed_menu_cb(call: CallbackQuery):
    store = await get_current_store()
    await edit_or_send(
        call,
        "📄 <b>Генерация фида</b>\n\n"
        f"Текущая площадка: <b>{h(PLATFORMS.get(store['platform'], store['platform']))}</b>\n"
        f"Валюта: <b>{h(store['currency'])}</b>\n\n"
        "Фид — это файл с товарами для маркетплейса/каталога.\n"
        "Теперь генерация работает через очередь: бот сразу принимает задачу, а файл пришлёт сюда, когда он будет готов.\n\n"
        "Если одновременно нажмут 100 или 1000 человек, задачи не запустятся все сразу — они будут идти по очереди.",
        reply_markup=feed_menu(),
        parse_mode="HTML",
    )
    await call.answer()


@router.callback_query(F.data.startswith("feed:"))
async def feed_generate(call: CallbackQuery):
    mode = call.data.split(":")[-1]
    if mode == "menu":
        return

    user_id = call.from_user.id if call.from_user else 0
    ok, reason = await can_generate_feed(user_id)
    if not ok:
        await call.answer(reason, show_alert=True)
        return
    plan = await get_user_plan(user_id)
    active = await count_active_user_jobs(user_id)
    job_limit = min(settings.max_user_pending_jobs, int(plan["pending_jobs_limit"]))
    if active >= job_limit:
        await call.answer(
            f"Слишком много активных задач. Лимит: {job_limit}",
            show_alert=True,
        )
        return

    store = await get_current_store()
    platform = store["platform"] if mode == "current" else mode
    title = f"Генерация фида: {PLATFORMS.get(platform, platform)}"
    job_id = await create_job(user_id, "feed", title, {"platform": platform, "store_id": int(store["id"])})
    await enqueue_job(job_id)
    pos = await count_jobs_before(job_id) + 1

    await call.message.answer(
        f"✅ Задача принята.\n\n"
        f"Номер задачи: <b>#{job_id}</b>\n"
        f"Тип: <b>{title}</b>\n"
        f"Очередь: <b>№{pos}</b>\n\n"
        "Можно закрыть Telegram. Когда файл будет готов, я сам отправлю его сюда.\n"
        "Статус можно смотреть в «🕘 Мои задачи».",
        reply_markup=main_menu(call.from_user.id),
        parse_mode="HTML",
    )
    await call.answer("Задача добавлена в очередь")
