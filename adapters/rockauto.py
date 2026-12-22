from __future__ import annotations

from typing import Any
from urllib.parse import parse_qs, urlparse

from bs4 import BeautifulSoup

from models import ClonedProduct, FitmentRow, ImageAsset

from .browser_manager import browser_manager
from .common import (
    absolute_url,
    clean_text,
    find_specific,
    is_product_image_url,
    make_sku,
    weight_to_oz,
)


def _is_fitment_header(cells: list[str]) -> bool:
    lowered = {cell.lower() for cell in cells}
    return "make" in lowered and "model" in lowered and ("year" in lowered or "years" in lowered)


def _table_matrix(table: Any) -> list[list[str]]:
    matrix: list[list[str]] = []
    for row in table.find_all("tr"):
        cells = [clean_text(cell.get_text(" ", strip=True)) for cell in row.find_all(["th", "td"])]
        if cells:
            matrix.append(cells)
    return matrix


def parse_rockauto_html(html: str, url: str) -> ClonedProduct:
    soup = BeautifulSoup(html, "lxml")
    title_node = soup.find("h1") or soup.find("title")
    raw_title = clean_text(title_node.get_text(" ", strip=True)) if title_node else ""

    specifics: dict[str, list[str]] = {}
    fitment: list[FitmentRow] = []
    for table in soup.find_all("table"):
        matrix = _table_matrix(table)
        if not matrix:
            continue
        header = matrix[0]
        if _is_fitment_header(header):
            lowered = [cell.lower() for cell in header]
            for row in matrix[1:]:
                row_map = {lowered[i]: row[i] if i < len(row) else "" for i in range(len(lowered))}
                year = row_map.get("year") or row_map.get("years") or None
                make = row_map.get("make", "")
                model = row_map.get("model", "")
                if not any((year, make, model)):
                    continue
                fitment.append(
                    FitmentRow(
                        year=year,
                        make=make,
                        model=model,
                        trim=row_map.get("trim") or None,
                        engine=row_map.get("engine") or row_map.get("engines") or None,
                        notes=row_map.get("notes") or None,
                    )
                )
            continue
        for row in matrix:
            if len(row) >= 2 and row[0] and row[0].lower() not in {"make", "model", "year"}:
                key = row[0].rstrip(":")
                value = " | ".join(cell for cell in row[1:] if cell)
                if key and value:
                    specifics.setdefault(key, [])
                    if value not in specifics[key]:
                        specifics[key].append(value)

    images: list[str] = []
    selectors = (
        "#imageGallery img",
        ".image-gallery img",
        ".product-image img",
        ".part-image img",
        "main img",
    )
    for selector in selectors:
        for img in soup.select(selector):
            candidate = img.get("data-src") or img.get("data-original") or img.get("src") or ""
            candidate = absolute_url(url, candidate)
            if is_product_image_url(candidate) and candidate not in images:
                images.append(candidate)

    query = parse_qs(urlparse(url).query)
    mpn_from_url = (query.get("partnumber") or query.get("partNumber") or [""])[0]
    brand = find_specific(specifics, "Brand", "Make") or ""
    mpn = find_specific(specifics, "Part Number", "Part #", "MPN", "OEM Part Number") or mpn_from_url or ""
    upc = find_specific(specifics, "UPC", "EAN", "GTIN")
    weight = find_specific(specifics, "Weight", "Item Weight", "Shipping Weight")

    product = ClonedProduct(
        source_site="rockauto",
        source_url=url,
        brand=brand,
        mpn=mpn,
        upc=upc,
        raw_title=raw_title,
        title=raw_title,
        weight_oz=weight_to_oz(weight),
        specifics=specifics,
        fitment=fitment,
        image_urls=images,
        referer_url=url,
        sku=make_sku(brand, mpn or "Unknown"),
        images=[ImageAsset(index=i + 1, source_url=image) for i, image in enumerate(images)],
    )
    product.log("RockAuto part info parsed via Camoufox")
    return product


async def clone_rockauto_listing(url: str, **kwargs: Any) -> ClonedProduct:
    html = await browser_manager.render_html(url)
    return parse_rockauto_html(html, url)
