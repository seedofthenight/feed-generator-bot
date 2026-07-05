from html import escape as _html_escape
import re
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP
from urllib.parse import urlparse


def normalize_price(value) -> int:
    """Parse human-entered price into whole currency units.

    Handles: 199.99 -> 200, 1 234,50 -> 1235, 3 000 ₽ -> 3000.
    The bot stores prices as integers because most supported local catalogs
    use whole KZT/RUB amounts.
    """
    text = str(value or "").strip()
    if not text:
        return 0
    text = re.sub(r"[^0-9,.-]", "", text)
    if not text:
        return 0
    # If both separators exist, the last one is the decimal separator.
    if "," in text and "." in text:
        if text.rfind(",") > text.rfind("."):
            text = text.replace(".", "").replace(",", ".")
        else:
            text = text.replace(",", "")
    else:
        text = text.replace(",", ".")
    try:
        return int(Decimal(text).quantize(Decimal("1"), rounding=ROUND_HALF_UP))
    except (InvalidOperation, ValueError):
        digits = re.sub(r"[^0-9]", "", str(value or ""))
        return int(digits or 0)


def money(value: int, currency: str) -> str:
    return f"{int(value):,}".replace(",", " ") + f" {currency}"


def clean_url(url: str) -> str:
    url = (url or "").strip()
    if not url:
        return ""
    if " " in url:
        return ""
    if not url.startswith(("http://", "https://")):
        url = "https://" + url
    parsed = urlparse(url)
    if not parsed.scheme or not parsed.netloc or "." not in parsed.netloc:
        return ""
    return url


def make_product_url(shop_url: str, sku: str) -> str:
    base = clean_url(shop_url).rstrip("/")
    return f"{base}/products/item_{sku}.html" if base else ""


def make_image_url(shop_url: str, sku: str) -> str:
    base = clean_url(shop_url).rstrip("/")
    return f"{base}/products/images/prod_{sku}.png" if base else ""


def h(value) -> str:
    """Escape user-provided text for Telegram HTML parse_mode."""
    return _html_escape(str(value or ""), quote=False)
