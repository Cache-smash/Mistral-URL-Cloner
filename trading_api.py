from __future__ import annotations

import xml.etree.ElementTree as ET
from typing import Any

import httpx

from adapters.common import make_sku
from config import get_ebay_user_token
from models import ClonedProduct

EBAY_TRADING_ENDPOINT = "https://api.ebay.com/ws/api.dll"
NAMESPACE = "urn:ebay:api:SpeakCTM:member:III"


def _sub(parent: ET.Element, tag: str, text: Any = None) -> ET.Element:
    child = ET.SubElement(parent, tag)
    if text is not None and str(text) != "":
        child.text = str(text)
    return child


def build_add_fixed_price_item_xml(product: ClonedProduct, defaults: dict[str, Any] | None = None) -> bytes:
    defaults = defaults or {}
    ET.register_namespace("", NAMESPACE)
    root = ET.Element("AddFixedPriceItemRequest", {"xmlns": NAMESPACE})
    item = _sub(root, "Item")
    _sub(item, "Title", product.title or product.raw_title)
    _sub(item, "Description", product.description_html)
    _sub(item, "ConditionID", product.condition_id)
    _sub(item, "Country", defaults.get("country", "US"))
    _sub(item, "Currency", defaults.get("currency", "USD"))
    _sub(item, "PostalCode", defaults.get("postal_code", "28792"))
    _sub(item, "Location", defaults.get("location", ""))
    _sub(item, "ListingType", "FixedPriceItem")
    _sub(item, "ListingDuration", defaults.get("duration", "GTC"))
    _sub(item, "DispatchTimeMax", defaults.get("dispatch_time_max", 1))
    _sub(item, "SKU", product.sku or make_sku(product.brand, product.mpn or "Unknown"))
    _sub(item, "Quantity", product.quantity)
    if product.price is not None:
        _sub(item, "StartPrice", f"{product.price:.2f}")
    if product.category_id:
        primary_category = _sub(item, "PrimaryCategory")
        _sub(primary_category, "CategoryID", product.category_id)

    if product.image_urls or product.images:
        pictures = _sub(item, "PictureDetails")
        urls = [image.ebay_url for image in product.images if image.ebay_url]
        if not urls:
            urls = product.image_urls
        for url in urls[:24]:
            _sub(pictures, "PictureURL", url)

    if product.specifics:
        specifics = _sub(item, "ItemSpecifics")
        for name, values in product.specifics.items():
            for value in values:
                name_value = _sub(specifics, "NameValueList")
                _sub(name_value, "Name", name)
                _sub(name_value, "Value", value)

    if product.fitment:
        compatibility_list = _sub(item, "ItemCompatibilityList")
        for fit in product.fitment:
            compatibility = _sub(compatibility_list, "Compatibility")
            _sub(compatibility, "Year", fit.year)
            _sub(compatibility, "Make", fit.make)
            _sub(compatibility, "Model", fit.model)
            _sub(compatibility, "Trim", fit.trim)
            _sub(compatibility, "Engine", fit.engine)
            _sub(compatibility, "Notes", fit.notes)

    if product.epid:
        product_details = _sub(item, "ProductListingDetails")
        _sub(product_details, "ProductReferenceID", product.epid)

    profiles = _sub(item, "SellerProfiles")
    for tag, key in (
        ("PaymentProfile", "payment_profile_name"),
        ("ReturnProfile", "return_profile_name"),
        ("ShippingProfile", "shipping_profile_name"),
    ):
        value = defaults.get(key)
        if value:
            profile = _sub(profiles, tag)
            _sub(profile, "ProfileName", value)

    if product.weight_oz is not None or defaults.get("package_length"):
        package = _sub(item, "ShippingPackageDetails")
        if product.weight_oz is not None:
            major = int(product.weight_oz // 16)
            minor = round(product.weight_oz - major * 16, 2)
            _sub(package, "WeightMajor", major)
            _sub(package, "WeightMinor", minor)
        _sub(package, "PackageLength", defaults.get("package_length"))
        _sub(package, "PackageWidth", defaults.get("package_width"))
        _sub(package, "PackageDepth", defaults.get("package_depth"))

    _sub(root, "WarningLevel", "High")
    _sub(root, "ErrorLanguage", "en_US")
    _sub(root, "Version", "1193")
    return ET.tostring(root, encoding="utf-8", xml_declaration=True)


async def publish_product(product: ClonedProduct, defaults: dict[str, Any] | None = None) -> dict[str, Any]:
    token = await get_ebay_user_token()
    headers = {
        "X-EBAY-API-SITEID": "100",
        "X-EBAY-API-COMPATIBILITY-LEVEL": "1193",
        "X-EBAY-API-CALL-NAME": "AddFixedPriceItem",
        "X-EBAY-API-IAF-TOKEN": token,
        "Content-Type": "text/xml",
    }
    payload = build_add_fixed_price_item_xml(product, defaults)
    async with httpx.AsyncClient(timeout=60) as client:
        response = await client.post(EBAY_TRADING_ENDPOINT, headers=headers, content=payload)
    response.raise_for_status()
    root = ET.fromstring(response.content)
    ack = root.findtext("{*}Ack")
    if ack and ack.lower() not in {"success", "warning"}:
        errors = [node.text for node in root.findall(".//{*}LongMessage") if node.text]
        raise RuntimeError("eBay AddFixedPriceItem failed: " + ("; ".join(errors) or ack))
    item_id = root.findtext(".//{*}ItemID")
    return {"ack": ack, "item_id": item_id}
