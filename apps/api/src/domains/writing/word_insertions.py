"""Insert native blocks at an admitted cursor without rewriting unrelated Office parts."""

from copy import deepcopy
from io import BytesIO
from typing import Literal
from uuid import uuid4
from zipfile import ZIP_DEFLATED, ZipFile

from docx import Document
from lxml import etree
from pydantic import Field

from src.core.config import settings
from src.core.constants import WRITING_WORD_MAX_BLOCKS
from src.domains.writing.errors import refuse
from src.domains.writing.schemas import RevisionCommand
from src.domains.writing.word_files import _partition, import_word
from src.domains.writing.word_images import raster_picture
from src.domains.writing.word_package import MAIN, WORD, open_body, read_xml

_REL = "{http://schemas.openxmlformats.org/package/2006/relationships}"
_OFFICE_REL = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"
_TYPES = "{http://schemas.openxmlformats.org/package/2006/content-types}"
_RELS = "word/_rels/document.xml.rels"
_BLIP = "{http://schemas.openxmlformats.org/drawingml/2006/main}blip"
_DOC_PR = "{http://schemas.openxmlformats.org/drawingml/2006/wordprocessingDrawing}docPr"


class InsertWord(RevisionCommand):
    """One native block insertion; images arrive separately through the bounded multipart door."""

    block_id: int = Field(strict=True, ge=0, description="Admitted paragraph containing the cursor")
    offset: int = Field(strict=True, ge=0, description="UTF-16 insertion boundary; words are kept")
    kind: Literal["table", "image"] = Field(description="Native block to insert")
    rows: int = Field(default=2, strict=True, ge=1, description="Rows for a new table")
    columns: int = Field(default=2, strict=True, ge=1, description="Columns for a new table")


def _xml(node: etree._Element) -> bytes:
    encoded: bytes = etree.tostring(node.getroottree(), encoding="UTF-8", xml_declaration=True)
    return encoded


def _table(rows: int, columns: int) -> etree._Element:
    cells = rows * columns
    if cells > WRITING_WORD_MAX_BLOCKS - 2 or (
        settings.writing_max_table_cells and cells > settings.writing_max_table_cells
    ):
        refuse("writing_file_too_large", 413)
    table = etree.Element(WORD + "tbl")
    props = etree.SubElement(table, WORD + "tblPr")
    etree.SubElement(props, WORD + "tblW", {WORD + "w": "5000", WORD + "type": "pct"})
    borders = etree.SubElement(props, WORD + "tblBorders")
    for side in ("top", "left", "bottom", "right", "insideH", "insideV"):
        etree.SubElement(
            borders, WORD + side, {WORD + "val": "single", WORD + "sz": "4", WORD + "color": "auto"}
        )
    grid = etree.SubElement(table, WORD + "tblGrid")
    for _ in range(columns):
        etree.SubElement(grid, WORD + "gridCol", {WORD + "w": str(max(1, 8640 // columns))})
    for _ in range(rows):
        row = etree.SubElement(table, WORD + "tr")
        for _ in range(columns):
            etree.SubElement(etree.SubElement(row, WORD + "tc"), WORD + "p")
    return table


def _drawing_id(body: etree._Element) -> str:
    """Choose a valid unused Office identifier without parsing unbounded numeric input."""
    used = {
        int(value)
        for node in body.iter(_DOC_PR)
        if (value := node.get("id", "0")).isascii() and value.isdecimal() and len(value) <= 10
    }
    candidate = max(used, default=0) + 1
    if candidate > 4294967295:
        candidate = next(number for number in range(1, len(used) + 2) if number not in used)
    return str(candidate)


def _picture(
    package: ZipFile, body: etree._Element, raw: bytes, parts: dict[str, bytes]
) -> etree._Element:
    raster = raster_picture(raw, office=True)
    if raster is None:
        refuse("writing_word_unsupported", 415)
    image, mime = raster
    # Let the qualified existing engine author the native drawing, then merge only its
    # drawing, media relationship and content type into the retained package.
    drawing_document = Document()
    inline = drawing_document.add_picture(BytesIO(image))
    if inline.width <= 0 or inline.height <= 0:
        refuse("writing_word_unsupported", 415)
    section = drawing_document.sections[0]
    available = section.page_width - section.left_margin - section.right_margin
    if inline.width > available:
        inline.height = round(inline.height * available / inline.width)
        inline.width = available
    picture = drawing_document.paragraphs[0]
    shape = picture.runs[0]._r
    drawing = deepcopy(shape)
    identity = "rIdLia" + uuid4().hex
    name = "lia-" + uuid4().hex + "." + mime.removeprefix("image/").replace("jpeg", "jpg")
    for blip in drawing.iter(_BLIP):
        blip.set("{" + _OFFICE_REL + "}embed", identity)
    number = _drawing_id(body)
    for node in drawing.iter(_DOC_PR):
        node.set("id", number)
    relationships = (
        read_xml(package, _RELS)
        if _RELS in package.NameToInfo
        else etree.Element(_REL + "Relationships")
    )
    etree.SubElement(
        relationships,
        _REL + "Relationship",
        Id=identity,
        Type=_OFFICE_REL + "/image",
        Target="media/" + name,
    )
    types = read_xml(package, "[Content_Types].xml")
    etree.SubElement(types, _TYPES + "Override", PartName="/word/media/" + name, ContentType=mime)
    parts.update(
        {
            _RELS: _xml(relationships),
            "[Content_Types].xml": _xml(types),
            "word/media/" + name: image,
        }
    )
    paragraph = etree.Element(WORD + "p")
    paragraph.append(drawing)
    return paragraph


def _split_at(paragraph: etree._Element, text: str, offset: int) -> etree._Element:
    wire = text.encode("utf-16-le")
    if offset * 2 > len(wire):
        refuse("writing_word_scope_conflict")
    try:
        position = len(wire[: offset * 2].decode("utf-16-le"))
    except UnicodeDecodeError:
        refuse("writing_word_scope_conflict")
    left, _, right = _partition(paragraph, position, position)
    tail = etree.Element(WORD + "p")
    properties = paragraph.find(WORD + "pPr")
    if properties is not None:
        tail.append(deepcopy(properties))
        section = properties.find(WORD + "sectPr")
        if section is not None:
            properties.remove(section)
    for run in paragraph.findall(WORD + "r"):
        paragraph.remove(run)
    paragraph.extend(left)
    tail.extend(right)
    return tail


def insert_word(raw: bytes, command: InsertWord, image: bytes | None = None) -> bytes:
    """Produce a qualified new package; no mutation or publication occurs here."""
    imported = import_word(command.command_id, "document.docx", raw)
    if command.block_id >= len(imported.word_blocks):
        refuse("writing_word_scope_conflict")
    anchor = imported.word_blocks[command.block_id]
    if not anchor.editable:
        refuse("writing_word_scope_conflict")
    with ZipFile(BytesIO(raw)) as package:
        body = open_body(package)
        paragraph = list(body.iter(WORD + "p"))[command.block_id]
        tail = _split_at(paragraph, anchor.text, command.offset)
        parts: dict[str, bytes] = {}
        if command.kind == "table":
            if image is not None:
                refuse("writing_word_scope_conflict")
            node = _table(command.rows, command.columns)
        else:
            if image is None:
                refuse("writing_word_scope_conflict")
            node = _picture(package, body, image, parts)
        paragraph.addnext(node)
        node.addnext(tail)
        parts[MAIN] = _xml(body)
        result = BytesIO()
        with ZipFile(result, "w", compression=ZIP_DEFLATED) as output:
            for entry in package.infolist():
                output.writestr(
                    entry,
                    parts.pop(entry.filename) if entry.filename in parts else package.read(entry),
                )
            for name, content in parts.items():
                output.writestr(name, content)
    changed = result.getvalue()
    import_word(command.command_id, "document.docx", changed)
    return changed
