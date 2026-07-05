from aiogram import Router, F
from aiogram.filters import Command
from aiogram.types import CallbackQuery, Message

from app.database import history_text
from app.keyboards import history_menu
from app.utils.telegram import edit_or_send

router = Router()


@router.callback_query(F.data == "history:menu")
async def history_menu_cb(call: CallbackQuery):
    await edit_or_send(call, await history_text(call.from_user.id), reply_markup=history_menu(), parse_mode="HTML")
    await call.answer()


@router.message(Command("history"))
async def history_cmd(message: Message):
    await message.answer(await history_text(message.from_user.id), reply_markup=history_menu(), parse_mode="HTML")
