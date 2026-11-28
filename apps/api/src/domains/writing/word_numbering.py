"""Resolve native list instances, nested levels and restarts for the editable projection."""

import re
from typing import NamedTuple
from zipfile import ZipFile

from lxml import etree

from src.domains.writing.word_package import WORD, read_xml


class ListMarker(NamedTuple):
    """A paragraph's visible list marker, its indentation and its nesting level (0 = top)."""

    text: str
    indent: float
    hanging: float
    level: int | None


_NO_MARKER = ListMarker("", 0, 0, None)


def _value(node: etree._Element | None, tag: str, default: str = "") -> str:
    child = node.find(WORD + tag) if node is not None else None
    return child.get(WORD + "val", default) if child is not None else default


def _integer(value: str, default: int = 0) -> int:
    return int(value) if re.fullmatch(r"[0-9]{1,7}", value) else default


def _indents(level: etree._Element, depth: int) -> tuple[float, float]:
    ind = level.find(f"{WORD}pPr/{WORD}ind")
    if ind is None:
        return 36 * (depth + 1), 18
    left = _integer(ind.get(WORD + "left", ""))
    hanging = _integer(ind.get(WORD + "hanging", ""))
    return min(left / 20, 360), min(hanging / 20, 360)


class NativeNumbering:
    """Counters are scoped to a single package and numbering instance."""

    def __init__(self, package: ZipFile) -> None:
        root = (
            read_xml(package, "word/numbering.xml")
            if "word/numbering.xml" in package.NameToInfo
            else etree.Element("numbering")
        )
        self.levels = {
            (abstract.get(WORD + "abstractNumId", ""), level.get(WORD + "ilvl", "")): level
            for abstract in root.findall(WORD + "abstractNum")
            for level in abstract.findall(WORD + "lvl")
        }
        self.instances = {
            num.get(WORD + "numId", ""): _value(num, "abstractNumId")
            for num in root.findall(WORD + "num")
        }
        self.overrides = {
            (num.get(WORD + "numId", ""), override.get(WORD + "ilvl", "")): override
            for num in root.findall(WORD + "num")
            for override in num.findall(WORD + "lvlOverride")
        }
        self.counters: dict[str, dict[int, int]] = {}

    def marker(
        self, props: etree._Element | None, inherited: dict[tuple[str, str], str]
    ) -> ListMarker:
        """Return a text-free marker, the indentation of its body and first line, its level."""
        num = props.find(WORD + "numPr") if props is not None else None
        key = _value(num, "numId", inherited.get(("numPr", "numId"), ""))
        depth = _value(num, "ilvl", inherited.get(("numPr", "ilvl"), "0"))
        if key == "0" or key not in self.instances or depth not in tuple("012345678"):
            return _NO_MARKER
        override = self.overrides.get((key, depth))
        level = override.find(WORD + "lvl") if override is not None else None
        if level is None:
            level = self.levels.get((self.instances[key], depth))
        if level is None:
            return _NO_MARKER
        start = _integer(_value(override, "startOverride", _value(level, "start", "1")), 1)
        pos = int(depth)
        counts = self.counters.setdefault(key, {})
        for deeper in range(pos + 1, 9):
            counts.pop(deeper, None)
        counts[pos] = counts.get(pos, start - 1) + 1
        template = _value(level, "lvlText", "%1.")[:64]
        kind = _value(level, "numFmt")
        if kind == "bullet":
            marker = {"\uf0b7": "•", "\uf0a7": "▪", "o": "○"}.get(template, template)
        elif kind == "none":
            marker = ""
        else:
            marker = re.sub(r"%([1-9])", lambda m: str(counts.get(int(m[1]) - 1, 1)), template)
        return ListMarker(marker, *_indents(level, pos), pos)
