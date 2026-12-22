from __future__ import annotations

import json
import re
from typing import Any
from urllib.parse import urljoin, urlparse

from bs4 import BeautifulSoup

EBAY_ITEM_RE = re.compile(r"/itm/(?:[^/]+/)?(\d{10,14})")
ASIN_RE = re.compile(r"/(?:dp|gp/product)/(B0[A-Z0-9]{8}|[A-Z0-9]{10})(?:[/?#]|$)", re.I)
IMAGE_REJECT_RE = re.compile(r"(logo|icon|badge|sprite|banner|video|360|tracking|pixel)", re.I)
IMAGE_EXT_RE = re.compile(r"\.(svg|gif)(?:[?#]|$)", re.I)


def sanitize_token(value: str | None) -> str:
    if not value:
        return ""
    value = re.sub(r"[^A-Za-z0-9-]+", "-", value.strip())
    value = re.sub(r"-{2,}", "-", value)
    return value.strip("-")


def make_sku(brand: str, mpn: str, index: int = 1) -> str:
    brand_part = sanitize_token(brand) or "Part"
    mpn_part = sanitize_token(mpn) or "Unknown"
    return f"{brand_part}-{mpn_part}_{index:02d}"


def extract_ebay_item_id(url: str) -> str | None:
    match = EBAY_ITEM_RE.search(url)
    return match.group(1) if match else None


def extract_asin(url: str) -> str | None:
    match = ASIN_RE.search(url)
    return match.group(1).upper() if match else None


def upgrade_ebay_image_url(url: str) -> str:
    return re.sub(r"/s-l\d+\.(jpg|jpeg|png)$", r"/s-l1600.jpg", url, flags=re.I)


def is_product_image_url(url: str) -> bool:
    if not url or not url.startswith(("http://", "https://")):
        return False
    if IMAGE_REJECT_RE.search(url) or IMAGE_EXT_RE.search(url):
        return False
    path = urlparse(url).path.lower()
    return path.endswith((".jpg", ".jpeg", ".png", ".webp", ".avif", ".bmp", ".tif", ".tiff"))


def absolute_url(base: str, value: str) -> str:
    return urljoin(base, value.strip())


def clean_text(value: str | None) -> str:
    if not value:
        return ""
    return re.sub(r"\s+", " ", value).strip()


def parse_json_ld(soup: BeautifulSoup) -> list[dict[str, Any]]:
    items: list[dict[str, Any]] = []
    for script in soup.find_all("script", attrs={"type": "application/ld+json"}):
        raw = script.string or script.get_text()
        if not raw:
            continue
        try:
            data = json.loads(raw)
        except (TypeError, ValueError):
            continue
        candidates = data if isinstance(data, list) else [data]
        for candidate in candidates:
            if not isinstance(candidate, dict):
                continue
            if isinstance(candidate.get("@graph"), list):
                candidates.extend(candidate["@graph"])
            items.append(candidate)
    return items


def product_json_ld(soup: BeautifulSoup) -> dict[str, Any] | None:
    for item in parse_json_ld(soup):
        types = item.get("@type", [])
        if isinstance(types, str):
            types = [types]
        if any(str(t).lower() in {"product", "productmodel"} for t in types):
            return item
    return None


def json_ld_images(data: dict[str, Any]) -> list[str]:
    images: list[str] = []
    raw = data.get("image", [])
    if isinstance(raw, str):
        raw = [raw]
    if isinstance(raw, dict):
        raw = [raw]
    for entry in raw:
        if isinstance(entry, str):
            images.append(entry)
        elif isinstance(entry, dict):
            for key in ("url", "contentUrl", "thumbnailUrl"):
                if isinstance(entry.get(key), str):
                    images.append(entry[key])
                    break
    return images


def find_specific(specifics: dict[str, list[str]], *names: str) -> str | None:
    lowered = {key.lower(): values for key, values in specifics.items()}
    for name in names:
        values = lowered.get(name.lower())
        if values:
            return values[0]
    return None


def weight_to_oz(value: str | None) -> float | None:
    if not value:
        return None
    match = re.search(r"([\d.]+)\s*(oz|ounce|ounces|lb|lbs|pound|pounds|kg|kilogram|kilograms|g|gram|grams)?", value, re.I)
    if not match:
        return None
    amount = float(match.group(1))
    unit = (match.group(2) or "oz").lower()
    if unit.startswith("lb") or unit.startswith("pound"):
        return amount * 16
    if unit.startswith("kg") or unit.startswith("kilogram"):
        return amount * 35.27396195
    if unit.startswith("g") and not unit.startswith("gram"):
        return amount / 28.349523125
    if unit.startswith("gram"):
        return amount / 28.349523125
    return amount
