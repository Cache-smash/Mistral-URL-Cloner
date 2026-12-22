from __future__ import annotations

from urllib.parse import urlparse

from . import amazon, ebay, generic, napa, rockauto
from .common import extract_asin, extract_ebay_item_id

ADAPTERS = {
    "ebay": ebay.clone_ebay_listing,
    "amazon": amazon.clone_amazon_listing,
    "rockauto": rockauto.clone_rockauto_listing,
    "napa": napa.clone_napa_listing,
    "generic": generic.clone_generic_listing,
}


def source_site_for_url(url: str) -> str:
    host = urlparse(url).netloc.lower()
    if "ebay." in host:
        return "ebay"
    if "amazon." in host:
        return "amazon"
    if "rockauto." in host:
        return "rockauto"
    if "napaonline." in host:
        return "napa"
    return "generic"


async def clone_url(url: str, **kwargs):
    site = source_site_for_url(url)
    if site == "ebay" and not extract_ebay_item_id(url):
        raise ValueError("Could not extract an eBay item ID from the URL")
    if site == "amazon" and not extract_asin(url):
        raise ValueError("Could not extract an Amazon ASIN from the URL")
    return await ADAPTERS[site](url, **kwargs)
