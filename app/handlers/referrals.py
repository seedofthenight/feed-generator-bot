from aiogram import Router, F
from aiogram.filters import Command
from aiogram.types import CallbackQuery, Message

from app.database import create_referral, referral_stats, log_activity
from app.config import settings
from app.keyboards import ref_menu, main_menu
from app.utils.telegram import edit_or_send

router = Router()


def _bot_username_from_message(message_or_call) -> str:
    try:
        return settings.bot_username or message_or_call.bot.username or "CatalogFeedBot"
    except Exception:
        return settings.bot_username or "CatalogFeedBot"


async def _ref_text(user_id: int, bot_username: str) -> str:
    link = f"https://t.me/{bot_username}?start=ref_{user_id}"
    return (
        "🎁 <b>Реферальная программа</b>\n\n"
        "Пригласи человека по своей ссылке. Когда он впервые сделает полезное действие "
        "— импорт товаров или генерацию фида — ты получишь <b>Pro на 3 дня</b>.\n\n"
        "Ограничение: максимум <b>5 бонусов</b> на пользователя. Самого себя пригласить нельзя.\n\n"
        f"Твоя ссылка:\n<code>{link}</code>"
    )


@router.callback_query(F.data == "ref:menu")
async def ref_menu_cb(call: CallbackQuery):
    await edit_or_send(call, await _ref_text(call.from_user.id, _bot_username_from_message(call)), reply_markup=ref_menu(), parse_mode="HTML")
    await call.answer()


@router.callback_query(F.data == "ref:link")
@router.message(Command("ref"))
async def ref_link(event):
    user_id = event.from_user.id if event.from_user else 0
    text = await _ref_text(user_id, _bot_username_from_message(event))
    if isinstance(event, CallbackQuery):
        await edit_or_send(event, text, reply_markup=ref_menu(), parse_mode="HTML")
        await event.answer()
    else:
        await event.answer(text, reply_markup=ref_menu(), parse_mode="HTML")
    await log_activity(user_id, "ref_link", "")


@router.callback_query(F.data == "ref:stats")
@router.message(Command("refstats"))
async def ref_stats(event):
    user_id = event.from_user.id if event.from_user else 0
    s = await referral_stats(user_id)
    text = (
        "📊 <b>Статистика рефералов</b>\n\n"
        f"Всего приглашений: <b>{s['total']}</b>\n"
        f"Ожидают действия друга: <b>{s['pending']}</b>\n"
        f"Бонусов получено: <b>{s['rewarded']}/5</b>\n"
        f"Отклонено/лимит: <b>{s['rejected']}</b>\n\n"
        "Бонус выдаётся после первого импорта или генерации фида приглашённым пользователем."
    )
    if isinstance(event, CallbackQuery):
        await edit_or_send(event, text, reply_markup=ref_menu(), parse_mode="HTML")
        await event.answer()
    else:
        await event.answer(text, reply_markup=ref_menu(), parse_mode="HTML")


@router.callback_query(F.data == "ref:info")
async def ref_info(call: CallbackQuery):
    await edit_or_send(
        call,
        "ℹ️ <b>Как работает рефералка</b>\n\n"
        "1. Ты отправляешь другу свою ссылку.\n"
        "2. Друг впервые запускает бота по этой ссылке.\n"
        "3. Бот запоминает приглашение.\n"
        "4. Когда друг импортирует товары или сгенерирует фид, тебе начисляется <b>Pro на 3 дня</b>.\n\n"
        "Так мы защищаемся от пустых аккаунтов и выдаём бонус за реального пользователя.",
        reply_markup=ref_menu(),
        parse_mode="HTML",
    )
    await call.answer()
