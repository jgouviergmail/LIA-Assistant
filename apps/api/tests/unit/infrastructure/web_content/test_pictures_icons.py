"""A product icon through the shared picture decoder: its transparency kept, ICO admitted.

An icon is drawn on whatever the page's theme is: flattened on white (the illustrations'
backdrop) it would show a white square on a dark card. The default stays the
illustrations' — a new keyword opts in — and what is refused stays refused.
"""

from __future__ import annotations

import io

import pytest
from PIL import Image

from src.infrastructure.web_content.pictures import ICON_FORMATS, PictureRefusal, safe_picture

pytestmark = pytest.mark.unit


def _encoded(image: Image.Image, fmt: str) -> bytes:
    buffer = io.BytesIO()
    image.save(buffer, format=fmt)
    return buffer.getvalue()


def test_an_icon_keeps_its_transparency_and_never_grows() -> None:
    with Image.new("RGBA", (32, 32), (0, 0, 0, 0)) as source:
        source.paste((200, 30, 30, 255), (8, 8, 24, 24))
        data = _encoded(source, "PNG")

    result = safe_picture(
        data, max_pixels=10_000, edge=64, quality=90, formats=ICON_FORMATS, backdrop=None
    )

    with Image.open(io.BytesIO(result)) as rendered:
        assert rendered.format == "WEBP"
        assert rendered.size == (32, 32)
        assert rendered.convert("RGBA").getpixel((1, 1))[3] == 0
        assert rendered.convert("RGBA").getpixel((16, 16))[3] == 255


def test_a_favicon_ico_is_admitted_as_an_icon_only() -> None:
    with Image.new("RGBA", (48, 48), (10, 120, 200, 255)) as source:
        data = _encoded(source, "ICO")

    result = safe_picture(
        data, max_pixels=10_000, edge=64, quality=90, formats=ICON_FORMATS, backdrop=None
    )
    with Image.open(io.BytesIO(result)) as rendered:
        assert rendered.size == (48, 48)
    with pytest.raises(PictureRefusal):
        safe_picture(data, max_pixels=10_000, edge=64, quality=90)


def test_an_svg_stays_refused_as_an_icon() -> None:
    with pytest.raises(PictureRefusal):
        safe_picture(
            b'<svg xmlns="http://www.w3.org/2000/svg" onload="alert(1)"></svg>',
            max_pixels=10_000,
            edge=64,
            quality=90,
            formats=ICON_FORMATS,
            backdrop=None,
        )
