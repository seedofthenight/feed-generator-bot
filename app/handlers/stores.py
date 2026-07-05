from aiogram import Router, F
from aiogram.fsm.context import FSMContext
from aiogram.types import CallbackQuery, Message

from app.database import list_my_stores, create_user_store, switch_user_store, delete_user_store, get_current_store
from app.keyboards import store_list_menu, store_actions_menu, main_menu
from app.states import StoreState
from app.utils.telegram import edit_or_send
from app.utils.text import h

router = Router()


async def _stores_text(user_id: int) -> tuple[str, object]:
    stores, active_id = await list_my_stores(user_id)
    lines = [
        "🏪 <b>Мои магазины</b>",
        "",
        "Здесь можно вести несколько проектов отдельно: товары, категории, площадка и валюта у каждого магазина свои.",
        "",
    ]
    if not stores:
        lines.append("Пока магазинов нет. Нажми «Добавить магазин».")
    else:
        for s in stores:
            mark = "✅" if int(s["id"]) == int(active_id or 0) else "▫️"
            lines.append(f"{mark} <b>{h(s['name'])}</b> — {h(s['platform'])} — {h(s['currency'])}")
    return "\n".join(lines), store_list_menu(stores, active_id)


@router.callback_query(F.data == "stores:menu")
async def stores_menu_cb(call: CallbackQuery):
    text, kb = await _stores_text(call.from_user.id)
    await edit_or_send(call, text, reply_markup=kb, parse_mode="HTML")
    await call.answer()


@router.callback_query(F.data.startswith("stores:view:"))
async def store_view(call: CallbackQuery):
    store_id = int(call.data.split(":")[-1])
    stores, active_id = await list_my_stores(call.from_user.id)
    store = next((s for s in stores if int(s["id"]) == store_id), None)
    if not store:
        await call.answer("Магазин не найден", show_alert=True)
        return
    is_active = int(active_id or 0) == store_id
    text = (
        f"🏪 <b>{h(store['name'])}</b>\n\n"
        f"Статус: {'✅ активный' if is_active else 'не активный'}\n"
        f"Компания: <b>{h(store['company'])}</b>\n"
        f"Сайт: {h(store['url'])}\n"
        f"Страна: <b>{h(store['country'])}</b>\n"
        f"Валюта: <b>{h(store['currency'])}</b>\n"
        f"Площадка: <b>{h(store['platform'])}</b>\n\n"
        "Все операции с товарами идут по активному магазину."
    )
    await edit_or_send(call, text, reply_markup=store_actions_menu(store_id, is_active), parse_mode="HTML")
    await call.answer()


@router.callback_query(F.data == "stores:add")
async def store_add_start(call: CallbackQuery, state: FSMContext):
    await state.set_state(StoreState.name)
    await edit_or_send(
        call,
        "➕ <b>Новый магазин</b>\n\nВведите название магазина.\n\nПримеры:\n• <code>FL20</code>\n• <code>Kaspi Shop</code>\n• <code>ЖД-комплектующие</code>",
        parse_mode="HTML",
    )
    await call.answer()


@router.message(StoreState.name, F.text)
async def store_add_save(message: Message, state: FSMContext):
    name = (message.text or "").strip()
    if not name:
        await message.answer("❌ Название не может быть пустым.")
        return
    store_id = await create_user_store(message.from_user.id, name)
    await state.clear()
    await message.answer(
        f"✅ Магазин <b>{h(name)}</b> создан и выбран активным.\n\nТеперь можно настроить сайт, валюту и площадку в ⚙️ Магазин/площадка.",
        reply_markup=main_menu(message.from_user.id),
        parse_mode="HTML",
    )


@router.callback_query(F.data.startswith("stores:switch:"))
async def store_switch(call: CallbackQuery):
    store_id = int(call.data.split(":")[-1])
    ok = await switch_user_store(call.from_user.id, store_id)
    if not ok:
        await call.answer("Магазин не найден", show_alert=True)
        return
    s = await get_current_store()
    await edit_or_send(call, f"✅ Активный магазин: <b>{h(s['name'])}</b>", reply_markup=main_menu(call.from_user.id), parse_mode="HTML")
    await call.answer()


@router.callback_query(F.data.startswith("stores:delete:"))
async def store_delete_ask(call: CallbackQuery):
    store_id = int(call.data.split(":")[-1])
    stores, _ = await list_my_stores(call.from_user.id)
    store = next((s for s in stores if int(s["id"]) == store_id), None)
    if not store:
        await call.answer("Магазин не найден", show_alert=True)
        return
    from aiogram.utils.keyboard import InlineKeyboardBuilder
    kb = InlineKeyboardBuilder()
    kb.button(text="✅ Да, удалить", callback_data=f"stores:delete_confirm:{store_id}")
    kb.button(text="❌ Отмена", callback_data=f"stores:view:{store_id}")
    kb.adjust(1)
    await edit_or_send(
        call,
        f"🗑 <b>Удалить магазин?</b>\n\n{h(store['name'])}\n\nБудут удалены товары и категории этого магазина. Это действие нельзя отменить без backup.",
        reply_markup=kb.as_markup(),
        parse_mode="HTML",
    )
    await call.answer()


@router.callback_query(F.data.startswith("stores:delete_confirm:"))
async def store_delete_confirm(call: CallbackQuery):
    store_id = int(call.data.split(":")[-1])
    ok, msg = await delete_user_store(call.from_user.id, store_id)
    if not ok:
        await call.answer(msg, show_alert=True)
        return
    await edit_or_send(call, "✅ " + msg, reply_markup=main_menu(call.from_user.id))
    await call.answer()
