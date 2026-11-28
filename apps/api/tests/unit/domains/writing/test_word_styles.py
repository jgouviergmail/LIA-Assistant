"""Selections retain native Word formatting across saves, text edits and exports."""

from io import BytesIO
from uuid import uuid4

import pytest
from docx import Document
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from pydantic import ValidationError

from src.core.constants import WRITING_WORD_MAX_PARAGRAPH_CHARS
from src.domains.writing.schemas import WordReplacement
from src.domains.writing.style_ranges import rebase_styles
from src.domains.writing.style_schemas import WordFormatting, WordStyleSpan
from src.domains.writing.word_files import apply_word_edits, import_word, render_word
from src.domains.writing.word_package import WORD

pytestmark = pytest.mark.unit


def test_selected_paragraph_properties_survive_native_export_and_subsequent_edits() -> None:
    doc = Document()
    original = doc.add_paragraph()
    original.alignment = WD_ALIGN_PARAGRAPH.RIGHT
    original.paragraph_format.page_break_before = True
    original.add_run("🙂 Before ").italic = True
    original.add_run("Title after").bold = True
    doc.add_paragraph("Next")
    stream = BytesIO()
    doc.save(stream)
    raw = stream.getvalue()
    blocks = import_word(uuid4(), "Draft.docx", raw).word_blocks
    edit = WordReplacement.model_validate(
        {
            "id": 0,
            "text": original.text,
            "paragraph_styles": [
                {
                    "start": 10,
                    "end": 15,
                    "formatting": {
                        "heading": 2,
                        "alignment": "center",
                        "line_spacing": 1.5,
                        "list_kind": "bullet",
                    },
                }
            ],
        }
    )
    styled = apply_word_edits(blocks, [edit])
    revised = apply_word_edits(styled, [WordReplacement(id=0, text="🙂 Before Titles after")])
    for revision in (styled, revised):
        parts = Document(BytesIO(render_word(raw, revision))).paragraphs
        assert [p.text for p in parts] == [
            "🙂 Before ",
            "Title",
            revision[0].text.split("Title")[1],
            "Next",
        ]
        assert [p.style.name for p in parts[:3]] == ["Normal", "Heading 2", "Normal"]
        assert [p.alignment for p in parts[:3]] == [
            WD_ALIGN_PARAGRAPH.RIGHT,
            WD_ALIGN_PARAGRAPH.CENTER,
            WD_ALIGN_PARAGRAPH.RIGHT,
        ]
        assert parts[0].runs[0].italic and parts[1].runs[0].bold and parts[2].runs[0].bold
        assert parts[1].paragraph_format.line_spacing == 1.5
        assert [bool(p._p.xpath("./w:pPr/w:numPr")) for p in parts] == [False, True, False, False]
        assert [p.paragraph_format.page_break_before for p in parts[:3]] == [True, None, None]
    assert Document(BytesIO(render_word(raw, blocks))).paragraphs[0].text == original.text


def test_a_heading_selected_inside_a_cell_stays_in_its_cell() -> None:
    doc = Document()
    table = doc.add_table(1, 2)
    table.cell(0, 0).text = "Head"
    table.cell(0, 1).text = "Neighbour"
    stream = BytesIO()
    doc.save(stream)
    raw = stream.getvalue()
    before = import_word(uuid4(), "Grid.docx", raw).word_blocks
    after = apply_word_edits(
        before,
        [
            WordReplacement.model_validate(
                {
                    "id": 0,
                    "text": "Head First Middle Last",
                    "paragraph_styles": [{"start": 11, "end": 17, "formatting": {"heading": 1}}],
                }
            )
        ],
    )
    rendered = Document(BytesIO(render_word(raw, after)))
    cell = rendered.tables[0].cell(0, 0)
    assert [p.style.name for p in cell.paragraphs] == ["Normal", "Heading 1", "Normal"]
    assert [p.text for p in cell.paragraphs] == ["Head First ", "Middle", " Last"]
    assert rendered.tables[0].cell(0, 1).text == "Neighbour"
    assert not cell._tc.xpath(".//w:ins")


@pytest.mark.parametrize(
    "start,end,props", [(1, 3, {"heading": 1}), (2, 99, {"alignment": "right"}), (0, 2, {})]
)
def test_invalid_local_paragraph_properties_are_refused(
    start: int, end: int, props: dict[str, object]
) -> None:
    with pytest.raises(ValidationError):
        WordReplacement.model_validate(
            {
                "id": 0,
                "text": "🙂 Hi",
                "paragraph_styles": [{"start": start, "end": end, "formatting": props}],
            }
        )


def test_dense_style_ranges_cross_fragmented_runs_without_styling_the_gaps() -> None:
    text = "x" * WRITING_WORD_MAX_PARAGRAPH_CHARS
    doc = Document()
    paragraph = doc.add_paragraph()
    for start in range(0, len(text), 37):
        paragraph.add_run(text[start : start + 37]).italic = True
    output = BytesIO()
    doc.save(output)
    raw = output.getvalue()
    before = import_word(uuid4(), "Draft.docx", raw).word_blocks
    after = apply_word_edits(
        before,
        [
            WordReplacement.model_validate(
                {
                    "id": 0,
                    "text": text,
                    "styles": [
                        {"start": start, "end": start + 1, "formatting": {"bold": True}}
                        for start in range(0, len(text), 2)
                    ],
                }
            )
        ],
    )
    reopened = Document(BytesIO(render_word(raw, after))).paragraphs[0]
    assert reopened.text == text
    assert [bool(run.bold) for run in reopened.runs for _ in run.text] == [
        index % 2 == 0 for index in range(len(text))
    ]
    assert all(run.italic for run in reopened.runs)


def test_control_character_deletion_does_not_shift_surviving_styles() -> None:
    doc = Document()
    doc.add_paragraph("Old\tline\nKeep")
    output = BytesIO()
    doc.save(output)
    raw = output.getvalue()
    before = import_word(uuid4(), "Draft.docx", raw).word_blocks
    after = apply_word_edits(
        before,
        [
            WordReplacement.model_validate(
                {
                    "id": 0,
                    "text": "Keep",
                    "styles": [{"start": 0, "end": 4, "formatting": {"bold": True}}],
                }
            )
        ],
    )
    rendered = render_word(raw, after)
    paragraph = Document(BytesIO(rendered)).paragraphs[0]
    assert not list(paragraph._p.iter(WORD + "tab"))
    assert not list(paragraph._p.iter(WORD + "br"))
    assert [(run.text, run.bold) for run in paragraph.runs] == [("Keep", True)]
    assert import_word(uuid4(), "Edited.docx", rendered).word_blocks[0].text == "Keep"


def test_emoji_style_rebase_keeps_whole_surrogate_pairs() -> None:
    spans = (WordStyleSpan(start=0, end=2, formatting=WordFormatting(bold=True)),)
    assert rebase_styles("😀 end", "😁 end", spans) == spans


def test_native_font_size_is_an_exact_half_point() -> None:
    with pytest.raises(ValidationError):
        WordFormatting(font_size=11.2)
    assert WordFormatting(font_size=11.5).font_size == 11.5


def test_an_explicit_rgb_color_replaces_the_imported_theme_color() -> None:
    doc = Document()
    run = doc.add_paragraph().add_run("Words")
    color = OxmlElement("w:color")
    color.set(qn("w:val"), "4472C4")
    color.set(qn("w:themeColor"), "accent1")
    color.set(qn("w:themeTint"), "99")
    run._r.get_or_add_rPr().append(color)
    stream = BytesIO()
    doc.save(stream)
    raw = stream.getvalue()
    blocks = import_word(uuid4(), "Draft.docx", raw).word_blocks
    edited = apply_word_edits(
        blocks,
        [
            WordReplacement.model_validate(
                {
                    "id": 0,
                    "text": "Words",
                    "styles": [{"start": 0, "end": 5, "formatting": {"color": "AA1122"}}],
                }
            )
        ],
    )
    output = Document(BytesIO(render_word(raw, edited)))
    color = output.paragraphs[0].runs[0]._r.rPr.color
    assert color.get(qn("w:val")) == "AA1122"
    assert color.get(qn("w:themeColor")) is None
    assert color.get(qn("w:themeTint")) is None


def word_fixture() -> bytes:
    """Return a paragraph with a surrogate pair before a styled phrase."""
    doc = Document()
    doc.add_paragraph("🌿 Before target after")
    doc.add_paragraph("Untouched").runs[0].italic = True
    output = BytesIO()
    doc.save(output)
    return output.getvalue()


def test_reapplying_identical_formatting_to_fragmented_original_runs_is_not_an_edit() -> None:
    doc = Document()
    paragraph = doc.add_paragraph()
    paragraph.add_run("One ").bold = True
    paragraph.add_run("two").bold = True
    output = BytesIO()
    doc.save(output)
    imported = import_word(uuid4(), "Draft.docx", output.getvalue()).word_blocks
    edit = WordReplacement.model_validate(
        {
            "id": 0,
            "text": "One two",
            "styles": [
                {"start": 0, "end": 3, "formatting": {"bold": True}},
                {"start": 3, "end": 7, "formatting": {"bold": True}},
            ],
        }
    )
    assert apply_word_edits(imported, [edit]) == imported


def test_formatting_only_selected_words_survives_reopen_and_text_insertion() -> None:
    raw = word_fixture()
    blocks = import_word(uuid4(), "Draft.docx", raw).word_blocks
    edit = WordReplacement.model_validate(
        {
            "id": 0,
            "text": blocks[0].text,
            "styles": [
                {
                    "start": 10,
                    "end": 16,
                    "formatting": {
                        "bold": True,
                        "strike": True,
                        "font_size": 18,
                        "color": "A02020",
                    },
                }
            ],
            "paragraph_formatting": {"alignment": "center"},
        }
    )
    styled = apply_word_edits(blocks, [edit])
    output = Document(BytesIO(render_word(raw, styled)))
    runs = output.paragraphs[0].runs
    assert [(run.text, run.bold) for run in runs] == [
        ("🌿 Before ", None),
        ("target", True),
        (" after", None),
    ]
    assert runs[1].font.size.pt == 18
    assert runs[1].font.strike is True
    assert str(runs[1].font.color.rgb) == "A02020"
    assert output.paragraphs[1].runs[0].italic is True
    assert output.paragraphs[0].alignment == WD_ALIGN_PARAGRAPH.CENTER
    edited = apply_word_edits(styled, [WordReplacement(id=0, text="Intro " + blocks[0].text)])
    reopened = Document(BytesIO(render_word(raw, edited)))
    assert reopened.paragraphs[0].text == "Intro " + blocks[0].text
    assert "".join(r.text for r in reopened.paragraphs[0].runs if r.bold) == "target"
    assert render_word(raw, blocks) == raw


@pytest.mark.parametrize("start,end", [(1, 2), (0, 100), (10, 10), (16, 10)])
def test_invalid_or_surrogate_splitting_style_range_is_refused(start: int, end: int) -> None:
    with pytest.raises(ValidationError):
        WordReplacement.model_validate(
            {
                "id": 0,
                "text": "🌿 Before target after",
                "styles": [{"start": start, "end": end, "formatting": {"bold": True}}],
            }
        )


def test_overlapping_style_ranges_are_refused() -> None:
    with pytest.raises(ValidationError):
        WordReplacement.model_validate(
            {
                "id": 0,
                "text": "Words",
                "styles": [
                    {"start": 0, "end": 3, "formatting": {"bold": True}},
                    {"start": 2, "end": 5, "formatting": {"italic": True}},
                ],
            }
        )


def test_native_lists_and_heading_properties_are_written_without_replacing_other_parts() -> None:
    raw = word_fixture()
    blocks = import_word(uuid4(), "Draft.docx", raw).word_blocks
    styled = apply_word_edits(
        blocks,
        [
            WordReplacement.model_validate(
                {
                    "id": 0,
                    "text": blocks[0].text,
                    "paragraph_formatting": {
                        "list_kind": "bullet",
                        "heading": 2,
                        "line_spacing": 1.5,
                    },
                }
            )
        ],
    )
    reopened = Document(BytesIO(render_word(raw, styled)))
    paragraph = reopened.paragraphs[0]
    assert paragraph._p.pPr.numPr is not None
    num_id = paragraph._p.pPr.numPr.numId.val
    numbering = reopened.part.numbering_part.element
    num = numbering.xpath(f'./w:num[@w:numId="{num_id}"]')[0]
    abstract_id = num.abstractNumId.val
    abstract = numbering.xpath(f'./w:abstractNum[@w:abstractNumId="{abstract_id}"]')[0]
    ns = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"
    number_format = abstract.find(f"{ns}lvl/{ns}numFmt")
    assert number_format is not None and number_format.get(ns + "val") == "bullet"
    assert paragraph.paragraph_format.line_spacing == 1.5
    assert paragraph._p.pPr.pStyle.val == "Heading2"


def test_combined_properties_preserve_office_schema_order() -> None:
    raw = word_fixture()
    before = import_word(uuid4(), "Draft.docx", raw).word_blocks
    after = apply_word_edits(
        before,
        [
            WordReplacement.model_validate(
                {
                    "id": 0,
                    "text": before[0].text,
                    "styles": [
                        {
                            "start": 10,
                            "end": 16,
                            "formatting": {
                                "bold": True,
                                "italic": True,
                                "underline": True,
                                "strike": True,
                                "font_size": 18,
                                "color": "AA1122",
                                "highlight": "yellow",
                                "vertical": "superscript",
                            },
                        }
                    ],
                    "paragraph_formatting": {
                        "alignment": "center",
                        "heading": 2,
                        "line_spacing": 1.5,
                        "list_kind": "decimal",
                    },
                }
            )
        ],
    )
    paragraph = Document(BytesIO(render_word(raw, after))).paragraphs[0]
    assert [node.tag.removeprefix(WORD) for node in paragraph._p.pPr] == [
        "pStyle",
        "numPr",
        "spacing",
        "jc",
        "outlineLvl",
    ]
    assert [node.tag.removeprefix(WORD) for node in paragraph.runs[1]._r.rPr] == [
        "b",
        "bCs",
        "i",
        "iCs",
        "strike",
        "color",
        "sz",
        "szCs",
        "highlight",
        "u",
        "vertAlign",
    ]
    assert paragraph.runs[1].font.superscript is True
    assert paragraph.runs[1].underline is True
