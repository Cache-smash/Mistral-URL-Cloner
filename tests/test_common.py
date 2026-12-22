import pytest

from adapters.common import (
    extract_asin,
    extract_ebay_item_id,
    is_product_image_url,
    make_sku,
    sanitize_token,
    weight_to_oz,
)


def test_sku_sanitization():
    assert sanitize_token("Dorman Products") == "Dorman-Products"
    assert make_sku("Dorman Products", "90 451") == "Dorman-Products-90-451_01"


def test_url_id_extraction():
    assert extract_ebay_item_id("https://www.ebay.com/itm/123456789012") == "123456789012"
    assert extract_ebay_item_id("https://www.ebay.com/itm/Some-Title/123456789012?var=1") == "123456789012"
    assert extract_asin("https://www.amazon.com/dp/B0ABCDEF12") == "B0ABCDEF12"
    assert extract_asin("https://www.amazon.com/gp/product/B0ABCDEF12/ref=x") == "B0ABCDEF12"


def test_image_filter():
    assert is_product_image_url("https://images.example.com/part.jpg")
    assert not is_product_image_url("https://images.example.com/logo.png")
    assert not is_product_image_url("https://images.example.com/pixel.gif")
    assert not is_product_image_url("https://images.example.com/tracking.jpg")


def test_weight_conversion():
    assert weight_to_oz("2 lb") == 32
    assert weight_to_oz("500 g") == pytest.approx(500 / 28.349523125)
