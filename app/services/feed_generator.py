from __future__ import annotations

import csv
import html
from datetime import datetime, timezone
from pathlib import Path
import xml.etree.ElementTree as ET
from xml.dom import minidom

from app.config import settings
from app.database import get_current_store, list_categories, list_products
from app.utils.text import make_product_url, make_image_url
from app.utils.files import unique_export_path


# escape user-entered text before it goes into XML/attributes
def _x(value: object) -> str:
    return html.escape(str(value or ""), quote=True)


def _pretty_xml(raw: str) -> str:
    parsed = minidom.parseString(raw.encode("utf-8"))
    return parsed.toprettyxml(indent="  ", encoding="utf-8").decode("utf-8")


# shared fetch for all generators: current store + its categories/products
async def _data():
    store = await get_current_store()
    cats = await list_categories()
    products = await list_products(limit=100000)
    return store, cats, products


# Yandex YML feed. Same builder handles "universal" platform too, just different filename.
async def generate_yml(platform: str = "yandex") -> Path:
    store, cats, products = await _data()
    dt = datetime.now().strftime("%Y-%m-%d %H:%M")
    parts: list[str] = [
        '<?xml version="1.0" encoding="UTF-8"?>',
        f'<yml_catalog date="{dt}">',
        '<shop>',
        f'<name>{_x(store["name"])}</name>',
        f'<company>{_x(store["company"])}</company>',
        f'<url>{_x(store["url"])}</url>',
        '<currencies>',
        f'<currency id="{_x(store["currency"])}" rate="1"/>',
        '</currencies>',
        '<categories>',
    ]
    if cats:
        for c in cats:
            parent = f' parentId="{_x(c["parent_id"])}"' if c["parent_id"] else ""
            parts.append(f'<category id="{_x(c["external_id"])}"{parent}>{_x(c["name"])}</category>')
    else:
        parts.append('<category id="1">Товары</category>')
    parts += ['</categories>', '<offers>']

    for p in products:
        url = p["url"] or make_product_url(store["url"], p["sku"])
        image = p["image_url"] or make_image_url(store["url"], p["sku"])
        avail = "true" if p["availability"] == "in_stock" else "false"
        parts += [
            f'<offer id="{_x(p["sku"])}" available="{avail}">',
            f'<name>{_x(p["name"])}</name>',
            f'<url>{_x(url)}</url>',
            f'<price>{int(p["price"] or 0)}</price>',
            f'<currencyId>{_x(store["currency"])}</currencyId>',
            f'<categoryId>{_x(p["category_id"] or "1")}</categoryId>',
            f'<picture>{_x(image)}</picture>',
            f'<description>{_x(p["description"])}</description>',
        ]
        if p["brand"]:
            parts.append(f'<vendor>{_x(p["brand"])}</vendor>')
        parts.append('</offer>')
    parts += ['</offers>', '</shop>', '</yml_catalog>']

    path = unique_export_path(f"{platform}_feed", ".xml")
    path.write_text("\n".join(parts), encoding="utf-8")
    return path


# Google Merchant feed, uses the g: namespace fields Google actually checks
async def generate_google_xml() -> Path:
    store, _, products = await _data()
    rss = ET.Element("rss", {
        "version": "2.0",
        "xmlns:g": "http://base.google.com/ns/1.0",
    })
    channel = ET.SubElement(rss, "channel")
    ET.SubElement(channel, "title").text = store["name"]
    ET.SubElement(channel, "link").text = store["url"]
    ET.SubElement(channel, "description").text = store["company"]

    for p in products:
        item = ET.SubElement(channel, "item")
        ET.SubElement(item, "g:id").text = p["sku"]
        ET.SubElement(item, "g:title").text = p["name"]
        ET.SubElement(item, "g:description").text = p["description"] or p["name"]
        ET.SubElement(item, "g:link").text = p["url"] or make_product_url(store["url"], p["sku"])
        ET.SubElement(item, "g:image_link").text = p["image_url"] or make_image_url(store["url"], p["sku"])
        ET.SubElement(item, "g:availability").text = p["availability"] if p["availability"] in {"in_stock", "out_of_stock", "preorder", "backorder"} else "in_stock"
        ET.SubElement(item, "g:price").text = f'{int(p["price"] or 0)}.00 {store["currency"]}'
        ET.SubElement(item, "g:condition").text = p["condition"] or "new"
        ET.SubElement(item, "g:brand").text = p["brand"] or "Без бренда"
        ET.SubElement(item, "g:mpn").text = p["sku"]
        ET.SubElement(item, "g:product_type").text = p["category_id"] or "Товары"

    raw = ET.tostring(rss, encoding="unicode")
    path = unique_export_path("google_merchant", ".xml")
    path.write_text(_pretty_xml(raw), encoding="utf-8")
    return path


# Meta (FB/Instagram) catalog CSV — same idea as Google feed, different field names/values
async def generate_meta_csv() -> Path:
    store, _, products = await _data()
    path = unique_export_path("meta_catalog", ".csv")
    fields = ["id", "title", "description", "availability", "condition", "price", "link", "image_link", "brand", "mpn", "inventory"]
    with path.open("w", newline="", encoding="utf-8-sig") as f:
        w = csv.DictWriter(f, fieldnames=fields)
        w.writeheader()
        for p in products:
            meta_avail = {
                "in_stock": "in stock",
                "out_of_stock": "out of stock",
                "preorder": "preorder",
                "backorder": "available for order",
            }.get(p["availability"], "in stock")
            w.writerow({
                "id": p["sku"],
                "title": p["name"],
                "description": p["description"] or p["name"],
                "availability": meta_avail,
                "condition": p["condition"] or "new",
                "price": f'{int(p["price"] or 0)}.00 {store["currency"]}',
                "link": p["url"] or make_product_url(store["url"], p["sku"]),
                "image_link": p["image_url"] or make_image_url(store["url"], p["sku"]),
                "brand": p["brand"] or "Без бренда",
                "mpn": p["sku"],
                "inventory": int(p["stock"] or 0),
            })
    return path


# plain CSV export, not tied to any specific marketplace — useful as a generic backup/export
async def generate_universal_csv() -> Path:
    store, _, products = await _data()
    path = unique_export_path("universal_products", ".csv")
    fields = ["sku", "name", "price", "currency", "category_id", "brand", "model", "description", "url", "image_url", "availability", "stock"]
    with path.open("w", newline="", encoding="utf-8-sig") as f:
        w = csv.DictWriter(f, fieldnames=fields)
        w.writeheader()
        for p in products:
            w.writerow({
                "sku": p["sku"], "name": p["name"], "price": p["price"], "currency": store["currency"],
                "category_id": p["category_id"], "brand": p["brand"], "model": p["model"],
                "description": p["description"], "url": p["url"] or make_product_url(store["url"], p["sku"]),
                "image_url": p["image_url"] or make_image_url(store["url"], p["sku"]),
                "availability": p["availability"], "stock": p["stock"],
            })
    return path


# Kaspi.kz feed — fields follow their merchant guide: sku/model/brand + per-city availability and price
async def generate_kaspi_xml() -> Path:
    store, _, products = await _data()
    root = ET.Element("kaspi_catalog", {"date": datetime.now(timezone.utc).isoformat()})
    company = ET.SubElement(root, "company")
    company.text = store["company"]
    merchant = ET.SubElement(root, "merchantid")
    merchant.text = store["name"]
    offers = ET.SubElement(root, "offers")

    for p in products:
        offer = ET.SubElement(offers, "offer", {"sku": str(p["sku"])[:20]})
        ET.SubElement(offer, "model").text = p["model"] or p["name"]
        ET.SubElement(offer, "brand").text = p["brand"] or "Без бренда"
        avs = ET.SubElement(offer, "availabilities")
        # pp1-pp5 = up to 5 pickup points/warehouses, each can be in/out of stock separately
        for idx, pp in enumerate([p["pp1"], p["pp2"], p["pp3"], p["pp4"], p["pp5"]], start=1):
            if pp != "":
                attrs = {"available": "yes" if str(pp).lower() not in {"0", "no", "нет", "false"} else "no", "storeId": f"PP{idx}"}
                if p["preorder"]:
                    attrs["preOrder"] = str(p["preorder"])
                if p["stock"] is not None:
                    attrs["stockCount"] = str(p["stock"])
                ET.SubElement(avs, "availability", attrs)
        prices = ET.SubElement(offer, "cityprices")
        city_attrs = {"price": str(int(p["price"] or 0))}
        if p["city_id"]:
            city_attrs["cityId"] = str(p["city_id"])
        ET.SubElement(prices, "cityprice", city_attrs)

    raw = ET.tostring(root, encoding="unicode")
    path = unique_export_path("kaspi_price", ".xml")
    path.write_text(_pretty_xml(raw), encoding="utf-8")
    return path


# single entry point handlers call, so they don't need to know which generator function to use
async def generate_by_platform(platform: str) -> Path:
    if platform in {"yandex", "universal"}:
        return await generate_yml(platform)
    if platform == "google":
        return await generate_google_xml()
    if platform == "kaspi":
        return await generate_kaspi_xml()
    if platform == "meta":
        return await generate_meta_csv()
    if platform == "csv":
        return await generate_universal_csv()
    return await generate_yml("universal")
