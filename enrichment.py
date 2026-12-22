from __future__ import annotations

import html
import logging
import os
import re
from pathlib import Path
from typing import Any, Iterable

import httpx

from config import get_ebay_user_token
from models import ClonedProduct, FitmentRow

from adapters.common import find_specific

logger = logging.getLogger(__name__)

MAKE_ALIASES = {
    "chevy": "Chevrolet",
    "chevrolet": "Chevrolet",
    "chevrolet motor division": "Chevrolet",
    "vw": "Volkswagen",
    "volkswagen": "Volkswagen",
    "mercedes": "Mercedes-Benz",
    "mercedes-benz": "Mercedes-Benz",
    "bmw": "BMW",
    "gmc": "GMC",
    "ram": "Ram",
    "dodge": "Dodge",
    "ford": "Ford",
    "toyota": "Toyota",
    "honda": "Honda",
    "nissan": "Nissan",
    "subaru": "Subaru",
    "jeep": "Jeep",
}


def normalize_make(make: str | None) -> str:
    if not make:
        return ""
    cleaned = re.sub(r"\s+", " ", make.strip())
    return MAKE_ALIASES.get(cleaned.lower(), cleaned)


def expand_years(year: str | None) -> list[str]:
    if not year:
        return [None]  # type: ignore[list-item]
    text = str(year).strip()
    match = re.fullmatch(r"(\d{4})\s*[-–]\s*(\d{4})", text)
    if match:
        start, end = int(match.group(1)), int(match.group(2))
        if start <= end and end - start <= 60:
            return [str(value) for value in range(start, end + 1)]
    return [text]


def normalize_fitment(rows: Iterable[FitmentRow]) -> list[FitmentRow]:
    normalized: list[FitmentRow] = []
    for row in rows:
        make = normalize_make(row.make)
        model = re.sub(r"\s+", " ", row.model.strip())
        if not make and not model:
            continue
        for year in expand_years(row.year):
            normalized.append(
                FitmentRow(
                    year=year,
                    make=make,
                    model=model,
                    trim=(row.trim or None),
                    engine=(row.engine or None),
                    notes=(row.notes or None),
                    mvl_valid=row.mvl_valid,
                )
            )
    return normalized


def _duckdb_connection():
    path = os.environ.get("DUCKDB_PATH")
    if not path or not Path(path).exists():
        return None
    try:
        import duckdb

        return duckdb.connect(path, read_only=True)
    except Exception as exc:  # pragma: no cover - local optional database
        logger.warning("Could not open DuckDB catalog: %s", type(exc).__name__)
        return None


def _table_columns(conn: Any, table: str) -> list[str]:
    rows = conn.execute(
        "SELECT column_name FROM information_schema.columns WHERE table_name = ? ORDER BY ordinal_position",
        [table],
    ).fetchall()
    return [str(row[0]) for row in rows]


def _find_table(conn: Any, required: set[str], any_of: set[str] | None = None) -> tuple[str, list[str]] | None:
    tables = [str(row[0]) for row in conn.execute("SHOW TABLES").fetchall()]
    for table in tables:
        columns = _table_columns(conn, table)
        lowered = {column.lower() for column in columns}
        if not required.issubset(lowered):
            continue
        if any_of and not any_of.intersection(lowered):
            continue
        return table, columns
    return None


def validate_fitment_mvl(product: ClonedProduct) -> None:
    conn = _duckdb_connection()
    if conn is None or not product.fitment:
        return
    try:
        found = _find_table(conn, {"year", "make", "model"})
        if not found:
            return
        table, _ = found
        quoted = table.replace('"', '""')
        for row in product.fitment:
            if not row.year or not row.make or not row.model:
                row.mvl_valid = None
                continue
            result = conn.execute(
                f'SELECT COUNT(*) FROM "{quoted}" WHERE CAST(year AS VARCHAR) = ? AND LOWER(make) = LOWER(?) AND LOWER(model) = LOWER(?)',
                [row.year, row.make, row.model],
            ).fetchone()
            row.mvl_valid = bool(result and result[0])
    finally:
        conn.close()


def lookup_local_catalog(product: ClonedProduct) -> None:
    if product.epid and product.category_id:
        return
    conn = _duckdb_connection()
    if conn is None:
        return
    try:
        found = _find_table(conn, {"brand"}, {"mpn", "part_number", "partnumber", "upc", "epid", "category_id"})
        if not found:
            return
        table, columns = found
        lowered = {column.lower(): column for column in columns}
        quoted = table.replace('"', '""')
        brand_col = lowered["brand"]
        mpn_col = next((lowered[name] for name in ("mpn", "part_number", "partnumber") if name in lowered), None)
        upc_col = lowered.get("upc")
        epid_col = lowered.get("epid")
        category_col = lowered.get("category_id") or lowered.get("categoryid")

        clauses: list[str] = []
        params: list[Any] = []
        if product.upc and upc_col:
            clauses.append(f'"{upc_col}" = ?')
            params.append(product.upc)
        elif product.brand and mpn_col:
            clauses.append(f'LOWER("{brand_col}") = LOWER(?)')
            params.append(product.brand)
            clauses.append(f'LOWER("{mpn_col}") = LOWER(?)')
            params.append(product.mpn)
        if not clauses:
            return
        select_cols = []
        if epid_col:
            select_cols.append(f'"{epid_col}" AS epid')
        if category_col:
            select_cols.append(f'"{category_col}" AS category_id')
        if not select_cols:
            return
        query = f'SELECT {", ".join(select_cols)} FROM "{quoted}" WHERE {" AND ".join(clauses)} LIMIT 1'
        row = conn.execute(query, params).fetchone()
        if row:
            if epid_col and row[0]:
                product.epid = str(row[0])
            if category_col and row[-1]:
                product.category_id = str(row[-1])
            product.log("Local DuckDB catalog matched ePID/category")
    finally:
        conn.close()


def _find_key(value: Any, keys: set[str]) -> Any:
    if isinstance(value, dict):
        for key, nested in value.items():
            if key.lower() in keys:
                return nested
            found = _find_key(nested, keys)
            if found is not None:
                return found
    elif isinstance(value, list):
        for item in value:
            found = _find_key(item, keys)
            if found is not None:
                return found
    return None


async def lookup_ebay_taxonomy(product: ClonedProduct) -> None:
    if product.category_id:
        return
    try:
        token = await get_ebay_user_token()
        async with httpx.AsyncClient(timeout=30) as client:
            response = await client.post(
                "https://api.ebay.com/commerce/taxonomy/v1/get_category_suggestions",
                headers={"Authorization": f"Bearer {token}", "Content-Type": "application/json"},
                json={"q": product.title or product.raw_title or product.mpn, "locale": "en-US"},
            )
            response.raise_for_status()
            category_id = _find_key(response.json(), {"categoryid", "category_id"})
            if category_id:
                product.category_id = str(category_id)
                product.log("eBay Taxonomy API suggested a category")
    except Exception as exc:  # pragma: no cover - external API fallback
        product.log(f"eBay Taxonomy lookup skipped: {type(exc).__name__}")


async def lookup_ebay_catalog_epid(product: ClonedProduct) -> None:
    if product.epid or not product.upc:
        return
    try:
        token = await get_ebay_user_token()
        async with httpx.AsyncClient(timeout=30) as client:
            response = await client.post(
                "https://api.ebay.com/commerce/catalog/v1_product/get_product",
                headers={"Authorization": f"Bearer {token}", "Content-Type": "application/json"},
                json={"productId": product.upc},
            )
            response.raise_for_status()
            epid = _find_key(response.json(), {"epid", "productid", "product_reference_id"})
            if epid:
                product.epid = str(epid)
                product.log("eBay Catalog API matched ePID")
    except Exception as exc:  # pragma: no cover - external API fallback
        product.log(f"eBay Catalog lookup skipped: {type(exc).__name__}")


def _trim_title(title: str, max_length: int = 80) -> str:
    title = re.sub(r"\s+", " ", title).strip(" |-, ")
    if len(title) <= max_length:
        return title
    trimmed = title[: max_length - 1].rsplit(" ", 1)[0].rstrip(" |-, ")
    return trimmed or title[:max_length]


def generate_title(product: ClonedProduct) -> str:
    part_name = find_specific(product.specifics, "Part Name", "PartType", "Type", "Part Description") or product.raw_title
    brand = product.brand or "Auto Part"
    mpn = product.mpn or ""
    fitment_summary = ""
    if product.fitment:
        years = sorted({row.year for row in product.fitment if row.year})
        makes = sorted({row.make for row in product.fitment if row.make})
        if years:
            fitment_summary = f"Fits {', '.join(years[:4])}"
            if makes:
                fitment_summary += f" {', '.join(makes[:3])}"
    title = " ".join(part for part in (brand, mpn, part_name, fitment_summary) if part)
    if not title.strip():
        title = product.sku or product.raw_title or "Auto Part"
    return _trim_title(title)


def _spec_rows(product: ClonedProduct) -> str:
    rows: list[str] = []
    for name, values in product.specifics.items():
        if not values:
            continue
        rows.append(
            "<tr><th>{}</th><td>{}</td></tr>".format(
                html.escape(name), html.escape(" | ".join(values))
            )
        )
    return "".join(rows)


def _fitment_rows(product: ClonedProduct) -> str:
    rows: list[str] = []
    for fit in product.fitment:
        cells = [fit.year or "", fit.make, fit.model, fit.trim or "", fit.engine or "", fit.notes or ""]
        rows.append("<tr>" + "".join(f"<td>{html.escape(cell)}</td>" for cell in cells) + "</tr>")
    return "".join(rows)


def generate_description_html(product: ClonedProduct) -> str:
    schema = {
        "@context": "https://schema.org",
        "@type": "Product",
        "name": product.title or product.raw_title,
        "brand": product.brand,
        "mpn": product.mpn,
        "gtin": product.upc,
    }
    import json

    schema_json = json.dumps(schema, ensure_ascii=False).replace("</", "<\\/")
    fitment_table = ""
    if product.fitment:
        fitment_table = f"""
        <h2>Vehicle Fitment</h2>
        <table class=\"fitment\">
          <thead><tr><th>Year</th><th>Make</th><th>Model</th><th>Trim</th><th>Engine</th><th>Notes</th></tr></thead>
          <tbody>{_fitment_rows(product)}</tbody>
        </table>
        """
    return f"""<div style=\"font-family:Arial,Helvetica,sans-serif;color:#111;line-height:1.45;max-width:900px;\">
  <div style=\"display:none;\" itemscope itemtype=\"https://schema.org/Product\"><script type=\"application/ld+json\">{schema_json}</script></div>
  <h1 style=\"font-size:22px;margin:0 0 8px;\">{html.escape(product.title or product.raw_title)}</h1>
  <p style=\"margin:0 0 12px;color:#444;\">WNCPARTSLNGERS Auto Parts</p>
  <table style=\"border-collapse:collapse;width:100%;font-size:14px;\">
    <tbody>{_spec_rows(product)}</tbody>
  </table>
  {fitment_table}
  <p style=\"font-size:12px;color:#666;margin-top:16px;\">All specifications and fitment are provided for reference. Verify compatibility before installation.</p>
</div>"""


async def enrich_product(product: ClonedProduct) -> ClonedProduct:
    product.fitment = normalize_fitment(product.fitment)
    validate_fitment_mvl(product)
    lookup_local_catalog(product)
    await lookup_ebay_taxonomy(product)
    await lookup_ebay_catalog_epid(product)
    if not product.sku:
        from adapters.common import make_sku

        product.sku = make_sku(product.brand, product.mpn or "Unknown")
    product.title = generate_title(product)
    product.description_html = generate_description_html(product)
    product.log("Enrichment, title, and description generated")
    return product
