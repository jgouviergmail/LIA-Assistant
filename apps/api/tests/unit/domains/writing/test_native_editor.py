"""Native selection bindings remain exact through Unicode and paragraph partitions."""

import base64
from io import BytesIO
from uuid import uuid4
from zipfile import ZIP_DEFLATED, ZipFile

import pytest
from docx import Document
from lxml import etree

from src.domains.writing.native_editor import editor_document
from src.domains.writing.schemas import CreateDocument, WordBlock
from src.domains.writing.style_ranges import utf16_length
from src.domains.writing.style_schemas import WordParagraphFormatting, WordParagraphSpan
from src.domains.writing.word_files import new_word, render_word
from src.domains.writing.word_package import MAIN, WORD, open_body

pytestmark = pytest.mark.unit


def test_generated_paragraph_ids_obey_the_word_signed_hex_range() -> None:
    """Office requires a nonzero paragraph identity strictly below 0x80000000."""
    imported, raw = new_word(
        CreateDocument(
            command_id=uuid4(),
            title="Draft",
            format="docx",
            text="\n".join(f"Paragraph {index}" for index in range(128)),
        )
    )
    result = editor_document(raw, imported.word_blocks, revision=1, identity="word-conformance")
    ids = [int(anchor.node_id, 16) for anchor in result.anchors]
    assert len(ids) == 128
    assert len(set(ids)) == len(ids)
    assert all(0 < value < 0x80000000 for value in ids)


def test_native_editor_assigns_stable_ids_and_unicode_bindings_without_changing_the_original() -> (
    None
):
    imported, raw = new_word(
        CreateDocument(command_id=uuid4(), title="Draft", format="docx", text="One 🌿 two\nThree")
    )
    first = editor_document(raw, imported.word_blocks, revision=3, identity="owned-document")
    other = editor_document(raw, imported.word_blocks, revision=3, identity="owned-document")
    assert first == other
    assert [(a.block_id, a.start, a.end) for a in first.anchors] == [(0, 0, 10), (1, 0, 5)]
    assert len({a.node_id for a in first.anchors}) == 2
    assert first.file_base64 is not None
    with ZipFile(BytesIO(base64.b64decode(first.file_base64))) as package:
        ids = [
            p.get("{http://schemas.microsoft.com/office/word/2010/wordml}paraId")
            for p in open_body(package).iter(WORD + "p")
        ]
    assert ids == [a.node_id for a in first.anchors]
    assert render_word(raw, imported.word_blocks) == raw


def test_native_bindings_reverse_the_existing_selected_paragraph_formatting_partition() -> None:
    imported, raw = new_word(
        CreateDocument(command_id=uuid4(), title="Draft", format="docx", text="Before 🌿 after")
    )
    block = WordBlock(
        id=0,
        text=imported.text,
        editable=True,
        paragraph_styles=(
            WordParagraphSpan(start=7, end=9, formatting=WordParagraphFormatting(heading=1)),
        ),
    )
    materialized = render_word(raw, (block,))
    result = editor_document(materialized, (block,), revision=2, identity="owned-document")
    assert [(a.block_id, a.start, a.end) for a in result.anchors] == [
        (0, 0, 7),
        (0, 7, 9),
        (0, 9, utf16_length(block.text)),
    ]


def test_new_word_paper_is_a4_portrait() -> None:
    _, raw = new_word(CreateDocument(command_id=uuid4(), title="Draft", format="docx"))
    section = Document(BytesIO(raw)).sections[0]
    assert round(section.page_width.mm) == 210
    assert round(section.page_height.mm) == 297


def test_native_paragraph_ids_are_unambiguous_after_case_normalization() -> None:
    imported, raw = new_word(
        CreateDocument(command_id=uuid4(), title="Draft", format="docx", text="A\nB\nC\nD")
    )
    name = "{http://schemas.microsoft.com/office/word/2010/wordml}paraId"
    output = BytesIO()
    with ZipFile(BytesIO(raw)) as source, ZipFile(output, "w", compression=ZIP_DEFLATED) as target:
        root = open_body(source)
        for paragraph, value in zip(
            root.iter(WORD + "p"), ("abc01234", "ABC01234", "00000000", "cafebabe"), strict=True
        ):
            paragraph.set(name, value)
        for entry in source.infolist():
            target.writestr(
                entry,
                (
                    etree.tostring(root.getroottree())
                    if entry.filename == MAIN
                    else source.read(entry)
                ),
            )
    result = editor_document(output.getvalue(), imported.word_blocks, revision=1, identity="owned")
    ids = [anchor.node_id for anchor in result.anchors]
    assert len(set(ids)) == 4
    assert all(value == value.upper() and value != "00000000" for value in ids)
    assert ids[-1] == "CAFEBABE"
