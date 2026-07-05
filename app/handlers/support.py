from aiogram import Router, F
from aiogram.filters import Command
from aiogram.types import CallbackQuery, Message

from app.config import settings
from app.keyboards import support_menu
from app.utils.telegram import edit_or_send

router = Router()


def support_text() -> str:
    username = (settings.support_username or "").strip()
    contact = f"{username}" if username else "администратор бота"
    return (
        "💬 <b>Поддержка</b>\n\n"
        "Сюда можно обращаться, если:\n"
        "• не импортируется Excel/CSV\n"
        "• фид не проходит проверку\n"
        "• нужна настройка под Kaspi/Yandex/Google\n"
        "• нужно подтвердить оплату тарифа\n\n"
        f"Контакт поддержки: <b>{contact}</b>\n\n"
        "Совет: сразу отправляйте скрин ошибки, файл или пример товара — так быстрее разберёмся."
    )


@router.message(Command("support"))
async def support_cmd(message: Message):
    await message.answer(support_text(), reply_markup=support_menu(), parse_mode="HTML")


@router.callback_query(F.data == "support:menu")
async def support_cb(call: CallbackQuery):
    await edit_or_send(call, support_text(), reply_markup=support_menu(), parse_mode="HTML")
    await call.answer()
