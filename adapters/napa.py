from __future__ import annotations

from typing import Any

from bs4 import BeautifulSoup

from models import ClonedProduct, ImageAsset

from .browser_manager import browser_manager
from .common import (
    absolute_url,
    clean_text,
    find_specific,
    is_product_image_url,
    json_ld_images,
    make_sku,
    product_json_ld,
    weight_to_oz,
)


def _json_ld_specifics(data: dict[str, Any]) -> dict[str, list[str]]:
    specifics: dict[str, list[str]] = {}
    for prop in data.get("additionalProperty", []) or []:
        if not isinstance(prop, dict):
            continue
        name = clean_text(str(prop.get("name", ""))).rstrip(":")
        value = clean_text(str(prop.get("value", "")))
        if name and value:
            specifics.setdefault(name, [])
            if value not in specifics[name]:
                specifics[name].append(value)
    brand = data.get("brand")
    if isinstance(brand, dict):
        brand = brand.get("name")
    if brand:
        specifics.setdefault("Brand", []).append(str(brand))
    mpn = data.get("mpn") or data.get("productID")
    if mpn:
        specifics.setdefault("Manufacturer Part Number", []).append(str(mpn))
    gtin = data.get("gtin") or data.get("gtin13") or data.get("gtin12") or data.get("gtin8")
    if gtin:
        specifics.setdefault("UPC", []).append(str(gtin))
    return specifics


def _dom_specifics(soup: BeautifulSoup) -> dict[str, list[str]]:
    specifics: dict[str, list[str]] = {}
    for selector in ("#specs", ".product-specs", ".specs-table", "#fitment", ".fitment-table"):
        for table in soup.select(selector):
            for row in table.find_all("tr"):
                cells = row.find_all(["th", "td"])
                if len(cells) >= 2:
                    key = clean_text(cells[0].get_text(" ", strip=True)).rstrip(":")
                    value = clean_text(cells[1].get_text(" ", strip=True))
                    if key and value:
                        specifics.setdefault(key, [])
                        if value not in specifics[key]:
                            specifics[key].append(value)
    return specifics


def parse_napa_html(html: str, url: str) -> ClonedProduct:
    soup = BeautifulSoup(html, "lxml")
    data = product_json_ld(soup) or {}
    title_node = soup.find("h1") or soup.find("title")
    raw_title = clean_text(title_node.get_text(" ", strip=True)) or clean_text(str(data.get("name", "")))

    specifics = _json_ld_specifics(data)
    for key, values in _dom_specifics(soup).items():
        specifics.setdefault(key, [])
        for value in values:
            if value not in specifics[key]:
                specifics[key].append(value)

    images: list[str] = []
    for image in json_ld_images(data):
        candidate = absolute_url(url, image)
        if is_product_image_url(candidate) and candidate not in images:
            images.append(candidate)
    for selector in ("#imageCarousel img", ".carousel img", ".product-images img", "main img"):
        for img in soup.select(selector):
            candidate = img.get("data-src") or img.get("src") or ""
            candidate = absolute_url(url, candidate)
            if is_product_image_url(candidate) and candidate not in images:
                images.append(candidate)

    brand = find_specific(specifics, "Brand") or ""
    mpn = find_specific(specifics, "Manufacturer Part Number", "Part Number", "Part #", "MPN") or ""
    upc = find_specific(specifics, "UPC", "EAN", "GTIN")
    weight = find_specific(specifics, "Weight", "Item Weight", "Product Weight")

    product = ClonedProduct(
        source_site="napa",
        source_url=url,
        brand=brand,
        mpn=mpn,
        upc=upc,
        raw_title=raw_title,
        title=raw_title,
        weight_oz=weight_to_oz(weight),
        specifics=specifics,
        image_urls=images,
        referer_url=url,
        sku=make_sku(brand, mpn or "Unknown"),
        images=[ImageAsset(index=i + 1, source_url=image) for i, image in enumerate(images)],
        extra={"json_ld": bool(data)},
    )
    product.log("NAPA JSON-LD/DOM parsed via Camoufox")
    return product


async def clone_napa_listing(url: str, **kwargs: Any) -> ClonedProduct:
    html = await browser_manager.render_html(url)
    return parse_napa_html(html, url)
