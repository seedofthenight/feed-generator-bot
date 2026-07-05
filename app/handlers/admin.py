from aiogram import Router, F
from aiogram.filters import Command
from aiogram.types import CallbackQuery, Message

from app.database import get_activity_summary, get_admin_stats, list_recent_users, log_activity, errors_text, get_referral_admin_stats
from app.keyboards import admin_menu, back_main
from app.utils.telegram import edit_or_send

router = Router()


def _user_label(u) -> str:
    username = f"@{u['username']}" if u['username'] else "без username"
    name = " ".join(x for x in [u['first_name'], u['last_name']] if x).strip() or "без имени"
    return f"{username} · {name}"


async def _stats_text() -> str:
    s = await get_admin_stats()
    activity = await get_activity_summary()
    lines = [
        "👑 <b>Админ-панель</b>\n",
        "📊 <b>Статистика</b>",
        f"👥 Пользователей всего: <b>{s['users_total']}</b>",
        f"🟢 Активны за 24 часа: <b>{s['users_24h']}</b>",
        f"📅 Активны за 7 дней: <b>{s['users_7d']}</b>",
        f"📦 Товаров в базе: <b>{s['products_total']}</b>",
        "",
        "🕘 <b>Задачи</b>",
        f"Всего: <b>{s['jobs_total']}</b>",
        f"⏳ В очереди: <b>{s['jobs_queued']}</b>",
        f"⚙️ Выполняются: <b>{s['jobs_running']}</b>",
        f"✅ Готово: <b>{s['jobs_done']}</b>",
        f"❌ Ошибки: <b>{s['jobs_error']}</b>",
        f"📥 Импортов: <b>{s['imports_total']}</b>",
        f"📄 Генераций фида: <b>{s['feeds_total']}</b>",
    ]
    try:
        refs = await get_referral_admin_stats()
        lines.append("\n🎁 <b>Рефералы и ошибки</b>")
        lines.append(f"Рефералов всего: <b>{refs['refs_total']}</b>")
        lines.append(f"Ожидают действия: <b>{refs['refs_pending']}</b>")
        lines.append(f"Бонусов выдано: <b>{refs['refs_rewarded']}</b>")
        lines.append(f"Ошибок в логе: <b>{refs['errors_total']}</b>")
    except Exception:
        pass

    if activity:
        lines.append("\n🔥 <b>Популярные действия за 7 дней</b>")
        for row in activity:
            lines.append(f"• {row['action']}: <b>{row['cnt']}</b>")
    return "\n".join(lines)


@router.message(Command("admin"))
@router.message(Command("admin_stats"))
async def admin_command(message: Message):
    await log_activity(message.from_user.id, "admin_open", "command")
    await message.answer(await _stats_text(), reply_markup=admin_menu(), parse_mode="HTML")


@router.callback_query(F.data == "admin:menu")
@router.callback_query(F.data == "admin:stats")
async def admin_stats(call: CallbackQuery):
    await log_activity(call.from_user.id, "admin_open", call.data or "")
    await edit_or_send(call, await _stats_text(), reply_markup=admin_menu(), parse_mode="HTML")
    await call.answer()


@router.callback_query(F.data == "admin:users")
async def admin_users(call: CallbackQuery):
    await log_activity(call.from_user.id, "admin_users", "")
    rows = await list_recent_users(20)
    if not rows:
        text = "👥 <b>Пользователи</b>\n\nПока никого нет."
    else:
        lines = ["👥 <b>Последние пользователи</b>\n"]
        for i, u in enumerate(rows, start=1):
            admin = " 👑" if u["is_admin"] else ""
            blocked = " 🚫" if u["is_blocked"] else ""
            lines.append(
                f"{i}. <b>{_user_label(u)}</b>{admin}{blocked}\n"
                f"   ID: <code>{u['telegram_id']}</code> · план: {u['plan']}\n"
                f"   Был: {u['last_seen_at']} · сообщений: {u['messages_count']} · кнопок: {u['callbacks_count']}\n"
                f"   Задач: {u['jobs_count']}"
            )
        text = "\n\n".join(lines)
    await edit_or_send(call, text, reply_markup=admin_menu(), parse_mode="HTML")
    await call.answer()


@router.message(Command("errors"))
async def errors_cmd(message: Message):
    await message.answer(await errors_text(15), parse_mode="HTML")

@router.callback_query(F.data == "admin:errors")
async def errors_cb(call: CallbackQuery):
    await edit_or_send(call, await errors_text(15), reply_markup=admin_menu(), parse_mode="HTML")
    await call.answer()
