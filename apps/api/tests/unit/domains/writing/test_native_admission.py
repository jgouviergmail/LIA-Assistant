"""The native package door enforces the insertion budgets, including clipboard content."""

from io import BytesIO

import pytest
from docx import Document
from PIL import Image

from src.core.config import settings
from src.core.exceptions import BaseAPIException
from src.domains.writing.native_admission import validate_native_growth

pytestmark = pytest.mark.unit


def package(rows: int = 0, columns: int = 0, image: bytes | None = None) -> bytes:
    """Create real Office data for the admission boundary."""
    document = Document()
    document.add_paragraph("A draft")
    if rows:
        document.add_table(rows=rows, cols=columns)
    if image is not None:
        document.add_picture(BytesIO(image))
    output = BytesIO()
    document.save(output)
    return output.getvalue()


def test_new_oversize_tables_are_refused_but_retained_ones_can_shrink(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(settings, "writing_max_table_cells", 4)
    with pytest.raises(BaseAPIException) as error:
        validate_native_growth(package(), package(3, 2))
    assert error.value.status_code == 413
    validate_native_growth(package(4, 2), package(3, 2))
    monkeypatch.setattr(settings, "writing_max_table_cells", 0)
    validate_native_growth(package(), package(3, 2))


def test_native_clipboard_cannot_bypass_picture_bytes_or_pixels(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    output = BytesIO()
    Image.new("RGB", (20, 20), (42, 83, 131)).save(output, format="PNG")
    image = output.getvalue()
    with_picture = package(image=image)
    monkeypatch.setattr(settings, "writing_max_image_bytes", len(image) - 1)
    with pytest.raises(BaseAPIException):
        validate_native_growth(package(), with_picture)
    # Lowering an insertion ceiling never removes an already retained picture.
    validate_native_growth(with_picture, with_picture)
    monkeypatch.setattr(settings, "writing_max_image_bytes", 0)
    monkeypatch.setattr(settings, "writing_image_max_pixels", 399)
    with pytest.raises(BaseAPIException):
        validate_native_growth(package(), with_picture)
    monkeypatch.setattr(settings, "writing_image_max_pixels", 0)
    validate_native_growth(package(), with_picture)
