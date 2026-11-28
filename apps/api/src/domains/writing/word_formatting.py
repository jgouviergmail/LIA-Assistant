"""Apply only the direct run properties explicitly chosen in the editor."""

import re
from bisect import bisect_left, bisect_right
from collections.abc import Callable, Iterator

from lxml import etree

from src.domains.writing.style_ranges import coalesce_styles, utf16_length
from src.domains.writing.style_schemas import WordFormatting, WordParagraphFormatting, WordStyleSpan
from src.domains.writing.word_package import WORD
from src.domains.writing.word_properties import property_element
from src.domains.writing.word_runs import read_text, with_text


def _properties(formatting: WordFormatting) -> Iterator[tuple[str, str]]:
    for enabled, names in ((formatting.bold, ("b", "bCs")), (formatting.italic, ("i", "iCs"))):
        if enabled is not None:
            yield from ((WORD + name, "1" if enabled else "0") for name in names)
    if formatting.underline is not None:
        yield WORD + "u", "single" if formatting.underline else "none"
    if formatting.strike is not None:
        yield WORD + "strike", "1" if formatting.strike else "0"
    for value, properties in (
        (formatting.vertical, ("vertAlign",)),
        (
            None if formatting.font_size is None else str(round(formatting.font_size * 2)),
            ("sz", "szCs"),
        ),
        (formatting.color, ("color",)),
        (formatting.highlight, ("highlight",)),
    ):
        if value is not None:
            yield from ((WORD + name, value) for name in properties)


def apply_run_formatting(paragraph: etree._Element, formatting: WordFormatting) -> None:
    """Set direct formatting on the surviving runs and any generated Word marks."""
    changes = tuple(_properties(formatting))
    for run in paragraph.iter(WORD + "r"):
        properties = run.find(WORD + "rPr")
        if properties is None:
            properties = etree.Element(WORD + "rPr")
            run.insert(0, properties)
        for tag, value in changes:
            prop = property_element(properties, tag)
            prop.set(WORD + "val", value)
            if tag == WORD + "color":
                for attribute in ("themeColor", "themeTint", "themeShade"):
                    prop.attrib.pop(WORD + attribute, None)


def apply_selected_formatting(paragraph: etree._Element, spans: tuple[WordStyleSpan, ...]) -> None:
    """Split runs on UTF-16 selection boundaries while keeping unrelated properties."""
    offset = 0
    starts = [span.start for span in spans]
    ends = [span.end for span in spans]
    for run in list(paragraph.iter(WORD + "r")):
        text = read_text(run)
        end = offset + utf16_length(text)
        # Both partitions are ordered: never rescan all spans for each Office run.
        relevant = spans[bisect_right(ends, offset) : bisect_left(starts, end)]
        if relevant:
            cuts = sorted(
                {
                    offset,
                    end,
                    *(max(offset, span.start) for span in relevant),
                    *(min(end, span.end) for span in relevant),
                }
            )
            wire = text.encode("utf-16-le")
            parent = run.getparent()
            assert parent is not None
            position = parent.index(run)
            parent.remove(run)
            for left, right in zip(cuts, cuts[1:], strict=False):
                piece = with_text(
                    run, wire[(left - offset) * 2 : (right - offset) * 2].decode("utf-16-le")
                )
                index = bisect_right(starts, left) - 1
                if index >= 0 and spans[index].end > left:
                    apply_run_formatting(piece, spans[index].formatting)
                parent.insert(position, piece)
                position += 1
        offset = end


def apply_paragraph_formatting(
    paragraph: etree._Element, formatting: WordParagraphFormatting
) -> None:
    """Write paragraph settings without touching section or table layout."""
    properties = paragraph.find(WORD + "pPr")
    if properties is None:
        properties = etree.Element(WORD + "pPr")
        paragraph.insert(0, properties)
    values: list[tuple[str, str, str]] = []
    if formatting.alignment is not None:
        values.append(("jc", "val", formatting.alignment))
    if formatting.heading is not None:
        level = formatting.heading
        values.extend(
            (
                ("pStyle", "val", f"Heading{level}" if level else "Normal"),
                ("outlineLvl", "val", str(level - 1 if level else 9)),
            )
        )
    if formatting.line_spacing is not None:
        values.extend(
            (
                ("spacing", "line", str(round(formatting.line_spacing * 240))),
                ("spacing", "lineRule", "auto"),
            )
        )
    for tag, attribute, value in values:
        prop = property_element(properties, WORD + tag)
        prop.set(WORD + attribute, value)


def read_run_styles(
    paragraph: etree._Element,
    *,
    nested: bool = False,
    reader: Callable[[etree._Element], WordFormatting] | None = None,
) -> tuple[WordStyleSpan, ...]:
    """Project supported direct run properties without flattening inherited styles."""
    result: list[WordStyleSpan] = []
    offset = 0
    for run in (paragraph.iter(WORD + "r") if nested else paragraph.findall(WORD + "r")):
        end = offset + utf16_length(read_text(run))
        formatting = (reader or read_run_formatting)(run)
        if formatting.has_overrides and end > offset:
            result.append(WordStyleSpan(start=offset, end=end, formatting=formatting))
        offset = end
    return coalesce_styles(tuple(result))


def read_run_formatting(run: etree._Element) -> WordFormatting:
    def value(tag: str) -> str | None:
        prop = run.find(f"{WORD}rPr/{WORD}{tag}")
        return None if prop is None else prop.get(WORD + "val", "1")

    def enabled(tag: str) -> bool | None:
        found = value(tag)
        return None if found is None else found not in ("0", "false", "off", "none")

    size = value("sz")
    points = int(size) / 2 if size is not None and size.isdecimal() and len(size) <= 3 else None
    color = value("color")
    vertical = value("vertAlign")
    highlight = value("highlight")
    return WordFormatting.model_validate(
        {
            "bold": enabled("b"),
            "italic": enabled("i"),
            "underline": enabled("u"),
            "strike": enabled("strike"),
            "font_size": points if points is not None and 4 <= points <= 144 else None,
            "color": color if color and re.fullmatch(r"[0-9A-Fa-f]{6}", color) else None,
            "vertical": vertical if vertical in ("baseline", "subscript", "superscript") else None,
            "highlight": (
                highlight if highlight in ("none", "yellow", "green", "cyan", "magenta") else None
            ),
        }
    )
