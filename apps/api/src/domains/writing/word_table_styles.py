"""Resolve Word's conditional table styles before publishing inert cell properties."""

import re
from collections.abc import Callable

from lxml import etree

from src.domains.writing.word_package import WORD
from src.domains.writing.word_structure_schemas import NativeBorder, NativeCellStyle

_LOOK_BITS = {
    "firstRow": 0x20,
    "lastRow": 0x40,
    "firstColumn": 0x80,
    "lastColumn": 0x100,
    "noHBand": 0x200,
    "noVBand": 0x400,
}
type WordAttributes = dict[tuple[str, str], str]


def _band_name(position: int, length: int, first: bool, last: bool, size: int, axis: str) -> str:
    if size <= 0 or position < int(first) or position >= length - int(last):
        return ""
    band = 1 + ((position - int(first)) // size) % 2
    return f"band{band}{axis}"


def _conditions(
    table: etree._Element,
    row: int,
    column: int,
    rows: int,
    columns: int,
    span: int,
    band_sizes: tuple[int, int],
) -> list[str]:
    first_row, last_row = table_look(table, "firstRow"), table_look(table, "lastRow")
    first_col, last_col = table_look(table, "firstColumn"), table_look(table, "lastColumn")
    names = ["wholeTable"]
    if not table_look(table, "noHBand"):
        names.append(_band_name(row, rows, first_row, last_row, band_sizes[0], "Horz"))
    if not table_look(table, "noVBand"):
        names.append(_band_name(column, columns, first_col, last_col, band_sizes[1], "Vert"))
    edges = {
        "firstCol": first_col and column == 0,
        "lastCol": last_col and column + span == columns,
        "firstRow": first_row and row == 0,
        "lastRow": last_row and row == rows - 1,
    }
    names.extend(name for name, active in edges.items() if active)
    for name, row_edge, col_edge in [
        ("nwCell", "firstRow", "firstCol"),
        ("neCell", "firstRow", "lastCol"),
        ("swCell", "lastRow", "firstCol"),
        ("seCell", "lastRow", "lastCol"),
    ]:
        if edges[row_edge] and edges[col_edge]:
            names.append(name)
    return names


def native_int(value: str | None, default: int = 0) -> int:
    """Read bounded OOXML integers without trusting arbitrary numeric text."""
    return int(value) if value and re.fullmatch(r"[0-9]{1,7}", value) else default


def native_value(node: etree._Element | None, tag: str, default: str = "") -> str:
    """Read a direct Word child value without XPath expressions from the document."""
    child = node.find(WORD + tag) if node is not None else None
    return child.get(WORD + "val", default) if child is not None else default


def table_look(table: etree._Element, flag: str) -> bool:
    """Respect explicit look flags before their compact bit-field representation."""
    look = table.find(f"{WORD}tblPr/{WORD}tblLook")
    if look is None:
        return False
    explicit = look.get(WORD + flag)
    if explicit is not None:
        return explicit in ("1", "true", "on")
    bits = look.get(WORD + "val", "")
    return (
        bool(int(bits, 16) & _LOOK_BITS[flag]) if re.fullmatch(r"[0-9A-Fa-f]{4}", bits) else False
    )


def _color(node: etree._Element, palette: dict[str, str], *, fill: bool = False) -> str | None:
    value = node.get(WORD + ("fill" if fill else "val"), "")
    theme = node.get(WORD + ("themeFill" if fill else "themeColor"), "")
    value = palette.get(theme, value)
    if not re.fullmatch(r"[0-9a-fA-F]{6}", value):
        return None
    channels = [int(value[i : i + 2], 16) for i in (0, 2, 4)]
    for attribute, tint in [("Shade", False), ("Tint", True)]:
        amount = node.get(WORD + ("themeFill" if fill else "theme") + attribute, "")
        if re.fullmatch(r"[0-9A-Fa-f]{2}", amount):
            factor = int(amount, 16) / 255
            channels = [round(255 - (255 - c) * factor if tint else c * factor) for c in channels]
    return "".join(f"{channel:02X}" for channel in channels)


def _border(node: etree._Element, palette: dict[str, str]) -> NativeBorder:
    kind = node.get(WORD + "val", "single")
    if kind in ("nil", "none"):
        return NativeBorder(kind="none", width_pt=0, color="000000")
    qualified = {"double": "double", "dotted": "dotted", "dashed": "dashed"}.get(kind, "single")
    color = etree.Element("color", {WORD + "val": node.get(WORD + "color", "")})
    for key in ("themeColor", "themeTint", "themeShade"):
        if (value := node.get(WORD + key)) is not None:
            color.set(WORD + key, value)
    return NativeBorder.model_validate(
        {
            "kind": qualified,
            "width_pt": min(native_int(node.get(WORD + "sz"), 4) / 8, 12),
            "color": _color(color, palette) or "000000",
        }
    )


class TableStyles:
    """One cascade per cell; all style chains and theme colors belong to this package."""

    def __init__(
        self,
        chain: Callable[[str], list[etree._Element]],
        palette: dict[str, str],
        attributes: Callable[[etree._Element | None], WordAttributes],
    ) -> None:
        self.chain = chain
        self.palette = palette
        self.cache: dict[str, list[etree._Element]] = {}
        self.attributes = attributes
        self.cell_properties: dict[etree._Element, WordAttributes] = {}

    def _rules(
        self, table: etree._Element, row: int, column: int, rows: int, columns: int, span: int
    ) -> list[etree._Element]:
        key = native_value(table.find(WORD + "tblPr"), "tblStyle")
        if key not in self.cache:
            self.cache[key] = self.chain(key)
        chain = self.cache[key]
        properties: WordAttributes = {}
        for style in [*chain, table]:
            properties.update(self.attributes(style.find(WORD + "tblPr")))
        sizes = (
            native_int(properties.get(("tblStyleRowBandSize", "val")), 1),
            native_int(properties.get(("tblStyleColBandSize", "val")), 1),
        )
        names = _conditions(table, row, column, rows, columns, span, sizes)
        result = list(chain)
        for name in names:
            for style in chain:
                result.extend(
                    rule
                    for rule in style.findall(WORD + "tblStylePr")
                    if rule.get(WORD + "type") == name
                )
        return result

    def cell(
        self,
        table: etree._Element,
        cell: etree._Element,
        row: int,
        column: int,
        rows: int,
        columns: int,
        span: int,
    ) -> NativeCellStyle:
        """Apply inherited conditions, then direct table, row and cell overrides."""
        rules = self._rules(table, row, column, rows, columns, span)
        if (props := table.find(WORD + "tblPr")) is not None:
            rules.append(props)
        if (exceptions := cell.getparent().find(WORD + "tblPrEx")) is not None:
            rules.append(exceptions)
        if (props := cell.find(WORD + "tcPr")) is not None:
            rules.append(props)
        style = NativeCellStyle()
        borders: dict[str, NativeBorder] = {}
        padding = list(style.padding_pt)
        self.cell_properties[cell] = self._apply_rules(rules, style, borders, padding)
        style.padding_pt = (padding[0], padding[1], padding[2], padding[3])
        style.borders = {
            **{
                side: borders[key]
                for side, key in [
                    ("top", "top" if row == 0 else "insideH"),
                    ("bottom", "bottom" if row == rows - 1 else "insideH"),
                    ("left", "left" if column == 0 else "insideV"),
                    ("right", "right" if column + span == columns else "insideV"),
                ]
                if key in borders
            },
            **style.borders,
        }
        return style

    def _apply_rules(
        self,
        rules: list[etree._Element],
        style: NativeCellStyle,
        borders: dict[str, NativeBorder],
        padding: list[float],
    ) -> WordAttributes:
        """Resolve the text defaults and inert cell properties through the same cascade."""
        defaults: WordAttributes = {}
        for rule in rules:
            nodes = (
                [rule]
                if rule.tag in (WORD + "tblPr", WORD + "tblPrEx", WORD + "tcPr")
                else list(rule)
            )
            for node in nodes:
                if node.tag in (WORD + "pPr", WORD + "rPr"):
                    defaults.update(self.attributes(node))
                if node.tag == WORD + "rPr":
                    self._text(style, node)
                elif node.tag in (WORD + "tblPr", WORD + "tblPrEx", WORD + "tcPr"):
                    self._cell(style, node, borders, padding)
        return defaults

    def _borders(self, node: etree._Element) -> dict[str, NativeBorder]:
        return {
            etree.QName(child).localname: _border(child, self.palette)
            for child in node
            if isinstance(child.tag, str)
            and etree.QName(child).localname
            in ("top", "right", "bottom", "left", "insideH", "insideV", "tl2br", "tr2bl")
        }

    def _text(self, style: NativeCellStyle, props: etree._Element) -> None:
        for tag in ("b", "i"):
            if (node := props.find(WORD + tag)) is not None:
                setattr(
                    style,
                    "bold" if tag == "b" else "italic",
                    node.get(WORD + "val", "1") in ("1", "true", "on"),
                )
        if (node := props.find(WORD + "color")) is not None:
            style.color = _color(node, self.palette)
        if (node := props.find(WORD + "sz")) is not None:
            style.font_size = min(native_int(node.get(WORD + "val"), 22) / 2, 144)

    def _cell(
        self,
        style: NativeCellStyle,
        node: etree._Element,
        borders: dict[str, NativeBorder],
        padding: list[float],
    ) -> None:
        if (shading := node.find(WORD + "shd")) is not None:
            style.background = _color(shading, self.palette, fill=True)
        if (vertical := native_value(node, "vAlign")) in ("top", "center", "bottom"):
            style.vertical_align = NativeCellStyle.model_validate(
                {"vertical_align": vertical}
            ).vertical_align
        if (lines := node.find(WORD + "tblBorders")) is not None:
            borders.update(self._borders(lines))
        if (lines := node.find(WORD + "tcBorders")) is not None:
            style.borders = {**style.borders, **self._borders(lines)}
        for tag in ("tblCellMar", "tcMar"):
            if (margins := node.find(WORD + tag)) is not None:
                for index, side in enumerate(("top", "right", "bottom", "left")):
                    if (item := margins.find(WORD + side)) is not None:
                        padding[index] = min(native_int(item.get(WORD + "w")) / 20, 144)
