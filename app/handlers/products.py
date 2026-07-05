from aiogram import Router, F
from aiogram.fsm.context import FSMContext
from aiogram.types import CallbackQuery, Message
from aiogram.utils.keyboard import InlineKeyboardBuilder

from app.utils.telegram import edit_or_send
from app.database import upsert_product, list_products, count_products, search_products, count_search_products, upsert_category, list_categories, get_current_store, can_add_products, get_product_by_id, update_product_field_by_id, delete_product_by_id
from app.keyboards import back_main, category_menu, availability_menu, main_menu, product_actions_menu, product_confirm_delete_menu
from app.states import ProductState, ProductEditState, CategoryState, SearchState
from app.utils.text import normalize_price, money, make_product_url, make_image_url, clean_url, h

router = Router()


# --- add product wizard, one field per message (12/12) ---


@router.callback_query(F.data == "product:add")
async def add_product_start(call: CallbackQuery, state: FSMContext):
    ok, reason = await can_add_products(call.from_user.id, 1)
    if not ok:
        await edit_or_send(call, "❌ " + reason, reply_markup=main_menu(call.from_user.id))
        await call.answer()
        return
    await state.clear()
    await state.set_state(ProductState.sku)
    await edit_or_send(
        call,
        "➕ <b>Добавление товара</b>\n\n"
        "1/12. Введите <b>SKU / артикул</b> товара.\n\n"
        "SKU — это уникальный код товара в магазине. По нему бот понимает, обновлять старый товар или добавить новый.\n\n"
        "Примеры:\n"
        "• <code>635</code>\n"
        "• <code>A-100</code>\n"
        "• <code>ICE-6500</code>\n\n"
        "Для твоих сайтов можно писать обычный ID товара, например <code>635</code>.",
        reply_markup=None,
        parse_mode="HTML",
    )
    await call.answer()


@router.message(ProductState.sku, F.text)
async def product_sku(message: Message, state: FSMContext):
    sku = (message.text or "").strip()[:50]
    if not sku:
        await message.answer("❌ SKU не может быть пустым. Напишите артикул, например <code>6500</code>.", parse_mode="HTML")
        return
    await state.update_data(sku=sku)
    await state.set_state(ProductState.name)
    await message.answer(
        "2/12. Введите <b>название товара</b>.\n\n"
        "Пиши так, как товар должен отображаться на сайте/площадке.\n\n"
        "Примеры:\n"
        "• <code>Валик серьговый Р65/Р50</code>\n"
        "• <code>Мороженое клубничное 100 г</code>",
        parse_mode="HTML",
    )


@router.message(ProductState.name, F.text)
async def product_name(message: Message, state: FSMContext):
    await state.update_data(name=message.text.strip())
    await state.set_state(ProductState.price)
    await message.answer(
        "3/12. Введите <b>цену</b> только числом.\n\n"
        "Без валюты, без слов, без пробелов.\n\n"
        "Правильно: <code>3000</code>\n"
        "Неправильно: <code>3000 тенге</code>, <code>3 000 ₽</code>\n\n"
        "Валюта берётся из настроек магазина: KZT/RUB/USD и т.д.",
        parse_mode="HTML",
    )


@router.message(ProductState.price, F.text)
async def product_price(message: Message, state: FSMContext):
    price = normalize_price(message.text)
    await state.update_data(price=price)
    await state.set_state(ProductState.category_id)
    cats = await list_categories()
    hint = ""
    if cats:
        hint = "\n\n<b>Категории:</b>\n" + "\n".join(f"<code>{h(c['external_id'])}</code> — {h(c['name'])}" for c in cats[:10])
    await message.answer(
        "4/12. Введите <b>ID категории</b>.\n\n"
        "Категория нужна, чтобы площадка понимала, к какому разделу относится товар.\n"
        "Если не знаешь — напиши <code>1</code>. Потом категорию можно переименовать в меню «Категории»."
        + hint,
        parse_mode="HTML",
    )


@router.message(ProductState.category_id, F.text)
async def product_category(message: Message, state: FSMContext):
    await state.update_data(category_id=message.text.strip() or "1")
    await state.set_state(ProductState.brand)
    await message.answer(
        "5/12. Введите <b>бренд / производителя</b>.\n\n"
        "Примеры:\n"
        "• <code>Veyes</code>\n"
        "• <code>ЛСК-НН</code>\n"
        "• <code>Без бренда</code>\n\n"
        "Если бренда нет — напиши: <code>Без бренда</code>",
        parse_mode="HTML",
    )


@router.message(ProductState.brand, F.text)
async def product_brand(message: Message, state: FSMContext):
    await state.update_data(brand=message.text.strip() or "Без бренда")
    await state.set_state(ProductState.model)
    await message.answer(
        "6/12. Введите <b>модель / модификацию</b>.\n\n"
        "Для техники это модель, для еды — вкус/вес, для ЖД-деталей — тип/марка.\n\n"
        "Примеры:\n"
        "• <code>Клубничное 100 г</code>\n"
        "• <code>Р65/Р50</code>\n"
        "• <code>Болт клеммный М22</code>\n\n"
        "Если не знаешь — можно повторить название товара.",
        parse_mode="HTML",
    )


@router.message(ProductState.model, F.text)
async def product_model(message: Message, state: FSMContext):
    await state.update_data(model=message.text.strip())
    await state.set_state(ProductState.description)
    await message.answer(
        "7/12. Введите <b>описание товара</b>.\n\n"
        "Лучше 1–3 нормальных предложения: что это, где используется, какая польза.\n\n"
        "Пример:\n"
        "<code>Клубничное мороженое с нежным сливочным вкусом. Подходит для розничной продажи и кафе.</code>\n\n"
        "Не пиши слишком коротко типа «норм товар» — площадки могут плохо принимать такие описания.",
        parse_mode="HTML",
    )


@router.message(ProductState.description, F.text)
async def product_desc(message: Message, state: FSMContext):
    await state.update_data(description=message.text.strip())
    await state.set_state(ProductState.url)
    await message.answer(
        "8/12. Введите <b>ссылку на товар</b>.\n\n"
        "Если товар уже есть на сайте — вставь ссылку.\n"
        "Если ссылки нет — напиши <code>-</code>, и бот сам сделает ссылку по шаблону:\n"
        "<code>site.com/products/item_SKU.html</code>",
        parse_mode="HTML",
    )


@router.message(ProductState.url, F.text)
async def product_url(message: Message, state: FSMContext):
    text = message.text.strip()
    data = await state.get_data()
    store = await get_current_store()
    url = "" if text == "-" else clean_url(text)
    if not url:
        url = make_product_url(store["url"], data["sku"])
    await state.update_data(url=url)
    await state.set_state(ProductState.image_url)
    await message.answer(
        "9/12. Введите <b>ссылку на фото товара</b>.\n\n"
        "Для Google/Meta/Yandex фото очень желательно.\n"
        "Если фото пока нет — напиши <code>-</code>, и бот сам сделает ссылку по шаблону:\n"
        "<code>site.com/products/images/prod_SKU.png</code>\n\n"
        "Важно: ссылка должна открываться в браузере, если это реальный фид для площадки.",
        parse_mode="HTML",
    )


@router.message(ProductState.image_url, F.text)
async def product_image(message: Message, state: FSMContext):
    text = message.text.strip()
    data = await state.get_data()
    store = await get_current_store()
    image_url = "" if text == "-" else clean_url(text)
    if not image_url:
        image_url = make_image_url(store["url"], data["sku"])
    await state.update_data(image_url=image_url)
    await state.set_state(ProductState.availability)
    await message.answer(
        "10/12. Выберите <b>наличие товара</b>.\n\n"
        "✅ В наличии — товар продаётся сейчас.\n"
        "❌ Нет — временно отсутствует.\n"
        "⏳ Предзаказ — можно заказать заранее.",
        reply_markup=availability_menu(),
        parse_mode="HTML",
    )


@router.callback_query(ProductState.availability, F.data.startswith("product:avail:"))
async def product_availability(call: CallbackQuery, state: FSMContext):
    await state.update_data(availability=call.data.split(":")[-1])
    await state.set_state(ProductState.stock)
    await edit_or_send(
        call,
        "11/12. Введите <b>остаток товара</b> числом.\n\n"
        "Примеры:\n"
        "• <code>1</code> — есть 1 штука\n"
        "• <code>10</code> — есть 10 штук\n"
        "• <code>999</code> — если точный остаток не важен\n\n"
        "Для Kaspi/маркетплейсов остаток может влиять на показ товара.",
        parse_mode="HTML",
    )
    await call.answer()


@router.message(ProductState.stock, F.text)
async def product_stock(message: Message, state: FSMContext):
    await state.update_data(stock=normalize_price(message.text) or 0)
    await state.set_state(ProductState.city_id)
    await message.answer(
        "12/12. Для <b>Kaspi</b> можно указать <b>cityId</b>.\n\n"
        "cityId — это ID города/склада в кабинете Kaspi.\n"
        "Если ты не делаешь Kaspi-фид или не знаешь cityId — напиши <code>-</code>.\n\n"
        "Для обычного YML/Google/CSV это поле можно пропустить.",
        parse_mode="HTML",
    )


@router.message(ProductState.city_id, F.text)
async def product_city(message: Message, state: FSMContext):
    city_id = message.text.strip()
    await state.update_data(city_id="" if city_id == "-" else city_id, pp1="yes", pp2="", pp3="", pp4="", pp5="", preorder="")
    data = await state.get_data()
    store = await get_current_store()
    await state.set_state(ProductState.confirm)
    text = (
        "✅ <b>Проверь товар перед сохранением</b>:\n\n"
        f"SKU: <code>{h(data['sku'])}</code>\n"
        f"Название: {h(data['name'])}\n"
        f"Цена: {money(data['price'], store['currency'])}\n"
        f"Категория: {h(data['category_id'])}\n"
        f"Бренд: {h(data['brand'])}\n"
        f"Модель: {h(data['model'])}\n"
        f"Наличие: {h(data['availability'])}\n"
        f"Остаток: {h(data['stock'])}\n\n"
        "Если всё нормально — нажми «Сохранить». Если ошибка — нажми «Отмена» и добавь товар заново."
    )
    kb = InlineKeyboardBuilder()
    kb.button(text="✅ Сохранить", callback_data="product:save")
    kb.button(text="❌ Отмена", callback_data="menu:main")
    kb.adjust(1)
    await message.answer(text, reply_markup=kb.as_markup(), parse_mode="HTML")


@router.callback_query(ProductState.confirm, F.data == "product:save")
async def product_save(call: CallbackQuery, state: FSMContext):
    ok, reason = await can_add_products(call.from_user.id, 1)
    if not ok:
        await edit_or_send(call, "❌ " + reason, reply_markup=main_menu(call.from_user.id))
        await call.answer()
        return
    data = await state.get_data()
    await upsert_product(data)
    await state.clear()
    await edit_or_send(call, "✅ Товар сохранён.", reply_markup=main_menu(call.from_user.id))
    await call.answer()


PRODUCTS_PER_PAGE = 10


def _products_page_keyboard(rows, page: int, total: int, prefix: str = "product:list"):
    kb = InlineKeyboardBuilder()
    for p in rows:
        title = f"{p['sku']} — {p['name']}"[:60]
        kb.button(text=title, callback_data=f"product:view:{p['id']}")
    pages = max(1, (total + PRODUCTS_PER_PAGE - 1) // PRODUCTS_PER_PAGE)
    if page > 1:
        kb.button(text="⬅️ Назад", callback_data=f"{prefix}:page:{page - 1}")
    if page < pages:
        kb.button(text="Вперёд ➡️", callback_data=f"{prefix}:page:{page + 1}")
    kb.button(text="🔍 Найти товар", callback_data="product:search")
    kb.button(text="➕ Добавить товар", callback_data="product:add")
    kb.button(text="🏠 Главное меню", callback_data="menu:main")
    kb.adjust(1)
    return kb.as_markup()


async def _show_products_page(call: CallbackQuery, page: int = 1):
    page = max(1, int(page or 1))
    total = await count_products()
    offset = (page - 1) * PRODUCTS_PER_PAGE
    rows = await list_products(PRODUCTS_PER_PAGE, offset)
    if not rows and page > 1:
        page = 1
        rows = await list_products(PRODUCTS_PER_PAGE, 0)
    if not rows:
        await edit_or_send(
            call,
            "📦 <b>Товары</b>\n\nПока товаров нет. Нажми «➕ Добавить товар» или «📥 Импорт Excel/CSV».",
            reply_markup=back_main(call.from_user.id),
            parse_mode="HTML",
        )
        return
    pages = max(1, (total + PRODUCTS_PER_PAGE - 1) // PRODUCTS_PER_PAGE)
    text = (
        "📦 <b>Все товары</b>\n\n"
        f"Всего товаров: <b>{total}</b>\n"
        f"Страница: <b>{page}/{pages}</b>\n\n"
        "Нажми на товар, чтобы открыть карточку и редактирование."
    )
    await edit_or_send(call, text, reply_markup=_products_page_keyboard(rows, page, total), parse_mode="HTML")


@router.callback_query(F.data == "product:list")
async def products_list(call: CallbackQuery):
    await _show_products_page(call, 1)
    await call.answer()


@router.callback_query(F.data.startswith("product:list:page:"))
async def products_list_page(call: CallbackQuery):
    page = int(call.data.split(":")[-1])
    await _show_products_page(call, page)
    await call.answer()


@router.callback_query(F.data == "product:search")
async def search_start(call: CallbackQuery, state: FSMContext):
    await state.set_state(SearchState.query)
    await edit_or_send(
        call,
        "🔍 <b>Поиск товара</b>\n\n"
        "Введите SKU, название или бренд.\n\n"
        "Примеры:\n"
        "• <code>635</code>\n"
        "• <code>валик</code>\n"
        "• <code>Veyes</code>",
        parse_mode="HTML",
    )
    await call.answer()


def _search_keyboard(rows, page: int, total: int):
    kb = InlineKeyboardBuilder()
    for p in rows:
        kb.button(text=f"{p['sku']} — {p['name']}"[:60], callback_data=f"product:view:{p['id']}")
    pages = max(1, (total + PRODUCTS_PER_PAGE - 1) // PRODUCTS_PER_PAGE)
    if page > 1:
        kb.button(text="⬅️ Назад", callback_data=f"product:search_page:{page - 1}")
    if page < pages:
        kb.button(text="Вперёд ➡️", callback_data=f"product:search_page:{page + 1}")
    kb.button(text="🔎 Новый поиск", callback_data="product:search")
    kb.button(text="📦 Все товары", callback_data="product:list")
    kb.button(text="🏠 Главное меню", callback_data="menu:main")
    kb.adjust(1)
    return kb.as_markup()


async def _send_search_results_message(message: Message, state: FSMContext, q: str, page: int = 1):
    page = max(1, int(page or 1))
    total = await count_search_products(q)
    rows = await search_products(q, PRODUCTS_PER_PAGE, (page - 1) * PRODUCTS_PER_PAGE)
    if not rows:
        await message.answer("🔍 Ничего не нашёл. Попробуй другой SKU, название, бренд или модель.", reply_markup=main_menu(message.from_user.id))
        return
    await state.update_data(product_search_query=q)
    pages = max(1, (total + PRODUCTS_PER_PAGE - 1) // PRODUCTS_PER_PAGE)
    text = (
        "🔍 <b>Результаты поиска</b>\n\n"
        f"Запрос: <code>{h(q)}</code>\n"
        f"Найдено: <b>{total}</b>\n"
        f"Страница: <b>{page}/{pages}</b>\n\n"
        "Нажми на товар, чтобы открыть карточку."
    )
    await message.answer(text, reply_markup=_search_keyboard(rows, page, total), parse_mode="HTML")


async def _edit_search_results(call: CallbackQuery, state: FSMContext, page: int = 1):
    data = await state.get_data()
    q = (data.get("product_search_query") or "").strip()
    if not q:
        await edit_or_send(call, "🔍 Поиск устарел. Нажми «Новый поиск» и введи запрос заново.", reply_markup=main_menu(call.from_user.id))
        return
    page = max(1, int(page or 1))
    total = await count_search_products(q)
    rows = await search_products(q, PRODUCTS_PER_PAGE, (page - 1) * PRODUCTS_PER_PAGE)
    pages = max(1, (total + PRODUCTS_PER_PAGE - 1) // PRODUCTS_PER_PAGE)
    text = (
        "🔍 <b>Результаты поиска</b>\n\n"
        f"Запрос: <code>{h(q)}</code>\n"
        f"Найдено: <b>{total}</b>\n"
        f"Страница: <b>{page}/{pages}</b>\n\n"
        "Нажми на товар, чтобы открыть карточку."
    )
    await edit_or_send(call, text, reply_markup=_search_keyboard(rows, page, total), parse_mode="HTML")


@router.message(SearchState.query, F.text)
async def search_do(message: Message, state: FSMContext):
    q = (message.text or "").strip()
    if not q:
        await message.answer("Введите SKU, название, бренд или модель.")
        return
    await _send_search_results_message(message, state, q, 1)


@router.callback_query(F.data.startswith("product:search_page:"))
async def search_page(call: CallbackQuery, state: FSMContext):
    page = int(call.data.split(":")[-1])
    await _edit_search_results(call, state, page)
    await call.answer()


# --- product card / view / edit single field / delete ---


async def _product_card_text(product) -> str:
    store = await get_current_store()
    return (
        "📦 <b>Карточка товара</b>\n\n"
        f"SKU: <code>{h(product['sku'])}</code>\n"
        f"Название: <b>{h(product['name'])}</b>\n"
        f"Цена: <b>{money(product['price'], store['currency'])}</b>\n"
        f"Категория: <code>{h(product['category_id'])}</code>\n"
        f"Бренд: <b>{h(product['brand'])}</b>\n"
        f"Модель: <b>{h(product['model'])}</b>\n"
        f"Наличие: <b>{h(product['availability'])}</b> | Остаток: <b>{h(product['stock'])}</b>\n"
        f"URL: {h(product['url'] or '—')}\n"
        f"Фото: {h(product['image_url'] or '—')}\n\n"
        f"Описание:\n{h((product['description'] or '—')[:700])}"
    )


@router.callback_query(F.data.startswith("product:view:"))
async def product_view(call: CallbackQuery):
    product_id = int(call.data.split(":")[-1])
    product = await get_product_by_id(product_id)
    if not product:
        await call.answer("Товар не найден", show_alert=True)
        return
    await edit_or_send(call, await _product_card_text(product), reply_markup=product_actions_menu(product_id), parse_mode="HTML")
    await call.answer()


_FIELD_LABELS = {
    "price": "цену",
    "name": "название",
    "description": "описание",
    "image_url": "ссылку на фото",
    "url": "ссылку на товар",
    "brand": "бренд",
    "model": "модель",
    "stock": "остаток",
}


@router.callback_query(F.data.startswith("product:edit:"))
async def product_edit_start(call: CallbackQuery, state: FSMContext):
    _, _, product_id, field = call.data.split(":", 3)
    product = await get_product_by_id(int(product_id))
    if not product:
        await call.answer("Товар не найден", show_alert=True)
        return
    await state.set_state(ProductEditState.waiting_value)
    await state.update_data(product_id=int(product_id), field=field)
    current = product[field] if field in product.keys() else ""
    hint = "Введите новое значение."
    if field == "price":
        hint = "Введите новую цену числом. Например: 3000 или 199.99"
    elif field == "stock":
        hint = "Введите новый остаток числом. Например: 10"
    elif field in {"url", "image_url"}:
        hint = "Введите ссылку. Например: https://site.kz/item.html"
    await edit_or_send(
        call,
        f"✏️ Изменить <b>{_FIELD_LABELS.get(field, field)}</b>\n\n"
        f"Товар: <b>{h(product['sku'])} — {h(product['name'])}</b>\n"
        f"Сейчас: <code>{current}</code>\n\n{hint}",
        parse_mode="HTML",
    )
    await call.answer()


@router.message(ProductEditState.waiting_value, F.text)
async def product_edit_save(message: Message, state: FSMContext):
    data = await state.get_data()
    product_id = int(data["product_id"])
    field = data["field"]
    raw = (message.text or "").strip()
    # each field type needs its own parsing before it goes into the db
    if field == "price":
        value = normalize_price(raw)
    elif field == "stock":
        value = int(normalize_price(raw) or 0)
    elif field in {"url", "image_url"}:
        value = clean_url(raw)
    else:
        value = raw
    try:
        result = await update_product_field_by_id(product_id, field, value)
        await state.clear()
        product = await get_product_by_id(product_id)
        await message.answer(
            f"✅ Поле <b>{_FIELD_LABELS.get(field, field)}</b> изменено.\n\n"
            f"{h(result['old'])} → <b>{h(result['new'])}</b>",
            reply_markup=product_actions_menu(product_id),
            parse_mode="HTML",
        )
    except Exception as e:
        await state.clear()
        await message.answer(f"❌ Не получилось изменить товар: {e}", reply_markup=main_menu(message.from_user.id))


@router.callback_query(F.data.startswith("product:delete:"))
async def product_delete_ask(call: CallbackQuery):
    product_id = int(call.data.split(":")[-1])
    product = await get_product_by_id(product_id)
    if not product:
        await call.answer("Товар не найден", show_alert=True)
        return
    await edit_or_send(
        call,
        f"🗑 <b>Удалить товар?</b>\n\n{h(product['sku'])} — {h(product['name'])}\n\nЭто действие попадёт в историю изменений.",
        reply_markup=product_confirm_delete_menu(product_id),
        parse_mode="HTML",
    )
    await call.answer()


@router.callback_query(F.data.startswith("product:delete_confirm:"))
async def product_delete_confirm(call: CallbackQuery):
    product_id = int(call.data.split(":")[-1])
    count = await delete_product_by_id(product_id)
    if count:
        await edit_or_send(call, "✅ Товар удалён.", reply_markup=main_menu(call.from_user.id))
    else:
        await call.answer("Товар не найден", show_alert=True)
    await call.answer()


# --- categories: list/add, used for grouping products in feeds ---


@router.callback_query(F.data == "category:menu")
async def categories_menu_cb(call: CallbackQuery):
    await edit_or_send(
        call,
        "📂 <b>Категории</b>\n\n"
        "Категории нужны для группировки товаров в фиде.\n"
        "Если не хочешь заморачиваться — используй одну категорию с ID <code>1</code>, например «Товары».",
        reply_markup=category_menu(),
        parse_mode="HTML",
    )
    await call.answer()


@router.callback_query(F.data == "category:list")
async def categories_list(call: CallbackQuery):
    rows = await list_categories()
    text = "Категорий пока нет." if not rows else "📂 Категории:\n\n" + "\n".join(f"{h(c['external_id'])} — {h(c['name'])}" for c in rows)
    await edit_or_send(call, text, reply_markup=category_menu())
    await call.answer()


@router.callback_query(F.data == "category:add")
async def category_add_start(call: CallbackQuery, state: FSMContext):
    await state.set_state(CategoryState.external_id)
    await edit_or_send(
        call,
        "Введите <b>ID категории</b>.\n\n"
        "Примеры:\n"
        "• <code>1</code> — Товары\n"
        "• <code>2</code> — Мороженое\n"
        "• <code>10</code> — ЖД-комплектующие",
        parse_mode="HTML",
    )
    await call.answer()


@router.message(CategoryState.external_id, F.text)
async def category_id(message: Message, state: FSMContext):
    await state.update_data(external_id=message.text.strip())
    await state.set_state(CategoryState.name)
    await message.answer(
        "Введите <b>название категории</b>.\n\n"
        "Примеры:\n"
        "• <code>Товары</code>\n"
        "• <code>Мороженое</code>\n"
        "• <code>Стрелочные переводы</code>",
        parse_mode="HTML",
    )


@router.message(CategoryState.name, F.text)
async def category_name(message: Message, state: FSMContext):
    await state.update_data(name=message.text.strip())
    await state.set_state(CategoryState.parent_id)
    await message.answer(
        "Введите <b>Parent ID</b>, если это подкатегория.\n\n"
        "Например, категория 2 может быть внутри категории 1.\n"
        "Если подкатегории нет — напиши <code>-</code>.",
        parse_mode="HTML",
    )


@router.message(CategoryState.parent_id, F.text)
async def category_parent(message: Message, state: FSMContext):
    data = await state.get_data()
    parent_id = message.text.strip()
    await upsert_category(data["external_id"], data["name"], None if parent_id == "-" else parent_id)
    await state.clear()
    await message.answer("✅ Категория сохранена.", reply_markup=main_menu(message.from_user.id))
