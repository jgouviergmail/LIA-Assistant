"""Native tables and tab stops survive the browser's presentation projection."""

from io import BytesIO
from uuid import uuid4

import pytest
from docx import Document
from docx.document import Document as DocxDocument
from docx.enum.style import WD_STYLE_TYPE
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import Inches

from src.domains.writing import word_layout
from src.domains.writing.word_files import import_word, render_word
from src.domains.writing.word_structure_schemas import NativeTable

pytestmark = pytest.mark.unit


def _package(document: DocxDocument) -> bytes:
    stream = BytesIO()
    document.save(stream)
    return stream.getvalue()


def test_tab_positions_and_leaders_are_inherited_and_overridden_by_position() -> None:
    document = Document()
    style = document.styles["Normal"]
    tabs = OxmlElement("w:tabs")
    for align, position, leader in [("left", "440", "none"), ("right", "9062", "dot")]:
        tab = OxmlElement("w:tab")
        for key, value in [("val", align), ("pos", position), ("leader", leader)]:
            tab.set(qn("w:" + key), value)
        tabs.append(tab)
    style.element.get_or_add_pPr().append(tabs)
    paragraph = document.add_paragraph("1.\tIntroduction\t2")
    direct = OxmlElement("w:tabs")
    cleared = OxmlElement("w:tab")
    cleared.set(qn("w:val"), "clear")
    cleared.set(qn("w:pos"), "440")
    direct.append(cleared)
    paragraph._p.get_or_add_pPr().append(direct)
    native = word_layout.read_word_layout(_package(document))[0]
    assert native.model_dump(mode="json").get("tabs") == [
        {"position_pt": 453.1, "alignment": "right", "leader": "dot"}
    ]


def test_table_geometry_merges_nested_cells_and_every_paragraph_identity_are_retained() -> None:
    document = Document()
    document.add_paragraph("Before")
    table = document.add_table(rows=2, cols=3)
    table.style = "Table Grid"
    for column in table.columns:
        column.width = Inches(1)
    table.cell(0, 0).text = "Left"
    table.cell(0, 0).merge(table.cell(0, 1))
    table.cell(0, 2).text = "Across rows"
    table.cell(0, 2).merge(table.cell(1, 2))
    nested = table.cell(1, 0).add_table(rows=1, cols=1)
    nested.cell(0, 0).text = "Nested"
    document.add_paragraph("After")
    presentation = word_layout.read_word_presentation(_package(document))
    structure = [node.model_dump(mode="json") for node in presentation.structure]
    assert structure[0] == {"kind": "paragraph", "id": 0}
    outer = structure[1]
    assert outer["kind"] == "table"
    assert outer["columns_pt"] == [72.0, 72.0, 72.0]
    first, second = outer["rows"]
    assert first["cells"][0]["column_span"] == 2
    assert first["cells"][1]["row_span"] == 2
    assert first["cells"][0]["style"]["borders"]["top"]["kind"] == "single"
    assert any(node["kind"] == "table" for node in second["cells"][0]["children"])
    assert second["cells"][-1]["continuation"] is True
    assert structure[-1]["id"] == len(presentation.paragraphs) - 1
    # Presentation never rewrites the original package or its stable paragraph vocabulary.
    assert len(presentation.paragraphs) == len(document.element.body.xpath(".//w:p"))


def test_tab_definitions_are_not_words_and_legacy_snapshots_keep_their_download() -> None:
    document = Document()
    paragraph = document.add_paragraph()
    tabs = OxmlElement("w:tabs")
    for align, position in [("left", "440"), ("right", "9062")]:
        tab = OxmlElement("w:tab")
        tab.set(qn("w:val"), align)
        tab.set(qn("w:pos"), position)
        tabs.append(tab)
    paragraph._p.get_or_add_pPr().append(tabs)
    hyperlink = OxmlElement("w:hyperlink")
    paragraph._p.append(hyperlink)
    for text in ["1.", "\t", "Introduction", "\t", "2"]:
        run = OxmlElement("w:r")
        child = OxmlElement("w:tab" if text == "\t" else "w:t")
        if text != "\t":
            child.text = text
        run.append(child)
        hyperlink.append(run)
    raw = _package(document)
    imported = import_word(uuid4(), "toc.docx", raw)
    assert imported.word_blocks[0].text == "1.\tIntroduction\t2"
    assert imported.word_projection_version == 2
    assert "word_projection_version" not in imported.model_dump()
    legacy = (imported.word_blocks[0].model_copy(update={"text": "\t\t1.\tIntroduction\t2"}),)
    assert render_word(raw, legacy, projection_version=1) == raw
    presentation = word_layout.read_word_presentation(
        raw, frozenset({0}), (legacy[0].text,), projection_version=1
    )
    assert presentation.paragraphs[0].hidden_prefix == 2


def test_conditional_cell_edges_and_band_sizes_follow_the_native_style_cascade() -> None:
    document = Document()
    style = document.styles.add_style("Local table", WD_STYLE_TYPE.TABLE)
    style.base_style = document.styles["Table Grid"]
    table_props = OxmlElement("w:tblPr")
    band = OxmlElement("w:tblStyleRowBandSize")
    band.set(qn("w:val"), "2")
    table_props.append(band)
    style.element.append(table_props)
    for name, fill in [("band1Horz", "AABBCC"), ("firstRow", "112233")]:
        condition = OxmlElement("w:tblStylePr")
        condition.set(qn("w:type"), name)
        properties = OxmlElement("w:tcPr")
        shading = OxmlElement("w:shd")
        shading.set(qn("w:fill"), fill)
        properties.append(shading)
        if name == "firstRow":
            lines = OxmlElement("w:tcBorders")
            edge = OxmlElement("w:bottom")
            for key, value in [("val", "double"), ("sz", "12"), ("color", "00AA88")]:
                edge.set(qn("w:" + key), value)
            lines.append(edge)
            properties.append(lines)
        condition.append(properties)
        style.element.append(condition)
    table = document.add_table(rows=4, cols=2)
    table.style = style
    presentation = word_layout.read_word_presentation(_package(document))
    native = presentation.structure[0]
    assert native.kind == "table"
    assert native.rows[0].cells[0].style.borders["bottom"].kind == "double"
    assert native.rows[0].cells[0].style.background == "112233"
    assert [row.cells[1].style.background for row in native.rows[1:]] == ["AABBCC", "AABBCC", None]


def test_redundant_grid_columns_are_compacted_without_losing_width_or_text() -> None:
    document = Document()
    table = document.add_table(rows=1, cols=200)
    table.cell(0, 0).text = "Retained"
    table.cell(0, 0).merge(table.cell(0, 199))
    source_width = sum(column.width.pt for column in table.columns)
    native = word_layout.read_word_presentation(_package(document)).structure[0]
    assert isinstance(native, NativeTable)
    assert len(native.columns_pt) == 1
    assert sum(native.columns_pt) == pytest.approx(source_width)
    assert native.rows[0].cells[0].column_span == 1
    assert len(native.rows[0].cells[0].children) == len(document.element.body.xpath(".//w:p"))


def test_empty_malformed_cells_fall_back_without_losing_existing_paragraphs() -> None:
    document = Document()
    table = document.add_table(rows=1, cols=2)
    table.cell(0, 0).text = "Keep this text"
    table.cell(0, 1)._tc.remove(table.cell(0, 1).paragraphs[0]._p)
    native = word_layout.read_word_presentation(_package(document))
    assert [item.kind for item in native.structure] == ["paragraph"]
    assert native.structure[0].kind == "paragraph"
    assert native.structure[0].id == 0


def test_vertical_merge_uses_its_final_outer_edge_and_false_header_is_not_enabled() -> None:
    document = Document()
    table = document.add_table(rows=2, cols=1)
    table.style = "Table Grid"
    table.cell(0, 0).text = "Merged"
    table.cell(0, 0).merge(table.cell(1, 0))
    look = table._tbl.tblPr.find(qn("w:tblLook"))
    assert look is not None
    look.set(qn("w:firstRow"), "0")
    header = OxmlElement("w:tblHeader")
    header.set(qn("w:val"), "0")
    table.rows[0]._tr.get_or_add_trPr().append(header)
    borders = OxmlElement("w:tblBorders")
    edge = OxmlElement("w:bottom")
    edge.set(qn("w:val"), "double")
    edge.set(qn("w:sz"), "12")
    borders.append(edge)
    table._tbl.tblPr.append(borders)
    native = word_layout.read_word_presentation(_package(document)).structure[0]
    assert isinstance(native, NativeTable)
    assert native.rows[0].header is False
    assert native.rows[0].cells[0].style.borders["bottom"].kind == "double"
