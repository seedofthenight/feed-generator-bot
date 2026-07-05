from aiogram import Router, F
from aiogram.fsm.context import FSMContext
from aiogram.types import CallbackQuery, Message

from app.utils.telegram import edit_or_send
from app.utils.text import h
from app.database import get_current_store, update_store, PLATFORMS
from app.keyboards import settings_menu, platform_menu
from app.states import SettingsState
from app.utils.text import clean_url

router = Router()

LABELS = {
    "name": "название магазина",
    "company": "название компании",
    "url": "сайт магазина",
    "country": "страна, например KZ/RU/US",
    "currency": "валюта, например KZT/RUR/RUB/USD/EUR",
}

EXAMPLES = {
    "name": "Например: <code>FL20</code> или <code>ЛСК-НН</code>",
    "company": "Например: <code>ИП FL20</code>, <code>ТОО FL20</code> или <code>ООО ЛСК-НН</code>",
    "url": "Например: <code>https://example.kz</code>. Без сайта фид для Google/Yandex/Meta может быть бесполезен.",
    "country": "Например: <code>KZ</code> для Казахстана, <code>RU</code> для России, <code>US</code> для США.",
    "currency": "Например: <code>KZT</code> для тенге, <code>RUB</code>/<code>RUR</code> для рублей, <code>USD</code> для долларов.",
}


async def _settings_text() -> str:
    s = await get_current_store()
    return (
        "⚙️ <b>Настройки магазина</b>\n\n"
        "Эти данные попадают внутрь фида. Площадки используют их, чтобы понять, чей это магазин и в какой валюте цены.\n\n"
        f"🏪 Название: <b>{h(s['name'])}</b>\n"
        f"🏢 Компания: <b>{h(s['company'])}</b>\n"
        f"🌐 Сайт: {h(s['url'])}\n"
        f"🌍 Страна: <b>{h(s['country'])}</b>\n"
        f"💱 Валюта: <b>{h(s['currency'])}</b>\n"
        f"🛒 Площадка: <b>{h(PLATFORMS.get(s['platform'], s['platform']))}</b>"
    )


@router.callback_query(F.data == "settings:menu")
async def settings_menu_cb(call: CallbackQuery):
    await edit_or_send(call, await _settings_text(), reply_markup=settings_menu(), parse_mode="HTML")
    await call.answer()


@router.callback_query(F.data.startswith("settings:set:"))
async def set_field(call: CallbackQuery, state: FSMContext):
    field = call.data.split(":")[-1]
    await state.set_state(SettingsState.waiting_value)
    await state.update_data(field=field)
    await edit_or_send(
        call,
        f"Введите {LABELS[field]}.\n\n{EXAMPLES.get(field, '')}",
        reply_markup=None,
        parse_mode="HTML",
    )
    await call.answer()


@router.message(SettingsState.waiting_value, F.text)
async def save_field(message: Message, state: FSMContext):
    data = await state.get_data()
    field = data["field"]
    value = message.text.strip()
    if field == "url":
        value = clean_url(value)
    if field in {"country", "currency"}:
        value = value.upper()
    await update_store(**{field: value})
    await state.clear()
    await message.answer("✅ Сохранено.\n\n" + await _settings_text(), reply_markup=settings_menu(), parse_mode="HTML")


@router.callback_query(F.data == "settings:platform")
async def platform_menu_cb(call: CallbackQuery):
    await edit_or_send(
        call,
        "🛒 <b>Выбери площадку / формат фида</b>\n\n"
        "🇰🇿 Kaspi XML — для Kaspi.kz, валюта обычно KZT.\n"
        "🟡 Yandex/YML — для Яндекс и похожих каталогов.\n"
        "🔵 Google XML — для Google Merchant.\n"
        "🟣 Meta CSV — для Facebook/Instagram каталога.\n"
        "🟢 Universal CSV — обычная таблица для ручной проверки.",
        reply_markup=platform_menu(),
        parse_mode="HTML",
    )
    await call.answer()


@router.callback_query(F.data.startswith("settings:platform:"))
async def save_platform(call: CallbackQuery):
    platform = call.data.split(":")[-1]
    await update_store(platform=platform)
    if platform == "kaspi":
        await update_store(country="KZ", currency="KZT")
    await edit_or_send(call, "✅ Площадка сохранена.\n\n" + await _settings_text(), reply_markup=settings_menu(), parse_mode="HTML")
    await call.answer()
