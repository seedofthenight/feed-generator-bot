from aiogram.fsm.state import State, StatesGroup


class SettingsState(StatesGroup):
    waiting_value = State()


class ProductState(StatesGroup):
    sku = State()
    name = State()
    price = State()
    category_id = State()
    brand = State()
    model = State()
    description = State()
    url = State()
    image_url = State()
    availability = State()
    stock = State()
    city_id = State()
    pp1 = State()
    confirm = State()


class CategoryState(StatesGroup):
    external_id = State()
    name = State()
    parent_id = State()


class SearchState(StatesGroup):
    query = State()


class ImportState(StatesGroup):
    waiting_file = State()


class PaymentState(StatesGroup):
    waiting_receipt = State()


class CatalogToolState(StatesGroup):
    waiting_price_sku = State()
    waiting_price_value = State()
    waiting_xml_feed = State()


class ReferralState(StatesGroup):
    dummy = State()


class StoreState(StatesGroup):
    name = State()
    confirm_delete = State()


class ProductEditState(StatesGroup):
    waiting_value = State()
