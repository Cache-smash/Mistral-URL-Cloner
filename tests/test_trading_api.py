import xml.etree.ElementTree as ET

from models import ClonedProduct, FitmentRow, ImageAsset
from trading_api import build_add_fixed_price_item_xml


def test_build_add_fixed_price_item_xml():
    product = ClonedProduct(
        brand="Dorman",
        mpn="90451",
        title="Dorman Brake Pad 90451",
        description_html="<p>Clean</p>",
        category_id="12345",
        epid="epid-123",
        sku="Dorman-90451_01",
        price=19.99,
        specifics={"Brand": ["Dorman"], "Manufacturer Part Number": ["90451"]},
        fitment=[FitmentRow(year="1978", make="Chevrolet", model="C10")],
        images=[ImageAsset(index=1, source_url="https://example.com/1.jpg", ebay_url="https://i.ebayimg.com/1.jpg")],
    )
    payload = build_add_fixed_price_item_xml(product, {"postal_code": "28739"})
    root = ET.fromstring(payload)
    assert root.tag.endswith("AddFixedPriceItemRequest")
    text = payload.decode()
    assert "Dorman-90451_01" in text
    assert "https://i.ebayimg.com/1.jpg" in text
    assert "epid-123" in text
    assert "1978" in text
    assert "28739" in text
