from aiogram.types import InlineKeyboardMarkup
from aiogram.utils.keyboard import InlineKeyboardBuilder
from app.database import PLATFORMS
from app.config import settings


def main_menu(user_id: int | None = None) -> InlineKeyboardMarkup:
    """Главное меню держим коротким, чтобы не было паралича выбора."""
    kb = InlineKeyboardBuilder()
    kb.button(text="➕ Добавить товар", callback_data="product:add")
    kb.button(text="📄 Сгенерировать фид", callback_data="feed:menu")
    kb.button(text="📥 Импорт", callback_data="import:menu")
    kb.button(text="📦 Мои товары", callback_data="product:list")
    kb.button(text="⚙️ Настройки и ещё", callback_data="more:menu")
    kb.adjust(2, 2, 1)
    return kb.as_markup()


def more_menu(user_id: int | None = None) -> InlineKeyboardMarkup:
    kb = InlineKeyboardBuilder()
    kb.button(text="🏪 Мои магазины", callback_data="stores:menu")
    kb.button(text="⚙️ Магазин/площадка", callback_data="settings:menu")
    kb.button(text="🔍 Найти товар", callback_data="product:search")
    kb.button(text="📂 Категории", callback_data="category:menu")
    kb.button(text="🧪 Проверка, цены и backup", callback_data="tools:menu")
    kb.button(text="🕘 Мои задачи", callback_data="jobs:list")
    kb.button(text="⭐ Тарифы", callback_data="plans:menu")
    kb.button(text="🎁 Рефералы", callback_data="ref:menu")
    kb.button(text="🕘 История", callback_data="history:menu")
    kb.button(text="💬 Поддержка", callback_data="support:menu")
    if user_id and int(user_id) in settings.admin_ids:
        kb.button(text="👑 Админ", callback_data="admin:menu")
    kb.button(text="🏠 Главное меню", callback_data="menu:main")
    kb.adjust(2)
    return kb.as_markup()


def back_main(user_id: int | None = None) -> InlineKeyboardMarkup:
    kb = InlineKeyboardBuilder()
    kb.button(text="🏠 Главное меню", callback_data="menu:main")
    return kb.as_markup()


def settings_menu() -> InlineKeyboardMarkup:
    kb = InlineKeyboardBuilder()
    kb.button(text="🏪 Название", callback_data="settings:set:name")
    kb.button(text="🏢 Компания", callback_data="settings:set:company")
    kb.button(text="🌐 Сайт", callback_data="settings:set:url")
    kb.button(text="🌍 Страна", callback_data="settings:set:country")
    kb.button(text="💱 Валюта", callback_data="settings:set:currency")
    kb.button(text="🛒 Площадка", callback_data="settings:platform")
    kb.button(text="🏠 Назад", callback_data="menu:main")
    kb.adjust(2)
    return kb.as_markup()


def platform_menu() -> InlineKeyboardMarkup:
    kb = InlineKeyboardBuilder()
    for code, label in PLATFORMS.items():
        kb.button(text=label, callback_data=f"settings:platform:{code}")
    kb.button(text="⬅️ Назад", callback_data="settings:menu")
    kb.adjust(1)
    return kb.as_markup()


def feed_menu() -> InlineKeyboardMarkup:
    kb = InlineKeyboardBuilder()
    kb.button(text="📄 По текущей площадке", callback_data="feed:current")
    kb.button(text="🟡 YML / Yandex", callback_data="feed:yandex")
    kb.button(text="🇰🇿 Kaspi XML", callback_data="feed:kaspi")
    kb.button(text="🔵 Google XML", callback_data="feed:google")
    kb.button(text="🟣 Meta CSV", callback_data="feed:meta")
    kb.button(text="🟢 Universal CSV", callback_data="feed:csv")
    kb.button(text="🏠 Назад", callback_data="menu:main")
    kb.adjust(1)
    return kb.as_markup()


def category_menu() -> InlineKeyboardMarkup:
    kb = InlineKeyboardBuilder()
    kb.button(text="➕ Добавить категорию", callback_data="category:add")
    kb.button(text="📋 Список категорий", callback_data="category:list")
    kb.button(text="🏠 Назад", callback_data="menu:main")
    kb.adjust(1)
    return kb.as_markup()


def availability_menu() -> InlineKeyboardMarkup:
    kb = InlineKeyboardBuilder()
    for text, value in [("✅ В наличии", "in_stock"), ("❌ Нет", "out_of_stock"), ("⏳ Предзаказ", "preorder")]:
        kb.button(text=text, callback_data=f"product:avail:{value}")
    kb.adjust(1)
    return kb.as_markup()


def import_menu() -> InlineKeyboardMarkup:
    kb = InlineKeyboardBuilder()
    kb.button(text="📤 Загрузить Excel/CSV", callback_data="import:file")
    kb.button(text="📄 Скачать шаблон XLSX", callback_data="import:template")
    kb.button(text="📥 Загрузить XML/YML фид", callback_data="tools:import_xml")
    kb.button(text="🏠 Назад", callback_data="menu:main")
    kb.adjust(1)
    return kb.as_markup()


def jobs_menu() -> InlineKeyboardMarkup:
    kb = InlineKeyboardBuilder()
    kb.button(text="🔄 Обновить", callback_data="jobs:list")
    kb.button(text="🏠 Главное меню", callback_data="menu:main")
    kb.adjust(1)
    return kb.as_markup()


def plans_menu() -> InlineKeyboardMarkup:
    kb = InlineKeyboardBuilder()
    kb.button(text="⭐ Мой тариф", callback_data="plans:my")
    kb.button(text="📋 Все тарифы", callback_data="plans:all")
    kb.button(text="💳 Оплатить тариф", callback_data="plans:pay")
    kb.button(text="🏠 Главное меню", callback_data="menu:main")
    kb.adjust(1)
    return kb.as_markup()


def payment_plan_menu() -> InlineKeyboardMarkup:
    kb = InlineKeyboardBuilder()
    kb.button(text="💚 Оплатить Pro", callback_data="payment:select:pro")
    kb.button(text="💼 Оплатить Business", callback_data="payment:select:business")
    kb.button(text="⬅️ Назад к тарифам", callback_data="plans:menu")
    kb.adjust(1)
    return kb.as_markup()



def payment_duration_menu(plan: str) -> InlineKeyboardMarkup:
    kb = InlineKeyboardBuilder()
    for text, days in [("7 дней", 7), ("30 дней", 30), ("60 дней", 60), ("90 дней", 90)]:
        kb.button(text=f"💳 {text}", callback_data=f"payment:duration:{plan}:{days}")
    kb.button(text="⬅️ Выбрать тариф", callback_data="plans:pay")
    kb.button(text="🏠 Главное меню", callback_data="menu:main")
    kb.adjust(1)
    return kb.as_markup()


def payment_confirm_menu(plan: str, days: int | None = None) -> InlineKeyboardMarkup:
    kb = InlineKeyboardBuilder()
    kb.button(text="✅ Я оплатил, отправить чек", callback_data=f"payment:receipt:{plan}:{days or 30}")
    kb.button(text="⬅️ Выбрать другой тариф", callback_data="plans:pay")
    kb.button(text="🏠 Главное меню", callback_data="menu:main")
    kb.adjust(1)
    return kb.as_markup()


def support_menu() -> InlineKeyboardMarkup:
    kb = InlineKeyboardBuilder()
    username = (settings.support_username or "").strip().lstrip("@")
    if username:
        kb.button(text="✍️ Написать поддержке", url=f"https://t.me/{username}")
    kb.button(text="⭐ Тарифы", callback_data="plans:menu")
    kb.button(text="🎁 Рефералы", callback_data="ref:menu")
    kb.button(text="🏠 Главное меню", callback_data="menu:main")
    kb.adjust(1)
    return kb.as_markup()


def admin_menu() -> InlineKeyboardMarkup:
    kb = InlineKeyboardBuilder()
    kb.button(text="📊 Статистика", callback_data="admin:stats")
    kb.button(text="👥 Пользователи", callback_data="admin:users")
    kb.button(text="⭐ Тарифы", callback_data="admin:plans_help")
    kb.button(text="💳 Заявки оплат", callback_data="payment:admin:list")
    kb.button(text="⚠️ Ошибки", callback_data="admin:errors")
    kb.button(text="🏠 Главное меню", callback_data="menu:main")
    kb.adjust(1)
    return kb.as_markup()


def tools_menu() -> InlineKeyboardMarkup:
    kb = InlineKeyboardBuilder()
    kb.button(text="🧪 Проверить товары", callback_data="tools:check_menu")
    kb.button(text="📈 Изменить цены", callback_data="tools:prices")
    kb.button(text="📤 Экспорт Excel", callback_data="tools:export_excel")
    kb.button(text="💾 Backup", callback_data="tools:backup")
    kb.button(text="📥 Импорт XML/YML", callback_data="tools:import_xml")
    kb.button(text="⬅️ Настройки и ещё", callback_data="more:menu")
    kb.button(text="🏠 Главное меню", callback_data="menu:main")
    kb.adjust(1)
    return kb.as_markup()



def backup_formats_menu() -> InlineKeyboardMarkup:
    kb = InlineKeyboardBuilder()
    kb.button(text="📗 Backup XLSX", callback_data="tools:backup:xlsx")
    kb.button(text="📄 Backup CSV", callback_data="tools:backup:csv")
    kb.button(text="🧾 Backup текущего фида", callback_data="tools:backup:feed")
    kb.button(text="🗄 Backup базы .db", callback_data="tools:backup:db")
    kb.button(text="📦 Полный ZIP backup", callback_data="tools:backup:zip")
    kb.button(text="⬅️ Назад", callback_data="tools:menu")
    kb.adjust(1)
    return kb.as_markup()


def price_tools_menu() -> InlineKeyboardMarkup:
    kb = InlineKeyboardBuilder()
    kb.button(text="➕ Увеличить на %", callback_data="tools:price:percent_up")
    kb.button(text="➖ Уменьшить на %", callback_data="tools:price:percent_down")
    kb.button(text="➕ Прибавить сумму", callback_data="tools:price:add_sum")
    kb.button(text="➖ Вычесть сумму", callback_data="tools:price:sub_sum")
    kb.button(text="🔄 Округлить до", callback_data="tools:price:round")
    kb.button(text="⬅️ Назад", callback_data="tools:menu")
    kb.adjust(1)
    return kb.as_markup()



def price_scope_menu(mode: str) -> InlineKeyboardMarkup:
    kb = InlineKeyboardBuilder()
    kb.button(text="📦 Все товары", callback_data=f"tools:pricescope:{mode}:all")
    kb.button(text="🔎 Один товар по SKU", callback_data=f"tools:pricescope:{mode}:one")
    kb.button(text="⬅️ Назад", callback_data="tools:prices")
    kb.adjust(1)
    return kb.as_markup()


def ref_menu() -> InlineKeyboardMarkup:
    kb = InlineKeyboardBuilder()
    kb.button(text="🔗 Моя ссылка", callback_data="ref:link")
    kb.button(text="📊 Статистика", callback_data="ref:stats")
    kb.button(text="ℹ️ Как работает", callback_data="ref:info")
    kb.button(text="🏠 Главное меню", callback_data="menu:main")
    kb.adjust(1)
    return kb.as_markup()



def store_list_menu(stores, active_id: int) -> InlineKeyboardMarkup:
    kb = InlineKeyboardBuilder()
    for store in stores:
        mark = "✅ " if int(store["id"]) == int(active_id or 0) else "🏪 "
        kb.button(text=f"{mark}{store['name']}", callback_data=f"stores:view:{store['id']}")
    kb.button(text="➕ Добавить магазин", callback_data="stores:add")
    kb.button(text="🏠 Главное меню", callback_data="menu:main")
    kb.adjust(1)
    return kb.as_markup()


def store_actions_menu(store_id: int, is_active: bool) -> InlineKeyboardMarkup:
    kb = InlineKeyboardBuilder()
    if not is_active:
        kb.button(text="🔁 Сделать активным", callback_data=f"stores:switch:{store_id}")
    kb.button(text="⚙️ Настройки активного магазина", callback_data="settings:menu")
    kb.button(text="🗑 Удалить магазин", callback_data=f"stores:delete:{store_id}")
    kb.button(text="⬅️ К магазинам", callback_data="stores:menu")
    kb.adjust(1)
    return kb.as_markup()


def product_actions_menu(product_id: int) -> InlineKeyboardMarkup:
    kb = InlineKeyboardBuilder()
    kb.button(text="💰 Цена", callback_data=f"product:edit:{product_id}:price")
    kb.button(text="📝 Название", callback_data=f"product:edit:{product_id}:name")
    kb.button(text="📄 Описание", callback_data=f"product:edit:{product_id}:description")
    kb.button(text="🖼 Фото-ссылка", callback_data=f"product:edit:{product_id}:image_url")
    kb.button(text="🔗 Ссылка", callback_data=f"product:edit:{product_id}:url")
    kb.button(text="🏷 Бренд", callback_data=f"product:edit:{product_id}:brand")
    kb.button(text="📦 Модель", callback_data=f"product:edit:{product_id}:model")
    kb.button(text="📊 Остаток", callback_data=f"product:edit:{product_id}:stock")
    kb.button(text="🗑 Удалить", callback_data=f"product:delete:{product_id}")
    kb.button(text="⬅️ К товарам", callback_data="product:list")
    kb.adjust(2)
    return kb.as_markup()


def product_confirm_delete_menu(product_id: int) -> InlineKeyboardMarkup:
    kb = InlineKeyboardBuilder()
    kb.button(text="✅ Да, удалить", callback_data=f"product:delete_confirm:{product_id}")
    kb.button(text="❌ Отмена", callback_data=f"product:view:{product_id}")
    kb.adjust(1)
    return kb.as_markup()


def validation_platform_menu() -> InlineKeyboardMarkup:
    kb = InlineKeyboardBuilder()
    kb.button(text="🧪 По текущей площадке", callback_data="tools:check:current")
    kb.button(text="🇰🇿 Проверить под Kaspi", callback_data="tools:check:kaspi")
    kb.button(text="🟡 Проверить под Yandex/YML", callback_data="tools:check:yandex")
    kb.button(text="🔵 Проверить под Google", callback_data="tools:check:google")
    kb.button(text="🟣 Проверить под Meta", callback_data="tools:check:meta")
    kb.button(text="⬅️ Назад", callback_data="tools:menu")
    kb.adjust(1)
    return kb.as_markup()


def history_menu() -> InlineKeyboardMarkup:
    kb = InlineKeyboardBuilder()
    kb.button(text="🔄 Обновить", callback_data="history:menu")
    kb.button(text="🏠 Главное меню", callback_data="menu:main")
    kb.adjust(1)
    return kb.as_markup()
