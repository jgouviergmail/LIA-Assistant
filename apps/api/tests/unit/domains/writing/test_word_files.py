"""An Office import is edited in place at package and paragraph granularity."""

from io import BytesIO
from uuid import uuid4
from zipfile import ZipFile

import pytest
from docx import Document
from lxml import etree

from src.core.exceptions import BaseAPIException
from src.domains.writing.schemas import WordReplacement
from src.domains.writing.word_files import apply_word_edits, import_word, render_word

pytestmark = pytest.mark.unit


def _fixture() -> bytes:
    document = Document()
    document.sections[0].header.paragraphs[0].text = "Private header"
    paragraph = document.add_paragraph("Keep ")
    paragraph.add_run("bold words").bold = True
    paragraph.add_run(" intact").italic = True
    locked = document.add_paragraph("Annotated passage")
    document.add_comment(locked.runs[0], text="Original comment", author="Test")
    document.add_table(rows=1, cols=1).cell(0, 0).text = "Original cell"
    output = BytesIO()
    document.save(output)
    return output.getvalue()


def test_word_roundtrip_preserves_objects_and_run_formatting() -> None:
    raw = _fixture()
    initial = import_word(uuid4(), "Review.docx", raw)
    assert render_word(raw, initial.word_blocks) == raw
    editable = next(block for block in initial.word_blocks if block.text.startswith("Keep "))
    edited = apply_word_edits(
        initial.word_blocks, [WordReplacement(id=editable.id, text="Keep short intact")]
    )
    changed = render_word(raw, edited)
    with ZipFile(BytesIO(raw)) as before, ZipFile(BytesIO(changed)) as after:
        assert before.namelist() == after.namelist()
        for name in before.namelist():
            if name != "word/document.xml":
                assert before.read(name) == after.read(name), name
    reopened = Document(BytesIO(changed))
    assert [(run.text, run.bold, run.italic) for run in reopened.paragraphs[0].runs] == [
        ("Keep ", None, None),
        ("short", True, None),
        (" intact", None, True),
    ]
    assert reopened.tables[0].cell(0, 0).text == "Original cell"


def test_native_formatting_can_be_saved_without_changing_words_or_unrelated_runs() -> None:
    raw = _fixture()
    initial = import_word(uuid4(), "Review.docx", raw)
    editable = initial.word_blocks[0]
    command = WordReplacement.model_validate(
        {"id": editable.id, "text": editable.text, "formatting": {"bold": False, "underline": True}}
    )
    styled = apply_word_edits(initial.word_blocks, [command])
    reopened = Document(BytesIO(render_word(raw, styled)))

    assert reopened.paragraphs[0].text == editable.text
    assert [(run.bold, run.italic, run.underline) for run in reopened.paragraphs[0].runs] == [
        (False, None, True),
        (False, None, True),
        (False, True, True),
    ]
    assert reopened.paragraphs[1].runs[0].underline is None
    assert reopened.sections[0].header.paragraphs[0].text == "Private header"

    legacy_edit = WordReplacement(id=editable.id, text="Keep short intact")
    assert legacy_edit.model_dump() == {"id": editable.id, "text": "Keep short intact"}
    reviewed = apply_word_edits(styled, [legacy_edit])
    rewritten = Document(BytesIO(render_word(raw, reviewed))).paragraphs[0]
    assert rewritten.text == "Keep short intact"
    assert all(run.underline for run in rewritten.runs)


def test_protected_paragraph_cannot_be_rewritten_and_an_edit_keeps_comments() -> None:
    raw = _fixture()
    initial = import_word(uuid4(), "Review.docx", raw)
    locked = next(block for block in initial.word_blocks if block.text == "Annotated passage")
    with pytest.raises(BaseAPIException) as blocked:
        apply_word_edits(initial.word_blocks, [WordReplacement(id=locked.id, text="Tampered")])
    assert blocked.value.status_code == 409
    editable = initial.word_blocks[0]
    changed = apply_word_edits(
        initial.word_blocks, [WordReplacement(id=editable.id, text="Keep short intact")]
    )
    with ZipFile(BytesIO(render_word(raw, changed))) as package:
        tree = etree.fromstring(package.read("word/document.xml"))
    ns = {"w": "http://schemas.openxmlformats.org/wordprocessingml/2006/main"}
    assert not tree.xpath("//w:ins | //w:del", namespaces=ns)
    assert "".join(tree.xpath("(//w:p)[1]//w:t/text()", namespaces=ns)) == "Keep short intact"
    assert len(tree.xpath("//w:commentRangeStart", namespaces=ns)) == 1


def test_non_word_package_is_refused_before_acquiring_document_identity() -> None:
    wrapper = BytesIO()
    with ZipFile(wrapper, "w") as zip_file:
        zip_file.writestr("word/document.xml", "<unrelated/>")
    with pytest.raises(BaseAPIException) as invalid:
        import_word(uuid4(), "Fake.docx", wrapper.getvalue())
    assert invalid.value.status_code == 415


def test_import_inventories_native_revisions_even_in_a_header() -> None:
    raw = _fixture()
    projected = import_word(uuid4(), "With comments.docx", raw)
    assert projected.has_native_revisions is False
    header = "word/header1.xml"
    output = BytesIO()
    namespace = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"
    with ZipFile(BytesIO(raw)) as before, ZipFile(output, "w") as marked:
        for part in before.infolist():
            content = before.read(part)
            if part.filename == header:
                tree = etree.fromstring(content)
                paragraph = next(tree.iter(namespace + "p"))
                inserted = etree.SubElement(
                    paragraph,
                    namespace + "ins",
                    {namespace + "id": "1", namespace + "author": "Editor"},
                )
                etree.SubElement(
                    etree.SubElement(inserted, namespace + "r"), namespace + "t"
                ).text = "Pending"
                content = etree.tostring(tree)
            marked.writestr(part, content)
    imported = import_word(uuid4(), "With revisions.docx", output.getvalue())
    assert imported.has_native_revisions is True
    assert render_word(output.getvalue(), imported.word_blocks) == output.getvalue()
