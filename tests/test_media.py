import io

import pytest
from PIL import Image

from media_pipeline import normalize_image


def test_normalize_image_produces_white_square_jpeg():
    source = Image.new("RGBA", (800, 600), (255, 0, 0, 0))
    buffer = io.BytesIO()
    source.save(buffer, format="PNG")
    output = normalize_image(buffer.getvalue())
    with Image.open(io.BytesIO(output)) as image:
        assert image.format == "JPEG"
        assert image.size == (1600, 1600)
        assert image.getpixel((0, 0)) == (255, 255, 255)


def test_normalize_image_rejects_tiny_images():
    source = Image.new("RGB", (100, 100), (255, 255, 255))
    buffer = io.BytesIO()
    source.save(buffer, format="PNG")
    with pytest.raises(ValueError):
        normalize_image(buffer.getvalue())
