from aiogram import Router, F
from aiogram.types import CallbackQuery

from app.database import list_user_jobs, count_jobs_before
from app.keyboards import jobs_menu
from app.services.task_queue import status_label
from app.utils.telegram import edit_or_send

router = Router()


@router.callback_query(F.data == "jobs:list")
async def jobs_list(call: CallbackQuery):
    user_id = call.from_user.id if call.from_user else 0
    rows = await list_user_jobs(user_id, limit=10)

    if not rows:
        text = (
            "🕘 <b>Мои задачи</b>\n\n"
            "Пока задач нет. Когда ты запустишь импорт или генерацию фида, они появятся здесь."
        )
    else:
        lines = ["🕘 <b>Мои задачи</b>\n"]
        for j in rows:
            extra = ""
            if j["status"] == "queued":
                pos = await count_jobs_before(j["id"]) + 1
                extra = f" · очередь №{pos}"
            elif j["status"] == "error" and j["error"]:
                err = str(j["error"])
                if len(err) > 80:
                    err = err[:80] + "…"
                extra = f"\n   Ошибка: {err}"
            elif j["status"] == "done" and j["result_path"]:
                extra = f"\n   Файл: {j['result_path'].split('/')[-1]}"

            lines.append(
                f"#{j['id']} — <b>{j['title']}</b>\n"
                f"   {status_label(j['status'])}{extra}\n"
            )
        text = "\n".join(lines)

    await edit_or_send(call, text, reply_markup=jobs_menu(), parse_mode="HTML")
    await call.answer()
