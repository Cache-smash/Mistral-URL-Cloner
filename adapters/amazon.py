from __future__ import annotations

import json
import re
from typing import Any

from bs4 import BeautifulSoup

from models import ClonedProduct, ImageAsset

from .browser_manager import browser_manager
from .common import (
    absolute_url,
    clean_text,
    extract_asin,
    find_specific,
    is_product_image_url,
    make_sku,
    product_json_ld,
    json_ld_images,
    weight_to_oz,
)

SPEC_TABLE_SELECTORS = (
    "#productDetailsTechSpec_table",
    "#prodDetails",
    "#technicalSpec_section_1",
    "#productDetails_displayReviews",
    ".techSpec",
    "#detailBullets_feature_div",
)


def _table_specifics(soup: BeautifulSoup) -> dict[str, list[str]]:
    specifics: dict[str, list[str]] = {}
    for selector in SPEC_TABLE_SELECTORS:
        for table in soup.select(selector):
            for row in table.find_all("tr"):
                header = row.find("th")
                value = row.find("td")
                if header and value:
                    key = clean_text(header.get_text(" ", strip=True)).rstrip(":")
                    val = clean_text(value.get_text(" ", strip=True))
                    if key and val:
                        specifics.setdefault(key, [])
                        if val not in specifics[key]:
                            specifics[key].append(val)
            for item in table.find_all("li"):
                spans = item.find_all("span", recursive=False)
                if len(spans) >= 2:
                    key = clean_text(spans[0].get_text(" ", strip=True)).rstrip(":")
                    val = clean_text(spans[1].get_text(" ", strip=True))
                    if key and val:
                        specifics.setdefault(key, [])
                        if val not in specifics[key]:
                            specifics[key].append(val)
    return specifics


def _dynamic_images(soup: BeautifulSoup, base_url: str) -> list[str]:
    images: list[str] = []
    for tag in soup.find_all(attrs={"data-a-dynamic-image": True}):
        raw = tag.get("data-a-dynamic-image")
        if not raw:
            continue
        try:
            mapping = json.loads(raw)
        except (TypeError, ValueError):
            continue
        for url, meta in mapping.items():
            candidate = url
            if isinstance(meta, dict) and meta.get("hiRes"):
                candidate = meta["hiRes"]
            candidate = absolute_url(base_url, candidate)
            if is_product_image_url(candidate) and candidate not in images:
                images.append(candidate)
    data = product_json_ld(soup)
    if data:
        for url in json_ld_images(data):
            candidate = absolute_url(base_url, url)
            if is_product_image_url(candidate) and candidate not in images:
                images.append(candidate)
    for script in soup.find_all("script"):
        text = script.string or script.get_text()
        if not text or "colorImages" not in text:
            continue
        for match in re.finditer(r'"hiRes"\s*:\s*"(https:[^"]+)"', text):
            candidate = match.group(1).replace("\\/", "/")
            if is_product_image_url(candidate) and candidate not in images:
                images.append(candidate)
    return images


def parse_amazon_html(html: str, url: str) -> ClonedProduct:
    soup = BeautifulSoup(html, "lxml")
    title_node = soup.select_one("#productTitle") or soup.find("h1")
    raw_title = clean_text(title_node.get_text(" ", strip=True)) if title_node else ""
    specifics = _table_specifics(soup)
    brand = find_specific(specifics, "Brand", "Manufacturer") or ""
    mpn = find_specific(
        specifics,
        "Manufacturer Part Number",
        "Part Number",
        "MPN",
        "Manufacturer Part #",
        "Item Part Number",
    ) or ""
    upc = find_specific(specifics, "UPC", "EAN", "GTIN", "UPC/EAN")
    weight = find_specific(specifics, "Item Weight", "Weight", "Product Weight")
    images = _dynamic_images(soup, url)
    product = ClonedProduct(
        source_site="amazon",
        source_url=url,
        brand=brand,
        mpn=mpn or extract_asin(url) or "",
        upc=upc,
        raw_title=raw_title,
        title=raw_title,
        weight_oz=weight_to_oz(weight),
        specifics=specifics,
        image_urls=images,
        referer_url=url,
        sku=make_sku(brand, mpn or extract_asin(url) or "Unknown"),
        images=[ImageAsset(index=i + 1, source_url=image) for i, image in enumerate(images)],
        extra={"asin": extract_asin(url)},
    )
    product.log("Amazon page parsed via Camoufox")
    return product


async def clone_amazon_listing(url: str, **kwargs: Any) -> ClonedProduct:
    html = await browser_manager.render_html(url)
    return parse_amazon_html(html, url)
