"""Add private native numbering definitions without rewriting existing Office parts."""

from collections.abc import Sequence
from zipfile import ZipFile

from lxml import etree

from src.domains.writing.errors import refuse
from src.domains.writing.schemas import WordBlock
from src.domains.writing.word_package import WORD, read_xml
from src.domains.writing.word_properties import property_element

_NUMBERING = "word/numbering.xml"
_REL = "http://schemas.openxmlformats.org/package/2006/relationships"
_CONTENT = "http://schemas.openxmlformats.org/package/2006/content-types"
_NUMBERING_TYPE = "http://schemas.openxmlformats.org/officeDocument/2006/relationships/numbering"


def _number(value: str) -> int:
    """Office list identifiers are nonnegative signed 32-bit decimals."""
    if len(value) > 10 or not value.isascii() or not value.isdecimal():
        refuse("writing_word_invalid", 415)
    result = int(value)
    if result > 2_147_483_644:
        refuse("writing_word_unsupported", 415)
    return result


def _next_identifier(root: etree._Element) -> int:
    """Allocate above both identifier vocabularies without rewriting existing definitions."""
    numbers = [
        _number(value)
        for node in root
        for value in (node.get(WORD + "numId"), node.get(WORD + "abstractNumId"))
        if value is not None
    ]
    return max(numbers, default=0) + 1


def prepare_lists(
    package: ZipFile, blocks: Sequence[WordBlock]
) -> tuple[dict[str, bytes], dict[str, int]]:
    """Allocate list definitions in this export; never reuse the person's definition IDs."""
    kinds = {
        style.list_kind
        for block in blocks
        for style in (
            block.paragraph_formatting,
            *(span.formatting for span in block.paragraph_styles),
        )
        if style is not None
    } - {None, "none"}
    if not kinds:
        return {}, {}
    root = (
        read_xml(package, _NUMBERING)
        if _NUMBERING in package.namelist()
        else etree.Element(WORD + "numbering", nsmap={"w": WORD[1:-1]})
    )
    next_id = _next_identifier(root)
    mapping: dict[str, int] = {}
    for kind in sorted(kind for kind in kinds if kind is not None):
        mapping[kind] = next_id
        abstract = etree.Element(WORD + "abstractNum", {WORD + "abstractNumId": str(next_id)})
        first_num = root.find(WORD + "num")
        root.insert(len(root) if first_num is None else root.index(first_num), abstract)
        level = etree.SubElement(abstract, WORD + "lvl", {WORD + "ilvl": "0"})
        for tag, value in (
            ("start", "1"),
            ("numFmt", kind),
            ("lvlText", "•" if kind == "bullet" else "%1."),
            ("lvlJc", "left"),
        ):
            etree.SubElement(level, WORD + tag, {WORD + "val": value})
        props = etree.SubElement(level, WORD + "pPr")
        etree.SubElement(props, WORD + "ind", {WORD + "left": "720", WORD + "hanging": "360"})
        num = etree.SubElement(root, WORD + "num", {WORD + "numId": str(next_id)})
        etree.SubElement(num, WORD + "abstractNumId", {WORD + "val": str(next_id)})
        next_id += 1
    parts = {_NUMBERING: etree.tostring(root, encoding="UTF-8", xml_declaration=True)}
    if _NUMBERING not in package.namelist():
        _declare_part(package, parts)
    return parts, mapping


def _declare_part(package: ZipFile, parts: dict[str, bytes]) -> None:
    """Wire the new part for minimal DOCX packages which contain no numbering."""
    rel_path = "word/_rels/document.xml.rels"
    rels = (
        read_xml(package, rel_path)
        if rel_path in package.namelist()
        else etree.Element(f"{{{_REL}}}Relationships")
    )
    identifiers = {node.get("Id") for node in rels}
    identifier = "liaNumbering"
    while identifier in identifiers:
        identifier += "_"
    etree.SubElement(
        rels, f"{{{_REL}}}Relationship", Id=identifier, Type=_NUMBERING_TYPE, Target="numbering.xml"
    )
    parts[rel_path] = etree.tostring(rels, encoding="UTF-8", xml_declaration=True)
    content = read_xml(package, "[Content_Types].xml")
    etree.SubElement(
        content,
        f"{{{_CONTENT}}}Override",
        PartName="/word/numbering.xml",
        ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.numbering+xml",
    )
    parts["[Content_Types].xml"] = etree.tostring(content, encoding="UTF-8", xml_declaration=True)


def apply_list(paragraph: etree._Element, kind: str | None, mapping: dict[str, int]) -> None:
    """Set an actual numPr; numId zero cancels numbering inherited from a style."""
    if kind is None:
        return
    props = paragraph.find(WORD + "pPr")
    if props is None:
        props = etree.Element(WORD + "pPr")
        paragraph.insert(0, props)
    for old in props.findall(WORD + "numPr"):
        props.remove(old)
    numbering = property_element(props, WORD + "numPr")
    etree.SubElement(numbering, WORD + "ilvl", {WORD + "val": "0"})
    etree.SubElement(
        numbering, WORD + "numId", {WORD + "val": str(0 if kind == "none" else mapping[kind])}
    )
