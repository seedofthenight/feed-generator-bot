from __future__ import annotations

import asyncio
import json
from pathlib import Path

from aiogram import Bot
from aiogram.types import FSInputFile

from app.database import (
    bulk_upsert_products,
    can_import_rows,
    get_user_plan,
    count_jobs_before,
    get_job,
    get_queued_job_ids,
    reset_running_jobs,
    set_job_status,
    log_error,
    try_reward_referral,
    upsert_category,
    update_store,
    log_change,
)
from app.services.feed_generator import generate_by_platform
from app.services.importer import parse_table
from app.services.catalog_tools import parse_xml_yml_feed, create_backup_xlsx
from app.config import settings
from app.utils.files import safe_unlink, public_export_filename
from app.utils.text import h
from app.context import set_current_user_id, reset_current_user_id, set_current_store_id, reset_current_store_id

_queue: asyncio.Queue[int] = asyncio.Queue()
_started = False

STATUS_TEXT = {
    "queued": "⏳ В очереди",
    "running": "⚙️ Выполняется",
    "done": "✅ Готово",
    "error": "❌ Ошибка",
    "cancelled": "🛑 Отменено",
}


def status_label(status: str) -> str:
    return STATUS_TEXT.get(status, status)


async def enqueue_job(job_id: int) -> int:
    """Put job into in-memory queue and return queue position."""
    await _queue.put(job_id)
    # Approximate position. DB count is more useful after restart; qsize includes this job.
    return await count_jobs_before(job_id) + 1


async def restore_queued_jobs() -> int:
    """Return unfinished jobs to the queue after bot restart."""
    await reset_running_jobs()
    ids = await get_queued_job_ids()
    for job_id in ids:
        await _queue.put(job_id)
    return len(ids)


async def start_workers(bot: Bot, workers_count: int = 2) -> None:
    global _started
    if _started:
        return
    _started = True
    workers_count = max(1, int(workers_count or 1))
    await restore_queued_jobs()
    for i in range(workers_count):
        asyncio.create_task(_worker_loop(bot, i + 1))


async def _worker_loop(bot: Bot, worker_id: int) -> None:
    while True:
        job_id = await _queue.get()
        try:
            await _process_job(bot, job_id, worker_id)
        finally:
            _queue.task_done()


async def _process_job(bot: Bot, job_id: int, worker_id: int) -> None:
    job = await get_job(job_id)
    if not job or job["status"] != "queued":
        return

    await set_job_status(job_id, "running")
    user_id = int(job["user_id"])

    try:
        await bot.send_message(
            user_id,
            f"⚙️ Начал задачу #{job_id}: {h(job['title'])}\n\n"
            "Можно закрыть Telegram — я пришлю результат сюда.",
        )
    except Exception:
        pass

    token = set_current_user_id(user_id)
    store_token = None
    try:
        payload = json.loads(job["payload"] or "{}")
        if payload.get("store_id"):
            store_token = set_current_store_id(int(payload["store_id"]))
        if job["job_type"] == "feed":
            await _run_feed_job(bot, job_id, user_id, payload)
        elif job["job_type"] == "import":
            await _run_import_job(bot, job_id, user_id, payload)
        elif job["job_type"] == "xml_import":
            await _run_xml_import_job(bot, job_id, user_id, payload)
        else:
            raise RuntimeError(f"Неизвестный тип задачи: {job['job_type']}")
    except Exception as e:
        await set_job_status(job_id, "error", error=str(e))
        await log_error(user_id, f"job_{job['job_type']}", str(e), f"job_id={job_id}")
        try:
            await bot.send_message(
                user_id,
                f"❌ Задача #{job_id} завершилась ошибкой.\n\nПричина: {e}",
            )
        except Exception:
            pass
        for admin_id in settings.admin_ids:
            try:
                await bot.send_message(
                    admin_id,
                    f"⚠️ Ошибка задачи #{job_id}\n\n"
                    f"Пользователь: <code>{user_id}</code>\n"
                    f"Тип: <b>{job['job_type']}</b>\n"
                    f"Ошибка: <code>{h(str(e)[:800])}</code>",
                    parse_mode="HTML",
                )
            except Exception:
                pass
    finally:
        if store_token is not None:
            reset_current_store_id(store_token)
        reset_current_user_id(token)


async def _run_feed_job(bot: Bot, job_id: int, user_id: int, payload: dict) -> None:
    platform = payload.get("platform", "current")
    path = await generate_by_platform(platform)
    public_name = public_export_filename(platform, Path(path).suffix)
    await set_job_status(job_id, "done", result_path=public_name)
    try:
        rewarded = await try_reward_referral(user_id, "feed")
        if rewarded:
            await bot.send_message(user_id, "🎁 Ваше первое полезное действие засчитано. Пригласивший получил Pro на 3 дня.")
    except Exception:
        pass
    try:
        await bot.send_document(
            user_id,
            FSInputFile(path, filename=public_name),
            caption=(
                f"✅ Фид готов. Задача #{job_id}\n"
                f"Файл: {public_name}\n\n"
                "Теперь его можно проверить или загрузить на нужную площадку."
            ),
        )
    finally:
        await safe_unlink(path)


async def _run_import_job(bot: Bot, job_id: int, user_id: int, payload: dict) -> None:
    file_path = Path(payload["path"])
    try:
        plan = await get_user_plan(user_id)
        max_rows = min(settings.max_import_rows, int(plan["import_rows_limit"]))
        result = parse_table(file_path, max_rows=max_rows)
        if not result.products:
            errors = "\n".join(result.errors[:10]) if result.errors else "Товары не найдены."
            raise RuntimeError(errors)

        ok, reason = await can_import_rows(user_id, len(result.products))
        if not ok:
            raise RuntimeError(reason)

        count = await bulk_upsert_products(result.products)
        await log_change(user_id, "excel_import", "products", str(count), f"Импорт Excel/CSV: {count} товаров")
        await set_job_status(job_id, "done")

        warn = ""
        if result.errors:
            warn = "\n\n⚠️ Предупреждения/пропущенные строки:\n" + "\n".join(result.errors[:8])
            if len(result.errors) > 8:
                warn += f"\n…и ещё {len(result.errors) - 8} ошибок"

        try:
            rewarded = await try_reward_referral(user_id, "import")
            if rewarded:
                await bot.send_message(user_id, "🎁 Ваше первое полезное действие засчитано. Пригласивший получил Pro на 3 дня.")
        except Exception:
            pass

        await bot.send_message(
            user_id,
            f"✅ Импорт готов. Задача #{job_id}\n\n"
            f"Добавлено/обновлено товаров: <b>{count}</b>{warn}",
            parse_mode="HTML",
        )
    finally:
        try:
            file_path.unlink(missing_ok=True)
        except Exception:
            pass


async def _run_xml_import_job(bot: Bot, job_id: int, user_id: int, payload: dict) -> None:
    file_path = Path(payload["path"])
    filename = payload.get("filename", file_path.name)
    try:
        plan = await get_user_plan(user_id)
        max_rows = min(settings.max_import_rows, int(plan["import_rows_limit"]))
        meta, products, errors = parse_xml_yml_feed(file_path, max_rows=max_rows)
        if not products:
            raise RuntimeError("В фиде не найдены товары. " + ("; ".join(errors[:5]) if errors else ""))

        ok, reason = await can_import_rows(user_id, len(products))
        if not ok:
            raise RuntimeError(reason)

        backup = await create_backup_xlsx()
        for c in meta.get("categories", [])[:500]:
            await upsert_category(c["external_id"], c["name"], c.get("parent_id") or None)
        store = meta.get("store", {})
        update = {k: v for k, v in store.items() if v and k in {"name", "company", "url", "currency"}}
        if update:
            await update_store(**update)

        count = await bulk_upsert_products(products)
        await log_change(user_id, "xml_import", "products", str(count), f"Импорт XML/YML {filename}: {count} товаров")
        await set_job_status(job_id, "done")

        warn = ""
        if errors:
            warn = "\n\n⚠️ Предупреждения:\n" + "\n".join(errors[:8])
            if len(errors) > 8:
                warn += f"\n…и ещё {len(errors) - 8}"

        try:
            rewarded = await try_reward_referral(user_id, "import")
            if rewarded:
                await bot.send_message(user_id, "🎁 Ваше первое полезное действие засчитано. Пригласивший получил Pro на 3 дня.")
        except Exception:
            pass

        await bot.send_message(
            user_id,
            f"✅ XML/YML импортирован. Задача #{job_id}\n\n"
            f"Файл: <b>{h(filename)}</b>\n"
            f"Товаров добавлено/обновлено: <b>{count}</b>\n"
            f"Категорий найдено: <b>{len(meta.get('categories', []))}</b>\n"
            f"Магазин из фида: <b>{h(store.get('name') or 'не найден')}</b>{h(warn)}",
            parse_mode="HTML",
        )
        try:
            await bot.send_document(
                user_id,
                FSInputFile(backup, filename=public_export_filename("backup", Path(backup).suffix)),
                caption="💾 Backup товаров до импорта XML/YML",
            )
        finally:
            await safe_unlink(backup)
    finally:
        try:
            file_path.unlink(missing_ok=True)
        except Exception:
            pass
