from aiogram import Router, F
from aiogram.filters import Command
from aiogram.types import CallbackQuery, Message

from app.database import grant_plan, log_activity, plan_text, plans_text
from app.keyboards import plans_menu, main_menu
from app.config import settings
from app.utils.telegram import edit_or_send

router = Router()


@router.message(Command("plans"))
async def plans_cmd(message: Message):
    await message.answer(plans_text(), reply_markup=plans_menu(), parse_mode="HTML")


@router.message(Command("myplan"))
async def myplan_cmd(message: Message):
    await message.answer(await plan_text(message.from_user.id), reply_markup=plans_menu(), parse_mode="HTML")


@router.callback_query(F.data == "plans:menu")
@router.callback_query(F.data == "plans:all")
async def plans_callback(call: CallbackQuery):
    await edit_or_send(call, plans_text(), reply_markup=plans_menu(), parse_mode="HTML")
    await call.answer()


@router.callback_query(F.data == "plans:my")
async def my_plan_callback(call: CallbackQuery):
    await edit_or_send(call, await plan_text(call.from_user.id), reply_markup=plans_menu(), parse_mode="HTML")
    await call.answer()


@router.message(Command("grant"))
async def grant_cmd(message: Message):
    if message.from_user.id not in settings.admin_ids:
        await message.answer("⛔ Команда доступна только админу.")
        return
    parts = (message.text or "").split()
    if len(parts) != 4:
        await message.answer(
            "Формат команды:\n"
            "<code>/grant USER_ID pro 30</code>\n\n"
            "Тарифы: <code>free</code>, <code>pro</code>, <code>business</code>",
            parse_mode="HTML",
        )
        return
    try:
        user_id = int(parts[1])
        plan = parts[2].lower().strip()
        days = int(parts[3])
        await grant_plan(user_id, plan, days)
        await log_activity(message.from_user.id, "admin_grant", f"{user_id} {plan} {days}")
        await message.answer(f"✅ Пользователю <code>{user_id}</code> выдан тариф <b>{plan}</b> на <b>{days}</b> дней.", parse_mode="HTML")
    except Exception as e:
        await message.answer(f"❌ Не получилось выдать тариф: {e}")
