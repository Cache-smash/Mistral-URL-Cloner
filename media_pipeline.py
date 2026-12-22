from __future__ import annotations

import asyncio
import hashlib
import io
import logging
import os
import time
from typing import Any

import httpx
from PIL import Image, ImageOps

import pillow_avif  # noqa: F401 - registers AVIF decoding with Pillow
from adapters.browser_manager import browser_manager
from adapters.common import make_sku, sanitize_token
from config import get_ebay_user_token
from db import store
from models import ClonedProduct, ImageAsset

logger = logging.getLogger(__name__)
MAX_IMAGE_BYTES = 12 * 1024 * 1024
USER_AGENT = "Mozilla/5.0 (Windows NT 11; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0 Safari/537.36"


async def fetch_raw_bytes(url: str, referer: str, client: httpx.AsyncClient) -> tuple[bytes, str]:
    headers = {"User-Agent": USER_AGENT, "Referer": referer or url}
    try:
        response = await client.get(url, headers=headers, follow_redirects=True, timeout=30)
        response.raise_for_status()
        content_type = response.headers.get("content-type", "")
        content = response.content
        if (
            response.status_code in {403, 429}
            or "text/html" in content_type
            or len(content) < 5000
        ):
            raise httpx.HTTPError("Blocked or invalid image response")
        return content, content_type
    except (httpx.HTTPError, ValueError):
        content, content_type = await browser_manager.fetch_bytes(url, referer or url)
        if "text/html" in content_type or len(content) < 5000:
            raise ValueError("Image endpoint returned HTML or a tracking stub")
        return content, content_type


def normalize_image(content: bytes) -> bytes:
    with Image.open(io.BytesIO(content)) as opened:
        opened.load()
        image = ImageOps.exif_transpose(opened)
        has_transparency = image.mode in {"RGBA", "LA"} or (image.mode == "P" and "transparency" in image.info)
        if has_transparency:
            rgba = image.convert("RGBA")
            background = Image.new("RGBA", rgba.size, (255, 255, 255, 255))
            image = Image.alpha_composite(background, rgba).convert("RGB")
        else:
            image = image.convert("RGB")
        image = ImageOps.autocontrast(image, cutoff=0.5)
        if max(image.size) < 500:
            raise ValueError(f"Image is too small: {image.size[0]}x{image.size[1]}")
        image.thumbnail((1600, 1600), Image.Resampling.LANCZOS)
        canvas = Image.new("RGB", (1600, 1600), (255, 255, 255))
        offset = ((1600 - image.width) // 2, (1600 - image.height) // 2)
        canvas.paste(image, offset)
        output = io.BytesIO()
        canvas.save(output, format="JPEG", quality=90, optimize=True)
        data = output.getvalue()
        if len(data) > MAX_IMAGE_BYTES:
            raise ValueError("Normalized JPEG exceeds 12 MB")
        return data


def _find_image_url(value: Any) -> str | None:
    if isinstance(value, dict):
        for key, nested in value.items():
            if isinstance(nested, str) and "i.ebayimg.com" in nested:
                return nested
            found = _find_image_url(nested)
            if found:
                return found
    elif isinstance(value, list):
        for item in value:
            found = _find_image_url(item)
            if found:
                return found
    return None


async def upload_eps(client: httpx.AsyncClient, content: bytes, token: str) -> str:
    response = await client.post(
        "https://apim.ebay.com/commerce/media/v1_beta/image/create_image_from_file",
        headers={"Authorization": f"Bearer {token}"},
        files={"file": ("image.jpg", content, "image/jpeg")},
        timeout=60,
    )
    response.raise_for_status()
    url = _find_image_url(response.json())
    if not url:
        raise RuntimeError("eBay Media API response did not include an i.ebayimg.com URL")
    return url


async def upload_cloudinary(
    client: httpx.AsyncClient,
    content: bytes,
    brand: str,
    mpn: str,
    index: int,
) -> str:
    cloud_name = os.environ.get("CLOUDINARY_CLOUD_NAME")
    api_key = os.environ.get("CLOUDINARY_API_KEY")
    api_secret = os.environ.get("CLOUDINARY_API_SECRET")
    if not all((cloud_name, api_key, api_secret)):
        raise RuntimeError("Cloudinary environment variables are not configured")
    timestamp = str(int(time.time()))
    folder = f"parts/{sanitize_token(brand) or 'unknown'}/{sanitize_token(mpn) or 'unknown'}"
    public_id = make_sku(brand, mpn, index)
    signature_source = f"folder={folder}&public_id={public_id}&timestamp={timestamp}{api_secret}"
    signature = hashlib.sha1(signature_source.encode("utf-8")).hexdigest()
    data = {
        "api_key": api_key,
        "timestamp": timestamp,
        "signature": signature,
        "folder": folder,
        "public_id": public_id,
    }
    response = await client.post(
        f"https://api.cloudinary.com/v1_1/{cloud_name}/image/upload",
        data=data,
        files={"file": ("image.jpg", content, "image/jpeg")},
        timeout=60,
    )
    response.raise_for_status()
    url = response.json().get("secure_url")
    if not url:
        raise RuntimeError("Cloudinary response did not include secure_url")
    return url


async def process_product_images(
    product: ClonedProduct,
    client: httpx.AsyncClient | None = None,
    upload_eps: bool = True,
    upload_cloudinary: bool = True,
) -> ClonedProduct:
    if not product.images and product.image_urls:
        product.images = [ImageAsset(index=i + 1, source_url=url) for i, url in enumerate(product.image_urls)]
    product.images = product.images[:24]
    owns_client = client is None
    if owns_client:
        client = httpx.AsyncClient()
    assert client is not None
    token: str | None = None
    if upload_eps:
        try:
            token = await get_ebay_user_token()
        except Exception as exc:
            product.log(f"eBay OAuth unavailable for image uploads: {type(exc).__name__}")
            upload_eps = False

    for asset in product.images:
        try:
            raw, _ = await fetch_raw_bytes(asset.source_url, product.referer_url or product.source_url, client)
            asset.content = normalize_image(raw)
            asset.status = "normalized"
        except Exception as exc:
            asset.status = "error"
            asset.error = f"Normalization failed: {type(exc).__name__}"
            product.log(f"Image {asset.index} normalization failed: {type(exc).__name__}")
            continue

        eps_task = upload_eps_and_update(client, asset, token) if upload_eps and token else asyncio.sleep(0)
        cloud_task = upload_cloudinary_and_update(client, product, asset) if upload_cloudinary else asyncio.sleep(0)
        await asyncio.gather(eps_task, cloud_task)

    if owns_client and client is not None:
        await client.aclose()
    product.log(f"Image pipeline processed {len(product.images)} photo(s)")
    return product


async def upload_eps_and_update(client: httpx.AsyncClient, asset: ImageAsset, token: str) -> None:
    try:
        assert asset.content is not None
        asset.ebay_url = await upload_eps(client, asset.content, token)
        asset.status = "uploaded"
    except Exception as exc:
        asset.status = "error"
        asset.error = f"eBay EPS upload failed: {type(exc).__name__}"


async def upload_cloudinary_and_update(client: httpx.AsyncClient, product: ClonedProduct, asset: ImageAsset) -> None:
    try:
        assert asset.content is not None
        asset.cloudinary_url = await upload_cloudinary(
            client, asset.content, product.brand, product.mpn or "Unknown", asset.index
        )
        if asset.status == "normalized":
            asset.status = "archived"
    except Exception as exc:
        asset.status = "error" if asset.status == "normalized" else asset.status
        asset.error = f"Cloudinary upload failed: {type(exc).__name__}"
        store.enqueue_cloudinary_retry(
            product.brand,
            product.mpn or "Unknown",
            asset.index,
            asset.source_url,
            {"error": type(exc).__name__},
        )
