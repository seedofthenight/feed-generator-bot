from aiogram import Router, F
from aiogram.filters import CommandStart, Command
from aiogram.types import Message, CallbackQuery

from app.utils.telegram import edit_or_send
from app.keyboards import main_menu, more_menu
from app.utils.text import h
from app.database import get_current_store, PLATFORMS, create_referral

router = Router()


async def _menu_text() -> str:
    s = await get_current_store()
    url = str(s["url"] or "").strip()
    is_default_url = url in {"https://example.kz", "https://example.com"} or "example." in url
    site_line = (
        "⚠️ Сайт: <b>не настроен</b>\n"
        if is_default_url
        else f"🌐 Сайт: {h(url)}\n"
    )
    setup_hint = (
        "\n⚠️ Настрой магазин, чтобы фиды содержали правильные ссылки.\n"
        if is_default_url
        else ""
    )
    return (
        "🤖 <b>Генератор товарных фидов</b>\n\n"
        f"🏪 Магазин: <b>{h(s['name'])}</b>\n"
        f"{site_line}"
        f"💱 Валюта: <b>{h(s['currency'])}</b>\n"
        f"🛒 Площадка: <b>{h(PLATFORMS.get(s['platform'], s['platform']))}</b>\n"
        f"{setup_hint}\n"
        "Выбери главное действие кнопками ниже. Остальные функции — в ⚙️ Настройки и ещё."
    )


@router.message(CommandStart(deep_link=True))
async def start_deeplink(message: Message, command):
    args = command.args or ""
    if args.startswith("ref_"):
        try:
            referrer_id = int(args.replace("ref_", "", 1))
            ok, status = await create_referral(referrer_id, message.from_user.id)
            if ok:
                await message.answer("🎁 Вы пришли по приглашению. Когда вы импортируете товары или сгенерируете фид, пригласивший получит Pro на 3 дня.")
        except Exception:
            pass
    await message.answer(await _menu_text(), reply_markup=main_menu(message.from_user.id), parse_mode="HTML")


@router.message(CommandStart())
@router.message(Command("menu"))
async def start(message: Message):
    await message.answer(await _menu_text(), reply_markup=main_menu(message.from_user.id), parse_mode="HTML")


@router.callback_query(F.data == "menu:main")
async def main_callback(call: CallbackQuery):
    await edit_or_send(call, await _menu_text(), reply_markup=main_menu(call.from_user.id), parse_mode="HTML")
    await call.answer()


@router.callback_query(F.data == "more:menu")
async def more_callback(call: CallbackQuery):
    await edit_or_send(
        call,
        "⚙️ <b>Настройки и ещё</b>\n\nЗдесь лежат редкие действия: магазины, поиск, тарифы, история, backup, поддержка и админка.",
        reply_markup=more_menu(call.from_user.id),
        parse_mode="HTML",
    )
    await call.answer()
