from __future__ import annotations

import json
import logging
import os
from typing import Any

import httpx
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

logger = logging.getLogger(__name__)
USER_AGENT = "Mozilla/5.0 (Windows NT 11; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0 Safari/537.36"


def _clean_soup(html: str) -> BeautifulSoup:
    soup = BeautifulSoup(html, "lxml")
    for tag in soup.find_all(["nav", "footer", "header", "aside"]):
        tag.decompose()
    for selector in (".promo", ".advertisement", ".cookie-banner", ".newsletter", ".social-share"):
        for tag in soup.select(selector):
            tag.decompose()
    return soup


def _heuristic_product(soup: BeautifulSoup, url: str) -> ClonedProduct:
    data = product_json_ld(soup) or {}
    title_node = soup.find("h1") or soup.find("title")
    raw_title = clean_text(title_node.get_text(" ", strip=True)) or clean_text(str(data.get("name", "")))

    specifics: dict[str, list[str]] = {}
    for table in soup.find_all("table"):
        for row in table.find_all("tr"):
            cells = row.find_all(["th", "td"])
            if len(cells) >= 2:
                key = clean_text(cells[0].get_text(" ", strip=True)).rstrip(":")
                value = clean_text(cells[1].get_text(" ", strip=True))
                if key and value:
                    specifics.setdefault(key, [])
                    if value not in specifics[key]:
                        specifics[key].append(value)
    for prop in data.get("additionalProperty", []) or []:
        if isinstance(prop, dict) and prop.get("name") and prop.get("value"):
            key = clean_text(str(prop["name"])).rstrip(":")
            value = clean_text(str(prop["value"]))
            specifics.setdefault(key, [])
            if value not in specifics[key]:
                specifics[key].append(value)

    images: list[str] = []
    for image in json_ld_images(data):
        candidate = absolute_url(url, image)
        if is_product_image_url(candidate) and candidate not in images:
            images.append(candidate)
    for img in soup.select("main img, .product img, .gallery img, .images img"):
        candidate = img.get("data-src") or img.get("src") or ""
        candidate = absolute_url(url, candidate)
        if is_product_image_url(candidate) and candidate not in images:
            images.append(candidate)

    brand = find_specific(specifics, "Brand") or ""
    if not brand and isinstance(data.get("brand"), dict):
        brand = clean_text(str(data["brand"].get("name", "")))
    mpn = find_specific(specifics, "Manufacturer Part Number", "Part Number", "Part #", "MPN") or ""
    if not mpn:
        mpn = clean_text(str(data.get("mpn", "")))
    upc = find_specific(specifics, "UPC", "EAN", "GTIN") or clean_text(str(data.get("gtin", ""))) or None
    weight = find_specific(specifics, "Weight", "Item Weight", "Product Weight")

    return ClonedProduct(
        source_site="generic",
        source_url=url,
        brand=brand,
        mpn=mpn,
        upc=upc or None,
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


async def _gemini_product(soup: BeautifulSoup, url: str, base: ClonedProduct) -> ClonedProduct | None:
    api_key = os.environ.get("GEMINI_API_KEY")
    if not api_key:
        return None
    try:
        from google import genai
        from google.genai import types

        client = genai.Client(api_key=api_key)
        text = soup.get_text(" ", strip=True)
        prompt = (
            "Extract a clean auto-parts product from the page text below. "
            "Return brand, manufacturer part number, UPC, title, item specifics, fitment, and image URLs only. "
            "Do not include store names, navigation, promotions, or policies.\n\n"
            f"URL: {url}\nTEXT:\n{text[:120000]}\nIMAGES:\n" + "\n".join(base.image_urls)
        )
        config = types.GenerateContentConfig(
            response_mime_type="application/json",
            response_schema=ClonedProduct.model_json_schema(),
        )
        response = client.models.generate_content(
            model="gemini-2.5-flash",
            contents=prompt,
            config=config,
        )
        if not response.text:
            return None
        data = json.loads(response.text)
        product = ClonedProduct.model_validate(data)
        product.source_site = "generic"
        product.source_url = url
        product.referer_url = url
        product.image_urls = base.image_urls or product.image_urls
        product.images = [ImageAsset(index=i + 1, source_url=image) for i, image in enumerate(product.image_urls)]
        if not product.sku:
            product.sku = make_sku(product.brand, product.mpn or "Unknown")
        product.log("Generic page enriched with gemini-2.5-flash structured output")
        return product
    except Exception as exc:  # pragma: no cover - external AI fallback
        logger.warning("Gemini generic extraction failed: %s", type(exc).__name__)
        return None


async def clone_generic_listing(url: str, **kwargs: Any) -> ClonedProduct:
    html: str | None = None
    async with httpx.AsyncClient(timeout=30, follow_redirects=True, headers={"User-Agent": USER_AGENT}) as client:
        try:
            response = await client.get(url)
            if response.status_code not in {403, 429} and "text/html" in response.headers.get("content-type", ""):
                html = response.text
        except httpx.HTTPError:
            html = None
    if html is None:
        html = await browser_manager.render_html(url)
    soup = _clean_soup(html)
    base = _heuristic_product(soup, url)
    product = await _gemini_product(soup, url, base)
    if product is None:
        product = base
        product.log("Generic page parsed with heuristic fallback")
    return product
