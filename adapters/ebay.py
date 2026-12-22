from __future__ import annotations

import logging
from typing import Any

import httpx
from bs4 import BeautifulSoup

from config import get_ebay_user_token
from models import ClonedProduct, FitmentRow, ImageAsset

from .common import (
    extract_ebay_item_id,
    find_specific,
    is_product_image_url,
    make_sku,
    upgrade_ebay_image_url,
    weight_to_oz,
)

logger = logging.getLogger(__name__)
EBAY_TRADING_ENDPOINT = "https://api.ebay.com/ws/api.dll"


def _text(node: Any, name: str) -> str | None:
    found = node.find(name) if node is not None else None
    if found is None:
        return None
    value = found.get_text(strip=True)
    return value or None


def _child_text(node: Any, name: str) -> str | None:
    if node is None:
        return None
    for child in node.children:
        if getattr(child, "name", None) == name:
            value = child.get_text(strip=True)
            return value or None
    return None


def build_get_item_request(item_id: str) -> bytes:
    return f"""<?xml version="1.0" encoding="utf-8"?>
<GetItemRequest xmlns="urn:ebay:api:SpeakCTM:member:III">
  <ItemID>{item_id}</ItemID>
  <DetailLevel>ReturnAll</DetailLevel>
  <IncludeItemSpecifics>true</IncludeItemSpecifics>
  <IncludeItemCompatibilityList>true</IncludeItemCompatibilityList>
</GetItemRequest>
""".encode("utf-8")


def parse_get_item_response(xml_bytes: bytes, source_url: str) -> ClonedProduct:
    soup = BeautifulSoup(xml_bytes, "xml")
    ack = _text(soup, "Ack")
    if ack and ack.lower() not in {"success", "warning"}:
        errors = []
        for error in soup.find_all("Errors"):
            message = _text(error, "LongMessage") or _text(error, "ShortMessage")
            if message:
                errors.append(message)
        raise RuntimeError("eBay GetItem failed: " + ("; ".join(errors) or ack))

    item = soup.find("Item") or soup
    title = _text(item, "Title") or ""
    category_id = _text(item, "CategoryID")
    epid = _text(item, "ProductReferenceID")

    specifics: dict[str, list[str]] = {}
    for name_value in item.find_all("NameValueList"):
        name = _child_text(name_value, "Name")
        if not name:
            continue
        values = [_child_text(name_value, "Value")]
        for value_node in name_value.find_all("Value", recursive=False):
            value = value_node.get_text(strip=True)
            if value:
                values.append(value)
        cleaned = []
        for value in values:
            if value and value not in cleaned:
                cleaned.append(value)
        if cleaned:
            specifics.setdefault(name, []).extend(cleaned)

    fitment: list[FitmentRow] = []
    for compatibility in item.find_all("Compatibility"):
        year = _child_text(compatibility, "Year")
        make = _child_text(compatibility, "Make") or ""
        model = _child_text(compatibility, "Model") or ""
        if not any((year, make, model)):
            continue
        fitment.append(
            FitmentRow(
                year=year,
                make=make,
                model=model,
                trim=_child_text(compatibility, "Trim"),
                engine=_child_text(compatibility, "Engine"),
                notes=_child_text(compatibility, "Notes"),
            )
        )

    image_urls: list[str] = []
    for picture in item.find_all("PictureURL"):
        url = upgrade_ebay_image_url(picture.get_text(strip=True))
        if is_product_image_url(url) and url not in image_urls:
            image_urls.append(url)

    brand = find_specific(specifics, "Brand") or ""
    mpn = find_specific(specifics, "Manufacturer Part Number", "Part Number", "MPN", "Manufacturer Part #") or ""
    upc = find_specific(specifics, "UPC", "EAN", "GTIN")

    weight_oz = None
    item_weight = _text(item, "ItemWeight")
    if item_weight:
        weight_oz = weight_to_oz(item_weight)
    if weight_oz is None:
        major = _text(item, "WeightMajor")
        minor = _text(item, "WeightMinor")
        if major:
            weight_oz = float(major) * 16 + float(minor or 0)

    product = ClonedProduct(
        source_site="ebay",
        source_url=source_url,
        brand=brand,
        mpn=mpn,
        upc=upc,
        epid=epid,
        category_id=category_id,
        raw_title=title,
        title=title,
        weight_oz=weight_oz,
        specifics=specifics,
        fitment=fitment,
        image_urls=image_urls,
        referer_url=source_url,
        sku=make_sku(brand, mpn),
        images=[ImageAsset(index=i + 1, source_url=url) for i, url in enumerate(image_urls)],
    )
    product.log(f"eBay GetItem extracted item {extract_ebay_item_id(source_url) or ''}".strip())
    return product


async def clone_ebay_listing(
    url: str,
    client: httpx.AsyncClient | None = None,
    token: str | None = None,
    **kwargs: Any,
) -> ClonedProduct:
    item_id = extract_ebay_item_id(url)
    if not item_id:
        raise ValueError("Could not extract an eBay item ID from the URL")
    token = token or await get_ebay_user_token()
    headers = {
        "X-EBAY-API-SITEID": "100",
        "X-EBAY-API-COMPATIBILITY-LEVEL": "1193",
        "X-EBAY-API-CALL-NAME": "GetItem",
        "X-EBAY-API-IAF-TOKEN": token,
        "Content-Type": "text/xml",
    }
    if client is None:
        async with httpx.AsyncClient(timeout=60) as owned_client:
            response = await owned_client.post(
                EBAY_TRADING_ENDPOINT,
                headers=headers,
                content=build_get_item_request(item_id),
            )
    else:
        response = await client.post(
            EBAY_TRADING_ENDPOINT,
            headers=headers,
            content=build_get_item_request(item_id),
        )
    response.raise_for_status()
    return parse_get_item_response(response.content, url)
