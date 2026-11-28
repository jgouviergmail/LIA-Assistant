"""The editor reconstructs the visual hierarchy from the retained Word package."""

from io import BytesIO

import pytest
from docx import Document
from docx.enum.style import WD_STYLE_TYPE
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import Pt

from src.domains.writing.word_layout import read_word_layout

pytestmark = pytest.mark.unit


def test_style_inheritance_direct_spacing_and_restarted_numbering() -> None:
    document = Document()
    title = document.styles.add_style("Titre local", WD_STYLE_TYPE.PARAGRAPH)
    title.base_style = document.styles["Heading 1"]
    title.font.size = Pt(16)
    document.add_paragraph("Section", title).paragraph_format.space_after = Pt(0)
    numbering = document.part.numbering_part.element
    abstract = OxmlElement("w:abstractNum")
    abstract.set(qn("w:abstractNumId"), "44")
    numbering.append(abstract)
    for depth, kind, label in [(0, "decimal", "%1."), (1, "bullet", "o")]:
        level = OxmlElement("w:lvl")
        level.set(qn("w:ilvl"), str(depth))
        abstract.append(level)
        for key, value in [("start", "1"), ("numFmt", kind), ("lvlText", label)]:
            element = OxmlElement(f"w:{key}")
            element.set(qn("w:val"), value)
            level.append(element)
    first = numbering.add_num(44)
    second = numbering.add_num(44)
    second.add_lvlOverride(0).add_startOverride(4)
    for sequence, depth in [(first, 0), (first, 1), (first, 0), (second, 0)]:
        props = document.add_paragraph("Item")._p.get_or_add_pPr().get_or_add_numPr()
        props.get_or_add_numId().val = sequence.numId
        props.get_or_add_ilvl().val = depth
    stream = BytesIO()
    document.save(stream)
    heading, *items = read_word_layout(stream.getvalue())
    assert (heading.heading, heading.font_size, heading.after_pt) == (1, 16, 0)
    assert [item.marker for item in items] == ["1.", "○", "2.", "4."]
    assert [item.list_level for item in items] == [0, 1, 0, 0]
    assert heading.list_level is None
    assert items[1].indent_pt > items[0].indent_pt


def test_character_styles_follow_word_inheritance_and_revision_offsets() -> None:
    document = Document()
    paragraph = document.add_paragraph("One ")
    child = document.styles.add_style("Local character", WD_STYLE_TYPE.CHARACTER)
    child.base_style = document.styles["Strong"]
    child.font.italic = True
    run = paragraph.add_run("word", child)
    run.bold = False
    stream = BytesIO()
    document.save(stream)
    editable = read_word_layout(stream.getvalue(), texts=("New One word",))[0].runs
    assert [(s.start, s.end, s.formatting.bold, s.formatting.italic) for s in editable] == [
        (8, 12, True, True)
    ]
    protected = read_word_layout(stream.getvalue(), frozenset({0}))[0].runs
    assert protected[0].formatting.bold is False and protected[0].formatting.italic is True
