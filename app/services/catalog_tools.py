from __future__ import annotations

import csv
import re
import shutil
import zipfile
import defusedxml.ElementTree as ET
from datetime import datetime
from pathlib import Path
from typing import Any

from openpyxl import Workbook

from app.config import settings
from app.database import get_current_store, list_all_products, get_store_categories_map
from app.services.feed_generator import generate_by_platform
from app.utils.text import normalize_price, clean_url
from app.utils.files import unique_export_path


def _ts() -> str:
    return datetime.now().strftime("%Y%m%d_%H%M%S")


def _cell(ws, row: int, col: int, value: Any):
    ws.cell(row=row, column=col, value=value)


async def validate_catalog(platform_override: str | None = None) -> dict:
    store = await get_current_store()
    platform = str(platform_override or store["platform"] or "universal")
    products = await list_all_products()
    categories = await get_store_categories_map()
    seen: dict[str, int] = {}
    errors: list[str] = []
    warnings: list[str] = []
    tips: list[str] = []

    # not every field is required for every niche — e.g. rail/industrial parts
    # often have no real "brand", so brand/model alone shouldn't count as an error
    strict_optional = bool(settings.validation_warn_optional_fields)

    for p in products:
        sku = str(p["sku"] or "").strip()
        name = str(p["name"] or "").strip()
        price = int(p["price"] or 0)
        category_id = str(p["category_id"] or "").strip()
        description = str(p["description"] or "").strip()
        image_url = str(p["image_url"] or "").strip()
        url = str(p["url"] or "").strip()
        brand = str(p["brand"] or "").strip()
        model = str(p["model"] or "").strip()
        availability = str(p["availability"] or "").strip()

        label = f"{sku or 'без SKU'} — {name or 'без названия'}"
        if not sku:
            errors.append(f"❌ {label}: нет SKU/артикула. Это критично — площадка не поймёт, какой это товар.")
        if sku:
            seen[sku] = seen.get(sku, 0) + 1
        if not name:
            errors.append(f"❌ {label}: нет названия. Это критично для любого фида.")
        if price <= 0:
            errors.append(f"❌ {label}: цена не указана или равна 0. Фид могут не принять.")
        if not category_id:
            errors.append(f"❌ {label}: нет категории category_id.")
        elif categories and category_id not in categories:
            warnings.append(f"⚠️ {label}: category_id={category_id} не найден в категориях. Фид может работать, но лучше проверить категории.")

        # image_url/url are nice to have, but some older catalogs auto-generate these links
        if not image_url:
            warnings.append(f"⚠️ {label}: нет ссылки на фото image_url. Для Google/Meta это почти обязательно, для обычного YML бот может подставить ссылку автоматически.")
        if not url:
            warnings.append(f"⚠️ {label}: нет ссылки на товар url. Если сайт указан в настройках, бот может подставить ссылку автоматически.")
        if description and len(description) < 20:
            warnings.append(f"⚠️ {label}: короткое описание. Это не ошибка, но для рекламы/SEO лучше сделать подробнее.")
        if not description:
            warnings.append(f"⚠️ {label}: нет описания. Фид можно создать, но карточка будет слабее.")

        # brand/model aren't treated as hard errors by default — often normal
        # for rail/construction materials. Strict mode: VALIDATION_WARN_OPTIONAL_FIELDS=true
        if strict_optional or platform in {"google", "meta"}:
            if not brand or brand.lower() in {"без бренда", "no brand", "нет бренда"}:
                warnings.append(f"⚠️ {label}: не указан бренд. Для Google/Meta лучше заполнить brand, но для ЖД-материалов это может быть нормально.")
            if not model:
                warnings.append(f"⚠️ {label}: не указана модель/вариант. Для еды это вкус/вес, для ЖД — марка/тип.")
        elif (not brand or brand.lower() in {"без бренда", "no brand", "нет бренда"}) and not tips:
            tips.append("ℹ️ Бренд не проверяется строго. Для ЖД/промышленных материалов отсутствие бренда часто нормально. Если нужно проверять brand/model жёстко — поставь VALIDATION_WARN_OPTIONAL_FIELDS=true в .env.")

        if availability not in {"in_stock", "out_of_stock", "preorder", "backorder"}:
            warnings.append(f"⚠️ {label}: странное наличие: {availability}. Лучше использовать in_stock, out_of_stock, preorder или backorder.")

        # platform-specific checks — not every feed format wants the same fields
        if platform == "kaspi":
            if not model:
                errors.append(f"❌ {label}: для Kaspi обязательно поле model (тип/марка товара). Для еды это вкус/вес, для деталей — марка/тип.")
            if not brand or brand.lower() in {"без бренда", "no brand", "нет бренда"}:
                warnings.append(f"⚠️ {label}: для Kaspi лучше указать brand/производителя, если он есть.")
            if not str(p["pp1"] or p["pp2"] or p["pp3"] or p["pp4"] or p["pp5"] or "").strip():
                warnings.append(f"⚠️ {label}: для Kaspi не указаны PP1-PP5/склады. Если выгрузка тестовая — можно оставить, но реальный кабинет может потребовать склад.")
        elif platform == "google":
            if not url:
                errors.append(f"❌ {label}: для Google Merchant нужна ссылка link/url на товар.")
            if not image_url:
                errors.append(f"❌ {label}: для Google Merchant нужна ссылка image_link/image_url на фото.")
            if not brand or brand.lower() in {"без бренда", "no brand", "нет бренда"}:
                warnings.append(f"⚠️ {label}: для Google Merchant лучше указать brand, GTIN или MPN.")
        elif platform == "meta":
            if not url:
                errors.append(f"❌ {label}: для Meta Catalog нужна ссылка link/url на товар.")
            if not image_url:
                errors.append(f"❌ {label}: для Meta Catalog нужна image_url.")
            if not brand or brand.lower() in {"без бренда", "no brand", "нет бренда"}:
                warnings.append(f"⚠️ {label}: для Meta желательно указать brand или другой идентификатор.")
        elif platform in {"yandex", "universal"}:
            if not image_url:
                warnings.append(f"⚠️ {label}: для YML/Yandex picture желательно заполнить, иначе карточки могут быть слабее.")

    for sku, count in seen.items():
        if count > 1:
            errors.append(f"❌ SKU {sku}: дублируется {count} раз. SKU должен быть уникальным.")

    return {"total": len(products), "errors": errors, "warnings": warnings, "tips": tips, "platform": platform}

def validation_text(report: dict) -> str:
    errors = report["errors"]
    warnings = report["warnings"]
    tips = report.get("tips") or []
    lines = [
        "🧪 <b>Проверка каталога</b>",
        "",
        f"Площадка проверки: <b>{report.get('platform', 'current')}</b>",
        f"Всего товаров: <b>{report['total']}</b>",
        f"Ошибок: <b>{len(errors)}</b>",
        f"Предупреждений: <b>{len(warnings)}</b>",
        "",
        "<b>Что значит:</b>",
        "❌ Ошибка — критичная проблема. Такой товар может сломать импорт или не пройти площадку.",
        "⚠️ Предупреждение — не всегда критично. Фид можно создать, но лучше проверить.",
    ]
    if tips:
        lines.append("\n<b>Подсказки:</b>")
        lines += tips[:3]
    if errors:
        lines.append("\n<b>Ошибки:</b>")
        lines += errors[:15]
        if len(errors) > 15:
            lines.append(f"…и ещё {len(errors)-15}. Полный список есть в Excel-отчёте.")
    if warnings:
        lines.append("\n<b>Предупреждения:</b>")
        lines += warnings[:15]
        if len(warnings) > 15:
            lines.append(f"…и ещё {len(warnings)-15}. Полный список есть в Excel-отчёте.")
    if not errors and not warnings:
        lines.append("\n✅ Критичных проблем не найдено. Можно генерировать фид.")
    return "\n".join(lines)


async def export_products_xlsx(path: Path | None = None) -> Path:
    store = await get_current_store()
    products = await list_all_products()
    if path is None:
        path = unique_export_path("products_export", ".xlsx")
    path.parent.mkdir(parents=True, exist_ok=True)
    wb = Workbook()
    ws = wb.active
    ws.title = "products"
    headers = [
        "sku", "name", "price", "category_id", "brand", "model", "description", "url", "image_url",
        "availability", "stock", "condition", "city_id", "pp1", "pp2", "pp3", "pp4", "pp5", "preorder",
    ]
    ws.append(headers)
    for p in products:
        ws.append([p[h] if h in p.keys() else "" for h in headers])
    for col in ws.columns:
        letter = col[0].column_letter
        max_len = max(len(str(c.value or "")) for c in col)
        ws.column_dimensions[letter].width = min(max(max_len + 2, 12), 45)
    info = wb.create_sheet("store")
    for row in [
        ("name", store["name"]), ("company", store["company"]), ("url", store["url"]),
        ("country", store["country"]), ("currency", store["currency"]), ("platform", store["platform"]),
        ("created", datetime.now().strftime("%Y-%m-%d %H:%M:%S")),
    ]:
        info.append(row)
    wb.save(path)
    return path


async def export_products_csv(path: Path | None = None) -> Path:
    products = await list_all_products()
    if path is None:
        path = unique_export_path("products_export", ".csv")
    path.parent.mkdir(parents=True, exist_ok=True)
    headers = [
        "sku", "name", "price", "category_id", "brand", "model", "description", "url", "image_url",
        "availability", "stock", "condition", "city_id", "pp1", "pp2", "pp3", "pp4", "pp5", "preorder",
    ]
    with path.open("w", newline="", encoding="utf-8-sig") as f:
        w = csv.DictWriter(f, fieldnames=headers, delimiter=";")
        w.writeheader()
        for p in products:
            w.writerow({h: (p[h] if h in p.keys() else "") for h in headers})
    return path


async def create_backup_xlsx() -> Path:
    path = unique_export_path("backup_products", ".xlsx", subdir="backups")
    return await export_products_xlsx(path)


async def create_backup_csv() -> Path:
    path = unique_export_path("backup_products", ".csv", subdir="backups")
    return await export_products_csv(path)


async def create_backup_feed() -> Path:
    store = await get_current_store()
    return await generate_by_platform(store["platform"] or "universal")


def create_backup_db() -> Path:
    path = unique_export_path("backup_database", ".db", subdir="backups")
    path.parent.mkdir(parents=True, exist_ok=True)
    shutil.copy2(settings.db_path, path)
    return path


async def create_backup_zip() -> Path:
    bdir = Path(settings.export_dir) / "backups"
    bdir.mkdir(parents=True, exist_ok=True)
    xlsx = await create_backup_xlsx()
    csv_path = await create_backup_csv()
    feed_path = await create_backup_feed()
    db_path = create_backup_db()
    out = unique_export_path("backup_full", ".zip", subdir="backups")
    files = [xlsx, csv_path, feed_path, db_path]
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as z:
        for f in files:
            if f.exists():
                z.write(f, f.name)
    for f in files:
        try:
            f.unlink(missing_ok=True)
        except Exception:
            pass
    return out


async def validation_report_xlsx(report: dict) -> Path:
    path = unique_export_path("validation_report", ".xlsx")
    path.parent.mkdir(parents=True, exist_ok=True)
    wb = Workbook()
    ws = wb.active
    ws.title = "report"
    ws.append(["type", "message"])
    for e in report["errors"]:
        ws.append(["error", re.sub(r"^[❌⚠️ ]+", "", e)])
    for w in report["warnings"]:
        ws.append(["warning", re.sub(r"^[❌⚠️ ]+", "", w)])
    if not report["errors"] and not report["warnings"]:
        ws.append(["ok", "Проблем не найдено"])
    ws.column_dimensions["A"].width = 16
    ws.column_dimensions["B"].width = 100
    wb.save(path)
    return path


def _strip_ns(tag: str) -> str:
    return tag.split("}")[-1].lower()


def _text(node: ET.Element | None) -> str:
    return "" if node is None or node.text is None else str(node.text).strip()


def _child_text(node: ET.Element, names: set[str]) -> str:
    for ch in list(node):
        if _strip_ns(ch.tag) in names:
            return _text(ch)
    return ""


def _find_first(root: ET.Element, name: str) -> ET.Element | None:
    for el in root.iter():
        if _strip_ns(el.tag) == name.lower():
            return el
    return None


def parse_xml_yml_feed(path: Path, max_rows: int = 5000) -> tuple[dict, list[dict], list[str]]:
    raw = path.read_bytes()
    root = ET.fromstring(raw)
    shop = _find_first(root, "shop")
    store_info = {}
    if shop is not None:
        store_info["name"] = _child_text(shop, {"name"})
        store_info["company"] = _child_text(shop, {"company"})
        store_info["url"] = _child_text(shop, {"url"})
        cur = _find_first(shop, "currency")
        if cur is not None:
            store_info["currency"] = cur.attrib.get("id", "")

    cats = []
    for el in root.iter():
        if _strip_ns(el.tag) == "category":
            cid = el.attrib.get("id", "") or el.attrib.get("external_id", "")
            name = _text(el)
            if cid and name:
                cats.append({"external_id": cid, "name": name, "parent_id": el.attrib.get("parentId", "")})

    products = []
    errors = []
    # YML offers
    offers = [el for el in root.iter() if _strip_ns(el.tag) in {"offer", "item"}]
    for idx, offer in enumerate(offers, start=1):
        if idx > max_rows:
            errors.append(f"Импорт обрезан: первые {max_rows} товаров")
            break
        sku = offer.attrib.get("id", "") or offer.attrib.get("sku", "") or _child_text(offer, {"id", "g:id"})
        name = _child_text(offer, {"name", "title", "g:title", "model"})
        desc = _child_text(offer, {"description", "g:description"})
        price_raw = _child_text(offer, {"price", "g:price"})
        price = int(normalize_price(price_raw) or 0)
        category_id = _child_text(offer, {"categoryid", "g:google_product_category"}) or offer.attrib.get("categoryId", "1") or "1"
        pic = _child_text(offer, {"picture", "image_link", "g:image_link"})
        url = _child_text(offer, {"url", "link", "g:link"})
        brand = _child_text(offer, {"vendor", "brand", "g:brand"}) or "Без бренда"
        model = _child_text(offer, {"model", "mpn", "g:mpn"}) or name
        availability = _child_text(offer, {"availability", "g:availability"})
        if offer.attrib.get("available") == "false":
            availability = "out_of_stock"
        elif not availability:
            availability = "in_stock"
        if availability in {"in stock", "available"}:
            availability = "in_stock"
        if availability in {"out of stock", "unavailable"}:
            availability = "out_of_stock"
        if not sku or not name:
            errors.append(f"Товар #{idx}: нет SKU или названия")
            continue
        products.append({
            "sku": sku[:80], "name": name[:300], "description": desc[:4000], "price": price,
            "category_id": str(category_id)[:80], "brand": brand[:200], "model": model[:300],
            "url": clean_url(url) if url else "", "image_url": clean_url(pic) if pic else "",
            "availability": availability[:50], "condition": "new", "stock": 1, "pp1": "yes",
        })
    return {"store": store_info, "categories": cats}, products, errors
