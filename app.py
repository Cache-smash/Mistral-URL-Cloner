from __future__ import annotations

import asyncio
import csv
import io
import logging
import sys
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any

import httpx
from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse, Response
from fastapi.staticfiles import StaticFiles

from adapters import clone_url
from adapters.browser_manager import browser_manager
from config import load_defaults, save_defaults, secret_status, validate_secret_presence
from db import store
from ebay_export import seller_hub_csv_rows
from enrichment import enrich_product
from media_pipeline import process_product_images
from models import CloneRequest, ExportRequest, PublishRequest
from trading_api import publish_product

ROOT = Path(__file__).resolve().parent
STATIC_DIR = ROOT / "static"
logging.basicConfig(level=logging.INFO, format="%(levelname)s %(name)s: %(message)s")
logger = logging.getLogger(__name__)

if sys.platform == "win32" and hasattr(asyncio, "WindowsProactorEventLoopPolicy"):
    asyncio.set_event_loop_policy(asyncio.WindowsProactorEventLoopPolicy())


@asynccontextmanager
async def lifespan(app: FastAPI):
    validate_secret_presence()
    yield
    await browser_manager.close()


app = FastAPI(title="WNCPARTSLNGERS Listing Cloner", lifespan=lifespan)
app.mount("/static", StaticFiles(directory=STATIC_DIR), name="static")


@app.get("/", include_in_schema=False)
async def index() -> FileResponse:
    return FileResponse(STATIC_DIR / "index.html")


@app.get("/api/health")
async def health() -> dict[str, Any]:
    return {"status": "ok", "secrets": secret_status()}


@app.get("/api/defaults")
async def get_defaults() -> dict[str, Any]:
    return load_defaults()


@app.put("/api/defaults")
async def update_defaults(defaults: dict[str, Any]) -> dict[str, Any]:
    save_defaults(defaults)
    return defaults


@app.get("/api/history")
async def history() -> list[dict[str, Any]]:
    return store.list_history()


@app.post("/api/clone")
async def clone(request: CloneRequest) -> dict[str, Any]:
    products = []
    errors: list[dict[str, str]] = []
    defaults = load_defaults()
    async with httpx.AsyncClient(timeout=60, follow_redirects=True) as client:
        for url in request.urls:
            try:
                product = await clone_url(url, client=client)
                product.condition_id = request.condition_id
                if request.weight_override_oz is not None:
                    product.weight_oz = request.weight_override_oz
                base_price = product.extra.get("price")
                if base_price is not None:
                    markup = request.price_markup_percent
                    if markup is None:
                        markup = float(defaults.get("price_markup_percent", 0) or 0)
                    product.price = round(float(base_price) * (1 + markup / 100), 2)
                await enrich_product(product)
                if request.process_images and product.image_urls:
                    await process_product_images(product, client=client)
                store.save_history(url, product.model_dump(mode="json"))
                products.append(product)
            except Exception as exc:
                logger.exception("Clone failed for %s", url)
                errors.append({"url": url, "error": f"{type(exc).__name__}: {exc}"})
    return {"products": [product.model_dump(mode="json") for product in products], "errors": errors}


@app.post("/api/export/csv")
async def export_csv(request: ExportRequest) -> Response:
    defaults = load_defaults()
    defaults.update(request.defaults)
    rows = seller_hub_csv_rows(request.products, defaults)
    buffer = io.StringIO(newline="")
    writer = csv.writer(buffer)
    writer.writerows(rows)
    return Response(
        content=buffer.getvalue(),
        media_type="text/csv; charset=utf-8",
        headers={"Content-Disposition": "attachment; filename=ebay_motors_listings.csv"},
    )


@app.post("/api/publish")
async def publish(request: PublishRequest) -> dict[str, Any]:
    defaults = load_defaults()
    defaults.update(request.defaults)
    try:
        return await publish_product(request.product, defaults)
    except Exception as exc:
        raise HTTPException(status_code=502, detail=f"Publish failed: {type(exc).__name__}: {exc}") from exc


def main() -> None:
    import uvicorn

    uvicorn.run("app:app", host="127.0.0.1", port=8000)


if __name__ == "__main__":
    main()
