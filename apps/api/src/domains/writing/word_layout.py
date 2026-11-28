"""Read presentation from the retained package, independent of mutable revision content."""

import re
from io import BytesIO
from typing import Literal
from zipfile import ZipFile

from lxml import etree
from pydantic import BaseModel, Field

from src.core.constants import WRITING_WORD_MAX_PARAGRAPH_CHARS
from src.domains.writing.style_ranges import rebase_styles
from src.domains.writing.style_schemas import WordFormatting, WordStyleSpan
from src.domains.writing.word_formatting import read_run_formatting, read_run_styles
from src.domains.writing.word_images import NativePicture, WordPictures
from src.domains.writing.word_numbering import NativeNumbering
from src.domains.writing.word_package import WORD, open_body, read_xml
from src.domains.writing.word_runs import read_text
from src.domains.writing.word_source import NativeWordSource
from src.domains.writing.word_structure import WordStructure
from src.domains.writing.word_structure_schemas import NativeTabStop, NativeWordNode
from src.domains.writing.word_table_styles import TableStyles

_DRAWING = "{http://schemas.openxmlformats.org/drawingml/2006/main}"
type _Attributes = dict[tuple[str, str], str]


class NativeParagraph(BaseModel):
    """Display defaults; none of them is a request to change the Word file."""

    heading: int | None = Field(default=None, description="Semantic outline level")
    font_size: float | None = Field(default=None, description="Inherited font size in points")
    font: str | None = Field(default=None, description="Local font family")
    color: str | None = Field(default=None, description="Inherited RGB color")
    bold: bool = Field(default=False, description="Inherited bold weight")
    italic: bool = Field(default=False, description="Inherited italic style")
    before_pt: float | None = Field(default=None, description="Space before the paragraph")
    after_pt: float | None = Field(default=None, description="Space after the paragraph")
    line_height: float | None = Field(default=None, description="Multiple of line height")
    alignment: str | None = Field(default=None, description="Native horizontal alignment")
    indent_pt: float = Field(default=0, description="Leading indentation in points")
    hanging_pt: float = Field(default=0, description="Hanging indentation in points")
    marker: str = Field(default="", description="Visible native list marker")
    list_level: int | None = Field(
        default=None,
        description="Nesting level of a list item, 0 at the top",
        exclude_if=lambda value: value is None,
    )
    tabs: tuple[NativeTabStop, ...] = Field(
        default=(),
        description="Resolved native tab positions and leaders",
        exclude_if=lambda value: not value,
    )
    hidden_prefix: int = Field(
        default=0,
        ge=0,
        description="Retained legacy property controls which are not visible text",
        exclude_if=lambda value: value == 0,
    )
    runs: tuple[WordStyleSpan, ...] = Field(
        default=(),
        description="Inherited character styles and protected run properties in revision offsets",
        exclude_if=lambda value: not value,
    )
    pictures: tuple[NativePicture, ...] = Field(
        default=(), description="Embedded native pictures", exclude_if=lambda value: not value
    )


def _attrs(element: etree._Element | None) -> _Attributes:
    if element is None:
        return {}
    result = {}
    for child in element:
        if not isinstance(child.tag, str):
            continue
        name = child.tag.removeprefix(WORD)
        result[name, "val"] = child.get(WORD + "val", "1")
        result.update(((name, k.removeprefix(WORD)), v) for k, v in child.attrib.items())
        if name == "numPr":
            result.update(
                (("numPr", etree.QName(item).localname), item.get(WORD + "val", ""))
                for item in child
                if isinstance(item.tag, str)
            )
    return result


def _number(value: str | None, unit: int, maximum: int) -> float | None:
    if value is None or not re.fullmatch(r"[0-9]{1,7}", value):
        return None
    return min(int(value) / unit, maximum)


class _Styles:
    def __init__(self, package: ZipFile) -> None:
        styles = (
            read_xml(package, "word/styles.xml")
            if "word/styles.xml" in package.NameToInfo
            else etree.Element("styles")
        )
        self.by_id = {s.get(WORD + "styleId", ""): s for s in styles.findall(WORD + "style")}
        self.default = next(
            (
                key
                for key, s in self.by_id.items()
                if s.get(WORD + "type") == "paragraph" and s.get(WORD + "default") == "1"
            ),
            "",
        )
        self.base = _attrs(styles.find(f"{WORD}docDefaults/{WORD}pPrDefault/{WORD}pPr")) | _attrs(
            styles.find(f"{WORD}docDefaults/{WORD}rPrDefault/{WORD}rPr")
        )
        self.cache: dict[str, _Attributes] = {}
        self.characters: dict[str, WordFormatting] = {"": WordFormatting()}
        self.fonts: dict[str, str] = {}
        self.colors: dict[str, str] = {}
        if "word/theme/theme1.xml" in package.NameToInfo:
            theme = read_xml(package, "word/theme/theme1.xml")
            scheme = theme.find(f".//{_DRAWING}clrScheme")
            if scheme is not None:
                self.colors = {
                    etree.QName(item)
                    .localname: item[0]
                    .get("lastClr" if item[0].tag == _DRAWING + "sysClr" else "val", "")
                    for item in scheme
                    if len(item)
                }
            for key in ("major", "minor"):
                latin = theme.find(f".//{_DRAWING}fontScheme/{_DRAWING}{key}Font/{_DRAWING}latin")
                if latin is not None:
                    self.fonts[key] = latin.get("typeface", "")

    def _chain(self, key: str) -> list[etree._Element]:
        chain: list[etree._Element] = []
        seen: set[str] = set()
        current = key
        while current in self.by_id and current not in seen and len(chain) < 64:
            seen.add(current)
            style = self.by_id[current]
            chain.append(style)
            current = _attrs(style).get(("basedOn", "val"), "")
        chain.reverse()
        return chain

    def character(self, run: etree._Element) -> WordFormatting:
        style = run.find(f"{WORD}rPr/{WORD}rStyle")
        key = style.get(WORD + "val", "") if style is not None else ""
        if key not in self.characters:
            values = {}
            for parent in self._chain(key):
                values.update(read_run_formatting(parent).model_dump(exclude_none=True))
            self.characters[key] = WordFormatting.model_validate(values)
        return self.characters[key]

    def protected_character(self, run: etree._Element) -> WordFormatting:
        return self.character(run).model_copy(
            update=read_run_formatting(run).model_dump(exclude_none=True)
        )

    def resolve(self, key: str, table_defaults: _Attributes | None = None) -> _Attributes:
        if key not in self.cache:
            props = {}
            for style in self._chain(key):
                props.update(_attrs(style.find(WORD + "pPr")))
                props.update(_attrs(style.find(WORD + "rPr")))
            self.cache[key] = props
        return self.base | (table_defaults or {}) | self.cache[key]

    def tabs(self, paragraph: etree._Element) -> tuple[NativeTabStop, ...]:
        direct = paragraph.find(WORD + "pPr")
        key = _attrs(direct).get(("pStyle", "val"), self.default)
        properties = [parent.find(WORD + "pPr") for parent in self._chain(key)] + [direct]
        stops: dict[float, NativeTabStop] = {}
        for props in properties:
            if props is None:
                continue
            for tab in props.findall(f"{WORD}tabs/{WORD}tab"):
                position = _number(tab.get(WORD + "pos"), 20, 1440)
                alignment = tab.get(WORD + "val", "left")
                if position is None:
                    continue
                if alignment == "clear":
                    stops.pop(position, None)
                elif alignment in ("left", "right", "center", "decimal", "bar"):
                    leader = tab.get(WORD + "leader", "none")
                    stops[position] = NativeTabStop.model_validate(
                        {
                            "position_pt": position,
                            "alignment": alignment,
                            "leader": (
                                leader
                                if leader in ("dot", "hyphen", "underscore", "heavy", "middleDot")
                                else "none"
                            ),
                        }
                    )
        return tuple(stops[key] for key in sorted(stops))


def _layout(
    paragraph: etree._Element,
    styles: _Styles,
    numbering: NativeNumbering,
    table_defaults: _Attributes | None = None,
) -> NativeParagraph:
    props = paragraph.find(WORD + "pPr")
    direct = _attrs(props)
    inherited = styles.resolve(direct.get(("pStyle", "val"), styles.default), table_defaults)
    values = inherited | direct
    source = paragraph.find(f"{WORD}r/{WORD}rPr/{WORD}rFonts")
    fonts = values | (_attrs(source.getparent()) if source is not None else {})
    family = styles.fonts.get(fonts.get(("rFonts", "asciiTheme"), "")[:5]) or fonts.get(
        ("rFonts", "ascii")
    )
    level = values.get(("outlineLvl", "val"), "")
    color = values.get(("color", "val"), "")
    marker, indent, hanging, list_level = numbering.marker(props, inherited)
    line = _number(values.get(("spacing", "line")), 240, 8)
    return NativeParagraph(
        heading=int(level) + 1 if level in tuple("012345678") else None,
        font_size=_number(values.get(("sz", "val")), 2, 144),
        font=family if family and re.fullmatch(r"[\w .-]{1,64}", family) else None,
        color=color if re.fullmatch(r"[\da-fA-F]{6}", color) else None,
        bold=values.get(("b", "val")) in ("1", "true", "on"),
        italic=values.get(("i", "val")) in ("1", "true", "on"),
        before_pt=_number(values.get(("spacing", "before")), 20, 144),
        after_pt=_number(values.get(("spacing", "after")), 20, 144),
        line_height=line if values.get(("spacing", "lineRule"), "auto") == "auto" else None,
        alignment=values.get(("jc", "val")),
        indent_pt=(
            indent
            if ("ind", "left") not in values
            else _number(values["ind", "left"], 20, 360) or 0
        ),
        hanging_pt=(
            hanging
            if ("ind", "hanging") not in values
            else _number(values["ind", "hanging"], 20, 360) or 0
        ),
        marker=marker,
        list_level=list_level,
        tabs=styles.tabs(paragraph),
    )


class NativePresentation(BaseModel):
    """Presentation-only values, never stored in editorial revisions."""

    paragraphs: tuple[NativeParagraph, ...] = Field(description="Paragraph display properties")
    structure: tuple[NativeWordNode, ...] = Field(description="Ordered native body structure")


def read_word_presentation(
    raw: bytes | NativeWordSource,
    protected: frozenset[int] = frozenset(),
    texts: tuple[str, ...] = (),
    *,
    projection_version: Literal[1, 2] = 2,
) -> NativePresentation:
    """Resolve Word styles and list counters once in reading order, including legacy imports."""
    if isinstance(raw, NativeWordSource):
        raw = raw.materialize()
    with ZipFile(BytesIO(raw)) as package:
        body = open_body(package)
        styles = _Styles(package)
        numbering = NativeNumbering(package)
        tables = TableStyles(styles._chain, styles.colors, _attrs)
        structure = WordStructure(body, tables).children(body)
        pictures = WordPictures(package)
        result = []
        for index, paragraph in enumerate(body.iter(WORD + "p")):
            cell = next(paragraph.iterancestors(WORD + "tc"), None)
            item = _layout(paragraph, styles, numbering, tables.cell_properties.get(cell))
            source = read_text(paragraph, include_property_tabs=projection_version == 1)
            prefix = (
                len(paragraph.findall(f"{WORD}pPr/{WORD}tabs/{WORD}tab"))
                if projection_version == 1
                else 0
            )
            current = texts[index] if index < len(texts) else source
            item.hidden_prefix = min(prefix, len(current) - len(current.lstrip("\t")))
            item.pictures = pictures.read(paragraph, prefix)
            if len(source) <= WRITING_WORD_MAX_PARAGRAPH_CHARS:
                reader = styles.protected_character if index in protected else styles.character
                runs = read_run_styles(paragraph, nested=True, reader=reader)
                if prefix:
                    runs = tuple(
                        span.model_copy(
                            update={"start": span.start + prefix, "end": span.end + prefix}
                        )
                        for span in runs
                    )
                item.runs = (
                    rebase_styles(source, texts[index], runs) if index < len(texts) else runs
                )
            result.append(item)
        return NativePresentation(paragraphs=tuple(result), structure=structure)


def read_word_layout(
    raw: bytes,
    protected: frozenset[int] = frozenset(),
    texts: tuple[str, ...] = (),
) -> tuple[NativeParagraph, ...]:
    """Read the paragraph-only projection through the complete presentation reader."""
    return read_word_presentation(raw, protected, texts).paragraphs
