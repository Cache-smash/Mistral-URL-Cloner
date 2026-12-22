from __future__ import annotations

from typing import Any

from pydantic import BaseModel, Field


class FitmentRow(BaseModel):
    year: str | None = None
    make: str = ""
    model: str = ""
    trim: str | None = None
    engine: str | None = None
    notes: str | None = None
    mvl_valid: bool | None = None


class ImageAsset(BaseModel):
    index: int = 1
    source_url: str = ""
    ebay_url: str | None = None
    cloudinary_url: str | None = None
    status: str = "pending"
    error: str | None = None
    content: bytes | None = Field(default=None, exclude=True)


class ClonedProduct(BaseModel):
    source_site: str = ""
    source_url: str = ""
    brand: str = ""
    mpn: str = ""
    upc: str | None = None
    epid: str | None = None
    category_id: str | None = None
    raw_title: str = ""
    title: str = ""
    subtitle: str = ""
    description_html: str = ""
    weight_oz: float | None = None
    specifics: dict[str, list[str]] = Field(default_factory=dict)
    fitment: list[FitmentRow] = Field(default_factory=list)
    image_urls: list[str] = Field(default_factory=list)
    referer_url: str = ""
    sku: str = ""
    condition_id: str = "1000"
    price: float | None = None
    quantity: int = 1
    images: list[ImageAsset] = Field(default_factory=list)
    status_log: list[str] = Field(default_factory=list)
    extra: dict[str, Any] = Field(default_factory=dict)

    def log(self, message: str) -> None:
        self.status_log.append(message)


class CloneRequest(BaseModel):
    urls: list[str] = Field(min_length=1)
    condition_id: str = "1000"
    price_markup_percent: float | None = None
    weight_override_oz: float | None = None
    process_images: bool = True


class ExportRequest(BaseModel):
    products: list[ClonedProduct] = Field(min_length=1)
    defaults: dict[str, Any] = Field(default_factory=dict)


class PublishRequest(BaseModel):
    product: ClonedProduct
    defaults: dict[str, Any] = Field(default_factory=dict)
