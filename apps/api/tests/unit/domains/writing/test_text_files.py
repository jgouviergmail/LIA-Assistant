"""Round-trips preserve the source's encoding and the user's editable text."""

import codecs
from uuid import uuid4

import pytest

from src.core.exceptions import BaseAPIException
from src.domains.writing.text_files import editorial_text, import_text, plain_export

pytestmark = pytest.mark.unit


@pytest.mark.parametrize(
    ("original", "encoded"),
    [
        (codecs.BOM_UTF8 + b"# Caf\xc3\xa9\r\n", codecs.BOM_UTF8 + b"# Caf\xc3\xa9!\r\n"),
        ("# Café\n".encode("utf-16"), "# Café!\n".encode("utf-16")),
        (b"# Caf\xc3\xa9\n", b"# Caf\xc3\xa9!\n"),
    ],
)
def test_markdown_roundtrip(original: bytes, encoded: bytes) -> None:
    parsed = import_text(uuid4(), "notes.MD", original)
    assert parsed.text == "# Café\n"
    assert plain_export(parsed.text, original) == original
    assert plain_export("# Café!\n", original) == encoded


def test_mixed_newlines_preserve_the_exact_untouched_original() -> None:
    raw = b"title\r\n\tbody\n"
    assert plain_export(editorial_text(raw), raw) == raw


@pytest.mark.parametrize("raw", [b"\xffplain", b"valid\x00fake"])
def test_ambiguous_binary_data_is_refused(raw: bytes) -> None:
    with pytest.raises(BaseAPIException) as caught:
        import_text(uuid4(), "notes.txt", raw)
    assert caught.value.status_code == 415
