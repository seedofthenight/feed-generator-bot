from aiogram import Router, F
from aiogram.filters import Command
from aiogram.fsm.context import FSMContext
from aiogram.types import CallbackQuery, Message

from app.config import settings
from app.database import (
    PLANS,
    create_payment_request,
    get_payment_request,
    grant_plan,
    log_activity,
    payment_requests_text,
    set_payment_status,
)
from app.keyboards import payment_plan_menu, payment_duration_menu, payment_confirm_menu, plans_menu, main_menu
from app.states import PaymentState
from app.utils.telegram import edit_or_send

router = Router()


def _pay_text(plan: str, days: int | None = None) -> str:
    p = PLANS[plan]
    days = int(days or settings.payment_days_default)
    return (
        f"💳 <b>Оплата тарифа {p['label']}</b>\n\n"
        f"Стоимость: <b>{p['price']}</b>\n"
        f"Срок: <b>{days} дней</b>\n\n"
        "<b>Реквизиты:</b>\n"
        f"{settings.kaspi_payment_text}\n\n"
        "После оплаты нажмите кнопку ниже и отправьте чек скрином, фото или документом.\n"
        "Админ проверит оплату и выдаст тариф вручную."
    )


@router.callback_query(F.data == "plans:pay")
async def pay_menu(call: CallbackQuery):
    await edit_or_send(
        call,
        "💳 <b>Оплата тарифа</b>\n\n"
        "Пока оплата работает вручную через Kaspi/перевод.\n"
        "Выберите тариф, бот покажет реквизиты и попросит отправить чек.",
        reply_markup=payment_plan_menu(),
        parse_mode="HTML",
    )
    await call.answer()


@router.callback_query(F.data.startswith("payment:select:"))
async def payment_select(call: CallbackQuery):
    plan = call.data.split(":")[-1]
    if plan not in {"pro", "business"}:
        await call.answer("Этот тариф нельзя оплатить", show_alert=True)
        return
    await edit_or_send(
        call,
        f"💳 <b>Оплата тарифа {PLANS[plan]['label']}</b>\n\nВыбери срок подписки. Если подписка уже активна, новые дни прибавятся к текущей дате окончания.",
        reply_markup=payment_duration_menu(plan),
        parse_mode="HTML",
    )
    await call.answer()


@router.callback_query(F.data.startswith("payment:duration:"))
async def payment_duration(call: CallbackQuery):
    _, _, plan, days_raw = call.data.split(":")
    if plan not in {"pro", "business"}:
        await call.answer("Неизвестный тариф", show_alert=True)
        return
    days = int(days_raw)
    await edit_or_send(call, _pay_text(plan, days), reply_markup=payment_confirm_menu(plan, days), parse_mode="HTML")
    await call.answer()


@router.callback_query(F.data.startswith("payment:receipt:"))
async def payment_receipt_start(call: CallbackQuery, state: FSMContext):
    parts = call.data.split(":")
    plan = parts[2] if len(parts) >= 3 else "pro"
    days = int(parts[3]) if len(parts) >= 4 and parts[3].isdigit() else settings.payment_days_default
    if plan not in {"pro", "business"}:
        await call.answer("Неизвестный тариф", show_alert=True)
        return
    await state.set_state(PaymentState.waiting_receipt)
    await state.update_data(plan=plan, days=days)
    await edit_or_send(
        call,
        "✅ <b>Отправьте чек оплаты</b>\n\n"
        "Можно отправить:\n"
        "• скриншот\n"
        "• фото\n"
        "• PDF/документ\n"
        "• текстом номер перевода/комментарий\n\n"
        "После этого я создам заявку для админа.",
        parse_mode="HTML",
    )
    await call.answer()


@router.message(PaymentState.waiting_receipt)
async def payment_receipt_receive(message: Message, state: FSMContext):
    data = await state.get_data()
    plan = data.get("plan", "pro")
    days = int(data.get("days") or settings.payment_days_default)
    receipt_type = "text"
    receipt_info = ""
    if message.photo:
        receipt_type = "photo"
        receipt_info = message.photo[-1].file_id
    elif message.document:
        receipt_type = "document"
        receipt_info = message.document.file_id
    elif message.text:
        receipt_type = "text"
        receipt_info = message.text[:400]
    else:
        receipt_type = "other"
        receipt_info = "receipt sent"

    req_id = await create_payment_request(
        message.from_user.id,
        plan,
        days,
        receipt_type,
        receipt_info,
    )
    await log_activity(message.from_user.id, "payment_request", f"#{req_id} {plan}")
    await state.clear()

    await message.answer(
        f"✅ Заявка на оплату создана.\n\n"
        f"Номер заявки: <b>#{req_id}</b>\n"
        f"Тариф: <b>{PLANS[plan]['label']}</b> на <b>{days}</b> дней\n\n"
        "Админ проверит оплату и выдаст тариф. Обычно это делается вручную.",
        reply_markup=main_menu(message.from_user.id),
        parse_mode="HTML",
    )

    caption = (
        f"💳 Новая заявка на оплату <b>#{req_id}</b>\n\n"
        f"Пользователь: <code>{message.from_user.id}</code>\n"
        f"Тариф: <b>{plan}</b> на <b>{days}</b> дней\n\n"
        f"Подтвердить: <code>/approve {req_id}</code>\n"
        f"Отклонить: <code>/reject {req_id} причина</code>\n"
        f"Повторно открыть чек: <code>/payment {req_id}</code>"
    )
    for admin_id in settings.admin_ids:
        try:
            if receipt_type == "photo":
                await message.bot.send_photo(admin_id, photo=receipt_info, caption=caption, parse_mode="HTML")
            elif receipt_type == "document":
                await message.bot.send_document(admin_id, document=receipt_info, caption=caption, parse_mode="HTML")
            else:
                await message.bot.send_message(admin_id, caption + f"\n\nЧек текстом:\n<code>{receipt_info}</code>", parse_mode="HTML")
        except Exception:
            pass


@router.message(Command("payments"))
async def payments_cmd(message: Message):
    if message.from_user.id not in settings.admin_ids:
        await message.answer("⛔ Команда доступна только админу.")
        return
    await message.answer(await payment_requests_text(), parse_mode="HTML")


@router.callback_query(F.data == "payment:admin:list")
async def payments_admin_cb(call: CallbackQuery):
    if call.from_user.id not in settings.admin_ids:
        await call.answer("⛔ Нет доступа", show_alert=True)
        return
    await edit_or_send(call, await payment_requests_text(), parse_mode="HTML")
    await call.answer()


@router.message(Command("payment"))
async def payment_view_cmd(message: Message):
    if message.from_user.id not in settings.admin_ids:
        await message.answer("⛔ Команда доступна только админу.")
        return
    parts = (message.text or "").split()
    if len(parts) != 2:
        await message.answer("Формат: <code>/payment ID</code>", parse_mode="HTML")
        return
    try:
        payment_id = int(parts[1])
        req = await get_payment_request(payment_id)
        if not req:
            await message.answer("❌ Заявка не найдена.")
            return
        caption = (
            f"💳 Заявка на оплату <b>#{payment_id}</b>\n\n"
            f"Пользователь: <code>{req['user_id']}</code>\n"
            f"Тариф: <b>{req['plan']}</b> на <b>{req['days']}</b> дн.\n"
            f"Статус: <b>{req['status']}</b>\n\n"
            f"Подтвердить: <code>/approve {payment_id}</code>\n"
            f"Отклонить: <code>/reject {payment_id} причина</code>"
        )
        receipt_type = req["receipt_type"] or "text"
        receipt_info = req["receipt_info"] or ""
        if receipt_type == "photo":
            await message.answer_photo(receipt_info, caption=caption, parse_mode="HTML")
        elif receipt_type == "document":
            await message.answer_document(receipt_info, caption=caption, parse_mode="HTML")
        else:
            await message.answer(caption + f"\n\nЧек текстом:\n<code>{receipt_info}</code>", parse_mode="HTML")
    except Exception as e:
        await message.answer(f"❌ Не получилось открыть заявку: {e}")


@router.message(Command("approve"))
async def approve_cmd(message: Message):
    if message.from_user.id not in settings.admin_ids:
        await message.answer("⛔ Команда доступна только админу.")
        return
    parts = (message.text or "").split()
    if len(parts) not in {2, 3}:
        await message.answer("Формат: <code>/approve PAYMENT_ID</code> или <code>/approve PAYMENT_ID 30</code>", parse_mode="HTML")
        return
    try:
        payment_id = int(parts[1])
        req = await get_payment_request(payment_id)
        if not req:
            await message.answer("❌ Заявка не найдена.")
            return
        if req["status"] != "pending":
            await message.answer(f"⚠️ Заявка #{payment_id} уже обработана: <b>{req['status']}</b>.", parse_mode="HTML")
            return
        days = int(parts[2]) if len(parts) == 3 else int(req["days"] or settings.payment_days_default)
        await grant_plan(int(req["user_id"]), req["plan"], days)
        await set_payment_status(payment_id, "approved", f"approved by {message.from_user.id}")
        await log_activity(message.from_user.id, "payment_approve", f"#{payment_id}")
        await message.answer(
            f"✅ Заявка <b>#{payment_id}</b> подтверждена.\n"
            f"Пользователю <code>{req['user_id']}</code> выдан <b>{req['plan']}</b> на <b>{days}</b> дней.",
            parse_mode="HTML",
        )
        try:
            await message.bot.send_message(
                int(req["user_id"]),
                f"✅ Оплата подтверждена!\n\nТариф <b>{PLANS[req['plan']]['label']}</b> активирован на <b>{days}</b> дней.",
                parse_mode="HTML",
                reply_markup=plans_menu(),
            )
        except Exception:
            pass
    except Exception as e:
        await message.answer(f"❌ Ошибка подтверждения: {e}")


@router.message(Command("reject"))
async def reject_cmd(message: Message):
    if message.from_user.id not in settings.admin_ids:
        await message.answer("⛔ Команда доступна только админу.")
        return
    parts = (message.text or "").split(maxsplit=2)
    if len(parts) < 2:
        await message.answer("Формат: <code>/reject PAYMENT_ID причина</code>", parse_mode="HTML")
        return
    try:
        payment_id = int(parts[1])
        reason = parts[2] if len(parts) >= 3 else "Оплата не подтверждена"
        req = await get_payment_request(payment_id)
        if not req:
            await message.answer("❌ Заявка не найдена.")
            return
        if req["status"] != "pending":
            await message.answer(f"⚠️ Заявка #{payment_id} уже обработана: <b>{req['status']}</b>.", parse_mode="HTML")
            return
        await set_payment_status(payment_id, "rejected", reason)
        await log_activity(message.from_user.id, "payment_reject", f"#{payment_id}")
        await message.answer(f"🛑 Заявка <b>#{payment_id}</b> отклонена.", parse_mode="HTML")
        try:
            await message.bot.send_message(
                int(req["user_id"]),
                f"🛑 Заявка на оплату <b>#{payment_id}</b> отклонена.\n\nПричина: {reason}",
                parse_mode="HTML",
                reply_markup=plans_menu(),
            )
        except Exception:
            pass
    except Exception as e:
        await message.answer(f"❌ Ошибка: {e}")
