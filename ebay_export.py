from __future__ import annotations

import csv
import re
from pathlib import Path
from typing import Any, Iterable

from adapters.common import make_sku
from models import ClonedProduct, FitmentRow

SITE_HEADER = "Action(SiteID=eBayMotors|Country=US|Currency=USD|Version=1193|CC=UTF-8)"

CORE_COLUMNS = [
    "Action",
    "CustomLabel",
    "Category",
    "StoreCategory",
    "StoreCategory2",
    "Title",
    "Subtitle",
    "Description",
    "ConditionID",
    "ConditionDescription",
    "PicURL",
    "Quantity",
    "Format",
    "StartPrice",
    "Duration",
    "Location",
    "PostalCode",
    "DispatchTimeMax",
    "PaymentProfileName",
    "ReturnProfileName",
    "ShippingProfileName",
    "WeightMajor",
    "WeightMinor",
    "PackageLength",
    "PackageWidth",
    "PackageDepth",
    "Relationship",
    "RelationshipDetails",
]


def _clean_relationship_value(value: str | None) -> str:
    if not value:
        return ""
    cleaned = re.sub(r"[|=]", " ", str(value))
    return re.sub(r"\s+", " ", cleaned).strip()


def format_relationship_details(fit: FitmentRow) -> str:
    parts: list[str] = []
    values = (
        ("Year", fit.year),
        ("Make", fit.make),
        ("Model", fit.model),
        ("Trim", fit.trim),
        ("Engine", fit.engine),
        ("Notes", fit.notes),
    )
    for name, value in values:
        cleaned = _clean_relationship_value(value)
        if cleaned:
            parts.append(f"{name}={cleaned}")
    return "|".join(parts)


def _weight_parts(weight_oz: float | None) -> tuple[str, str]:
    if weight_oz is None:
        return "", ""
    major = int(weight_oz // 16)
    minor = round(weight_oz - major * 16, 2)
    return str(major), str(minor).rstrip("0").rstrip(".") if "." in str(minor) else str(minor)


def _dynamic_columns(products: Iterable[ClonedProduct]) -> list[str]:
    columns: list[str] = []
    for product in products:
        for name in product.specifics:
            column = f"C:{name}"
            if column not in columns:
                columns.append(column)
        if product.epid:
            column = "P:EPID"
            if column not in columns:
                columns.append(column)
        if product.upc:
            column = "P:UPC"
            if column not in columns:
                columns.append(column)
    return columns


def _parent_row(product: ClonedProduct, defaults: dict[str, Any], columns: list[str]) -> list[str]:
    row = {column: "" for column in columns}
    sku = product.sku or make_sku(product.brand, product.mpn or "Unknown")
    row.update(
        {
            "Action": "Add",
            "CustomLabel": sku,
            "Category": product.category_id or "",
            "Title": product.title or product.raw_title,
            "Subtitle": product.subtitle or " ".join(part for part in (product.brand, product.mpn) if part),
            "Description": product.description_html,
            "ConditionID": product.condition_id,
            "PicURL": "|".join(image.ebay_url for image in product.images if image.ebay_url),
            "Quantity": str(product.quantity),
            "Format": str(defaults.get("format", "FixedPrice")),
            "StartPrice": f"{product.price:.2f}" if product.price is not None else "",
            "Duration": str(defaults.get("duration", "GTC")),
            "Location": str(defaults.get("location", "")),
            "PostalCode": str(defaults.get("postal_code", "")),
            "DispatchTimeMax": str(defaults.get("dispatch_time_max", 1)),
            "PaymentProfileName": str(defaults.get("payment_profile_name", "")),
            "ReturnProfileName": str(defaults.get("return_profile_name", "")),
            "ShippingProfileName": str(defaults.get("shipping_profile_name", "")),
            "PackageLength": str(defaults.get("package_length", "")),
            "PackageWidth": str(defaults.get("package_width", "")),
            "PackageDepth": str(defaults.get("package_depth", "")),
        }
    )
    major, minor = _weight_parts(product.weight_oz)
    row["WeightMajor"] = major
    row["WeightMinor"] = minor
    for name, values in product.specifics.items():
        row[f"C:{name}"] = "|".join(values)
    if product.epid:
        row["P:EPID"] = product.epid
    if product.upc:
        row["P:UPC"] = product.upc
    return [row[column] for column in columns]


def _child_row(fit: FitmentRow, columns: list[str]) -> list[str]:
    row = {column: "" for column in columns}
    row["Relationship"] = "Compatibility"
    row["RelationshipDetails"] = format_relationship_details(fit)
    return [row[column] for column in columns]


def seller_hub_csv_rows(products: list[ClonedProduct], defaults: dict[str, Any] | None = None) -> list[list[str]]:
    defaults = defaults or {}
    columns = CORE_COLUMNS + _dynamic_columns(products)
    rows: list[list[str]] = [[SITE_HEADER], columns]
    for product in products:
        rows.append(_parent_row(product, defaults, columns))
        for fit in product.fitment:
            rows.append(_child_row(fit, columns))
    return rows


def write_seller_hub_csv(
    products: list[ClonedProduct],
    path: str | Path,
    defaults: dict[str, Any] | None = None,
) -> Path:
    target = Path(path)
    with target.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.writer(handle)
        writer.writerows(seller_hub_csv_rows(products, defaults))
    return target
