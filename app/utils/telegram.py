from aiogram.exceptions import TelegramBadRequest
from aiogram.types import CallbackQuery, InlineKeyboardMarkup


async def edit_or_send(call: CallbackQuery, text: str, reply_markup: InlineKeyboardMarkup | None = None, parse_mode: str | None = None) -> None:
    """Edit callback message if possible; if it is a document/photo/caption message, send a new message.

    This prevents infinite loading on inline buttons attached to generated files.
    """
    try:
        if call.message:
            await call.message.edit_text(text, reply_markup=reply_markup, parse_mode=parse_mode)
            return
    except TelegramBadRequest:
        pass

    if call.message:
        await call.message.answer(text, reply_markup=reply_markup, parse_mode=parse_mode)
