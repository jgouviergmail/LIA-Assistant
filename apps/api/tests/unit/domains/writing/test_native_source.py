"""Native revisions preserve independent package deltas and immutable editor anchors."""

from io import BytesIO
from uuid import uuid4
from zipfile import ZIP_DEFLATED, ZipFile

import pytest
from docx import Document
from lxml import etree

from src.domains.writing.schemas import Content, CreateDocument
from src.domains.writing.word_files import import_word, new_word
from src.domains.writing.word_package import MAIN, WORD
from src.domains.writing.word_source import NativeWordSource, package_delta, same_package

pytestmark = pytest.mark.unit


def _changed(raw: bytes, *, text: str = "Edited", image: bytes | None = None) -> bytes:
    with ZipFile(BytesIO(raw)) as package:
        parts = {part.filename: package.read(part) for part in package.infolist()}
    body = etree.fromstring(parts[MAIN])
    node = next(body.iter(WORD + "t"))
    node.text = text
    parts[MAIN] = etree.tostring(body)
    if image is not None:
        parts["word/media/retained.bin"] = image
    output = BytesIO()
    with ZipFile(output, "w", compression=ZIP_DEFLATED) as package:
        for name, content in parts.items():
            package.writestr(name, content)
    return output.getvalue()


def _package() -> bytes:
    _, raw = new_word(
        CreateDocument(command_id=uuid4(), title="Draft", format="docx", text="Original")
    )
    return _changed(raw, text="Original", image=bytes(range(256)) * 400)


def test_text_deltas_do_not_repeat_unchanged_media_or_depend_on_the_previous_delta() -> None:
    raw = _package()
    first = _changed(raw, text="First")
    second = _changed(raw, text="Second")
    delta = package_delta(raw, first)
    other = package_delta(raw, second)
    assert delta is not None and other is not None
    assert "word/media/retained.bin" not in delta.changed_names
    assert same_package(NativeWordSource(raw, delta).materialize(), first)
    assert same_package(NativeWordSource(raw, other).materialize(), second)
    assert (
        import_word(uuid4(), "file.docx", NativeWordSource(raw, delta).materialize()).text
        == "First"
    )
    assert NativeWordSource(raw).materialize() == raw


def test_repacked_identical_parts_do_not_count_as_a_native_change() -> None:
    raw = _package()
    repacked = _changed(raw, text="Original")
    assert same_package(raw, repacked)
    assert package_delta(raw, repacked) is None


def test_native_change_detection_keeps_formatting() -> None:
    raw = _package()
    doc = Document(BytesIO(raw))
    doc.paragraphs[0].runs[0].bold = True
    output = BytesIO()
    doc.save(output)
    assert not same_package(raw, output.getvalue())


def test_snapshot_round_trip_keeps_its_private_delta() -> None:
    raw = _package()
    delta = package_delta(raw, _changed(raw))
    content = Content(title="Draft", text="Edited", word_source_delta=delta)
    assert Content.model_validate_json(content.model_dump_json()).word_source_delta == delta


def test_native_xml_comparison_ignores_editing_ids_but_keeps_picture_wrapping() -> None:
    raw = _package()
    with ZipFile(BytesIO(raw)) as source:
        parts = {part.filename: source.read(part) for part in source.infolist()}
    body = etree.fromstring(parts[MAIN])
    paragraph = next(body.iter(WORD + "p"))
    paragraph.set("{http://schemas.microsoft.com/office/word/2010/wordml}paraId", "BAD0C0DE")
    paragraph.set(WORD + "rsidR", "0000ABCD")

    def encode() -> bytes:
        output = BytesIO()
        with ZipFile(output, "w", compression=ZIP_DEFLATED) as target:
            for name, data in parts.items():
                target.writestr(name, etree.tostring(body) if name == MAIN else data)
        return output.getvalue()

    assert same_package(raw, encode())
    drawing = etree.SubElement(paragraph, WORD + "drawing")
    anchor = etree.SubElement(
        drawing, "{http://schemas.openxmlformats.org/drawingml/2006/wordprocessingDrawing}anchor"
    )
    anchor.set("behindDoc", "1")
    behind = encode()
    anchor.set("behindDoc", "0")
    assert not same_package(behind, encode())
