"""Structural edits preserve source words, unrelated package parts and native validity."""

from io import BytesIO
from uuid import uuid4
from zipfile import ZipFile

import pytest
from PIL import Image

from src.core.config import settings
from src.core.exceptions import BaseAPIException
from src.domains.writing.schemas import CreateDocument, WordBlock
from src.domains.writing.style_schemas import WordParagraphFormatting, WordParagraphSpan
from src.domains.writing.word_files import import_word, new_word
from src.domains.writing.word_insertions import InsertWord, insert_word
from src.domains.writing.word_layout import read_word_presentation
from src.domains.writing.word_paragraphs import materialized_cursor
from src.domains.writing.word_structure_schemas import NativeTable

pytestmark = pytest.mark.unit


def test_insertion_cursor_follows_partial_paragraph_formatting_and_prior_splits() -> None:
    blocks = (
        WordBlock(
            id=0,
            text="Alpha 🌱 Omega",
            editable=True,
            paragraph_styles=(
                WordParagraphSpan(start=0, end=5, formatting=WordParagraphFormatting(heading=1)),
            ),
        ),
        WordBlock(id=1, text="Next", editable=True),
    )
    assert materialized_cursor(blocks, 0, 9) == (1, 4)
    assert materialized_cursor(blocks, 1, 2) == (2, 2)


def test_native_insertion_uses_the_materialized_cursor_and_reports_its_focus_target() -> None:
    from src.domains.writing.structure_router import _prepare
    from src.domains.writing.word_files import render_word

    source, raw = new_word(
        CreateDocument(command_id=uuid4(), title="Draft", format="docx", text="Alpha 🌱 Omega")
    )
    block = source.word_blocks[0].model_copy(
        update={
            "paragraph_styles": (
                WordParagraphSpan(start=0, end=5, formatting=WordParagraphFormatting(heading=1)),
            )
        }
    )
    rendered = render_word(raw, (block,))
    command = InsertWord(
        command_id=uuid4(),
        expected_revision=1,
        block_id=0,
        offset=9,
        kind="table",
        rows=1,
        columns=1,
    )
    _, imported, focus = _prepare(rendered, command, None, (block,))
    assert [item.text for item in imported.word_blocks] == ["Alpha", " 🌱 ", "", "Omega"]
    assert focus == 2


def _document() -> bytes:
    return new_word(
        CreateDocument(command_id=uuid4(), title="Draft", format="docx", text="Before 🌱 after")
    )[1]


def test_inserted_table_splits_only_the_selected_paragraph_and_keeps_all_words() -> None:
    raw = _document()
    command = InsertWord(
        command_id=uuid4(),
        expected_revision=1,
        block_id=0,
        offset=9,
        kind="table",
        rows=2,
        columns=3,
    )
    changed = insert_word(raw, command)
    imported = import_word(uuid4(), "draft.docx", changed)
    assert [block.text for block in imported.word_blocks] == ["Before 🌱", *([""] * 6), " after"]
    native = read_word_presentation(changed)
    assert isinstance(native.structure[1], NativeTable)
    assert len(native.structure[1].rows) == 2
    assert all(len(row.cells) == 3 for row in native.structure[1].rows)
    assert all(block.editable for block in imported.word_blocks)
    with ZipFile(BytesIO(raw)) as before, ZipFile(BytesIO(changed)) as after:
        assert {
            name: before.read(name) for name in before.namelist() if name != "word/document.xml"
        } == {name: after.read(name) for name in after.namelist() if name != "word/document.xml"}


def test_inserted_picture_is_native_and_keeps_the_surrounding_words_editable() -> None:
    image = BytesIO()
    Image.new("RGB", (20, 10), "red").save(image, format="PNG")
    command = InsertWord(
        command_id=uuid4(), expected_revision=1, block_id=0, offset=9, kind="image"
    )
    changed = insert_word(_document(), command, image.getvalue())
    imported = import_word(uuid4(), "draft.docx", changed)
    assert [block.text for block in imported.word_blocks] == ["Before 🌱", "", " after"]
    assert [block.editable for block in imported.word_blocks] == [True, False, True]
    assert read_word_presentation(changed).paragraphs[1].pictures[0].data_url is not None


@pytest.mark.parametrize("format", ["GIF", "WEBP", "BMP", "TIFF"])
def test_non_native_rasters_are_normalized_before_word_insertion(format: str) -> None:
    image = BytesIO()
    Image.new("RGB", (20, 10), "blue").save(image, format=format)
    command = InsertWord(
        command_id=uuid4(), expected_revision=1, block_id=0, offset=0, kind="image"
    )
    changed = insert_word(_document(), command, image.getvalue())
    picture = read_word_presentation(changed).paragraphs[1].pictures[0]
    assert picture.data_url is not None and picture.data_url.startswith("data:image/png;base64,")


def test_table_limit_accepts_zero_without_disabling_the_shared_package_envelope(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    command = InsertWord(
        command_id=uuid4(),
        expected_revision=1,
        block_id=0,
        offset=0,
        kind="table",
        rows=2,
        columns=2,
    )
    monkeypatch.setattr(settings, "writing_max_table_cells", 3)
    with pytest.raises(BaseAPIException) as refused:
        insert_word(_document(), command)
    assert refused.value.status_code == 413
    monkeypatch.setattr(settings, "writing_max_table_cells", 0)
    assert (
        len(import_word(uuid4(), "table.docx", insert_word(_document(), command)).word_blocks) == 6
    )


@pytest.mark.parametrize("offset", [8, 100])
def test_structural_insertion_rejects_split_surrogates_and_outside_offsets(offset: int) -> None:
    command = InsertWord(
        command_id=uuid4(),
        expected_revision=1,
        block_id=0,
        offset=offset,
        kind="table",
        rows=1,
        columns=1,
    )
    with pytest.raises(BaseAPIException):
        insert_word(_document(), command)
