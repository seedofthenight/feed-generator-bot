from __future__ import annotations

import csv
import re
from dataclasses import dataclass
from pathlib import Path
from typing import Iterable, Any

from openpyxl import load_workbook, Workbook

from app.utils.text import normalize_price, clean_url


@dataclass
class ImportResult:
    products: list[dict]
    errors: list[str]


# users upload real-world spreadsheets, so headers come in Russian, English, or whatever
# they were called last year — map every variant we've seen to one canonical field name
HEADER_ALIASES = {
    "sku": {"sku", "артикул", "id", "код", "код товара", "offer id", "offer_id"},
    "name": {"name", "название", "наименование", "title", "товар", "model", "модель"},
    "description": {"description", "описание", "desc", "text", "текст"},
    "price": {"price", "цена", "стоимость", "цена ₸", "цена руб", "цена kzt"},
    "category_id": {"category", "category_id", "categoryid", "категория", "id категории", "category id"},
    "brand": {"brand", "бренд", "производитель", "vendor", "марка"},
    "model": {"model", "модель", "модификация"},
    "url": {"url", "link", "ссылка", "ссылка товара", "product_url"},
    "image_url": {"image", "image_url", "picture", "фото", "картинка", "ссылка фото", "image_link"},
    "availability": {"availability", "наличие", "available", "статус"},
    "condition": {"condition", "состояние"},
    "stock": {"stock", "остаток", "количество", "qty", "inventory"},
    "pp1": {"pp1", "PP1"},
    "pp2": {"pp2", "PP2"},
    "pp3": {"pp3", "PP3"},
    "pp4": {"pp4", "PP4"},
    "pp5": {"pp5", "PP5"},
    "preorder": {"preorder", "предзаказ"},
    "city_id": {"cityid", "city_id", "город", "city"},
}

REVERSE_ALIASES = {}
for field, aliases in HEADER_ALIASES.items():
    for a in aliases:
        REVERSE_ALIASES[a.lower().strip()] = field


def _normalize_header(value: Any) -> str:
    s = str(value or "").strip().lower()
    s = re.sub(r"\s+", " ", s)
    return REVERSE_ALIASES.get(s, s)


# strips control characters that sometimes sneak in from copy-pasted Excel data
def _clean_value(value: Any, max_len: int = 2000) -> str:
    if value is None:
        return ""
    if isinstance(value, float) and value.is_integer():
        value = int(value)
    s = str(value).strip()
    # remove invisible control chars except new lines/tabs
    s = re.sub(r"[\x00-\x08\x0b\x0c\x0e-\x1f]", "", s)
    return s[:max_len]


def _normalize_availability(value: str) -> str:
    v = (value or "").strip().lower()
    if v in {"", "yes", "да", "true", "1", "в наличии", "есть", "available", "in stock", "instock", "in_stock"}:
        return "in_stock"
    if v in {"no", "нет", "false", "0", "нет в наличии", "out of stock", "out_of_stock", "unavailable"}:
        return "out_of_stock"
    if v in {"preorder", "предзаказ", "под заказ", "заказ"}:
        return "preorder"
    return value.strip()[:50] or "in_stock"


def _safe_int(value: str, default: int = 0, max_value: int = 999_999_999) -> int:
    n = int(normalize_price(value) or default)
    return max(0, min(n, max_value))


def _row_to_product(row: dict[str, str], row_num: int) -> tuple[dict | None, str | None]:
    sku = row.get("sku", "").strip()[:80]
    name = row.get("name", "").strip()[:300]
    if not sku and not name:
        return None, None
    if not sku:
        return None, f"Строка {row_num}: нет SKU/артикула"
    if not name:
        return None, f"Строка {row_num}: нет названия"

    product = {
        "sku": sku,
        "name": name,
        "description": row.get("description", "")[:4000],
        "price": _safe_int(row.get("price", ""), 0),
        "category_id": (row.get("category_id", "1") or "1")[:80],
        "brand": (row.get("brand", "Без бренда") or "Без бренда")[:200],
        "model": (row.get("model", "") or name)[:300],
        "url": clean_url(row.get("url", "")) if row.get("url") else "",
        "image_url": clean_url(row.get("image_url", "")) if row.get("image_url") else "",
        "availability": _normalize_availability(row.get("availability", "")),
        "condition": (row.get("condition", "new") or "new")[:50],
        "stock": _safe_int(row.get("stock", ""), 1, 1_000_000),
        "pp1": (row.get("pp1", "yes") or "yes")[:50],
        "pp2": row.get("pp2", "")[:50],
        "pp3": row.get("pp3", "")[:50],
        "pp4": row.get("pp4", "")[:50],
        "pp5": row.get("pp5", "")[:50],
        "preorder": row.get("preorder", "")[:50],
        "city_id": row.get("city_id", "")[:80],
    }
    return product, None


def _parse_rows(rows: Iterable[list[Any]], max_rows: int) -> ImportResult:
    rows_iter = iter(rows)
    try:
        first = next(rows_iter)
    except StopIteration:
        return ImportResult([], ["Файл пустой"])

    headers = [_normalize_header(v) for v in first]
    products: list[dict] = []
    errors: list[str] = []

    required = {"sku", "name", "price"}
    missing = required - set(headers)
    if missing:
        errors.append("Не найдены обязательные колонки: " + ", ".join(sorted(missing)))
        errors.append("Нужны колонки: sku, name, price. Можно по-русски: артикул, название, цена.")
        return ImportResult([], errors)

    for idx, values in enumerate(rows_iter, start=2):
        if idx > max_rows + 1:
            errors.append(f"Файл обрезан: импортировано только первые {max_rows} строк. Разбей таблицу на части.")
            break
        item = {headers[i]: _clean_value(values[i]) if i < len(values) else "" for i in range(len(headers)) if headers[i]}
        product, error = _row_to_product(item, idx)
        if error:
            errors.append(error)
        if product:
            products.append(product)

    return ImportResult(products, errors)


def parse_csv(path: Path, max_rows: int = 5000) -> ImportResult:
    raw = path.read_bytes()
    text = None
    for enc in ("utf-8-sig", "utf-8", "cp1251"):
        try:
            text = raw.decode(enc)
            break
        except UnicodeDecodeError:
            pass
    if text is None:
        return ImportResult([], ["Не смог прочитать CSV: неизвестная кодировка"])

    sample = text[:4096]
    try:
        # detect whether the file uses , ; or tab before committing to a delimiter
        dialect = csv.Sniffer().sniff(sample, delimiters=";,\t,")
        reader = csv.reader(text.splitlines(), dialect)
    except Exception:
        # sniffer fails on weird/small files — ; is the common case for RU exports
        reader = csv.reader(text.splitlines(), delimiter=";")
    return _parse_rows(reader, max_rows=max_rows)


def parse_xlsx(path: Path, max_rows: int = 5000) -> ImportResult:
    wb = load_workbook(path, read_only=True, data_only=True)
    ws = wb.active
    rows = ws.iter_rows(values_only=True)
    return _parse_rows(rows, max_rows=max_rows)


def parse_table(path: Path, max_rows: int = 5000) -> ImportResult:
    suffix = path.suffix.lower()
    if suffix == ".csv":
        return parse_csv(path, max_rows=max_rows)
    if suffix in {".xlsx", ".xlsm"}:
        return parse_xlsx(path, max_rows=max_rows)
    return ImportResult([], ["Поддерживаются только .csv и .xlsx"])


def create_template_xlsx(path: Path) -> Path:
    wb = Workbook()
    ws = wb.active
    ws.title = "products"
    ws.append([
        "sku", "name", "price", "category_id", "brand", "model", "description",
        "url", "image_url", "availability", "stock", "city_id", "pp1", "pp2", "pp3", "pp4", "pp5", "preorder",
    ])
    ws.append([
        "635", "Валик серьговый", "3000", "1", "Без бренда", "Валик серьговый Р65/Р50",
        "Валик серьговый применяется в узлах стрелочных переводов Р65 и Р50.",
        "https://example.kz/products/635", "https://example.kz/images/prod_635.png", "in_stock", "10", "", "yes", "", "", "", "", "",
    ])
    ws.append([
        "6500", "Мороженое клубничное", "500", "1", "Veyes", "Клубничное 100 г",
        "Вкусное клубничное мороженое с нежным сливочным вкусом.",
        "https://example.kz/products/6500", "https://example.kz/images/prod_6500.png", "in_stock", "25", "", "yes", "", "", "", "", "",
    ])
    for col in ws.columns:
        letter = col[0].column_letter
        max_len = max(len(str(cell.value or "")) for cell in col)
        ws.column_dimensions[letter].width = min(max(max_len + 2, 12), 45)

    info = wb.create_sheet("README")
    info.append(["Колонка", "Что значит"])
    info.append(["sku", "Уникальный артикул/ID товара. Например: 635 или ICE-6500. По нему бот обновляет товар."])
    info.append(["name", "Название товара как на сайте/площадке."])
    info.append(["price", "Цена только числом, без валюты. Валюта берётся из настроек магазина."])
    info.append(["category_id", "ID категории. Если не знаешь — ставь 1."])
    info.append(["brand", "Бренд/производитель. Если нет бренда — Без бренда."])
    info.append(["model", "Модель/модификация. Для еды можно вкус/вес, для деталей — тип/марку."])
    info.append(["description", "Описание 1–3 предложения."])
    info.append(["url", "Ссылка на товар. Если пусто, бот сам может сделать ссылку по шаблону."])
    info.append(["image_url", "Ссылка на фото. Для Google/Meta/Yandex очень желательно."])
    info.append(["availability", "in_stock, out_of_stock или preorder. Можно писать: в наличии, нет, предзаказ."])
    info.append(["stock", "Остаток числом. Если не знаешь — 1 или 999."])
    info.append(["city_id", "Для Kaspi: ID города/склада из кабинета. Если не знаешь — оставить пустым."])
    info.append(["Лимиты", "По умолчанию бот импортирует до 5000 строк за один файл. Большие таблицы лучше делить на части."])
    for col in info.columns:
        letter = col[0].column_letter
        max_len = max(len(str(cell.value or "")) for cell in col)
        info.column_dimensions[letter].width = min(max(max_len + 2, 14), 90)

    path.parent.mkdir(parents=True, exist_ok=True)
    wb.save(path)
    return path
