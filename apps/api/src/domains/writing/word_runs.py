"""Lossless text and run splitting for admitted Office paragraphs."""

import re
from copy import deepcopy

from lxml import etree

from src.domains.writing.word_package import WORD, XML_SPACE

_TEXT_NODES = {WORD + "tab": "\t", WORD + "br": "\n", WORD + "cr": "\n"}
_SPLIT_CONTROL = re.compile(r"([\t\n])")


def read_text(paragraph: etree._Element, *, include_property_tabs: bool = False) -> str:
    """Read current words and controls, omitting deleted and moved-from content."""
    return "".join(
        node.text or "" if node.tag == WORD + "t" else _TEXT_NODES[node.tag]
        for node in paragraph.iter(WORD + "t", *_TEXT_NODES)
        if next(node.iterancestors(WORD + "del", WORD + "moveFrom"), None) is None
        and (
            include_property_tabs
            or ((parent := node.getparent()) is not None and parent.tag == WORD + "r")
        )
    )


def slice_run(run: etree._Element, start: int, end: int, *, deleted: bool) -> etree._Element:
    """Copy the characters ``start:end`` of a run, keeping each of its own elements.

    A line break keeps its kind (``w:br`` with its attributes, ``w:cr``) and a tab stays a tab:
    the words a proposal keeps or removes are the run's own, never a rebuilt likeness.

    Args:
        run: An admitted run (text, tabs and breaks under its properties).
        start: First character, in :func:`read_text` offsets of the run.
        end: First character after the slice.
        deleted: Write the words as deleted text (``w:delText``).

    Returns:
        A new run with the run's properties and the selected content.
    """
    copy = etree.Element(WORD + "r", dict(run.attrib))
    offset = 0
    for child in run:
        if child.tag == WORD + "rPr":
            copy.append(deepcopy(child))
            continue
        size = len(child.text or "") if child.tag == WORD + "t" else int(child.tag in _TEXT_NODES)
        left, right = max(start, offset), min(end, offset + size)
        offset += size
        if left >= right:
            continue
        if child.tag != WORD + "t":
            copy.append(deepcopy(child))
            continue
        piece = (child.text or "")[left - (offset - size) : right - (offset - size)]
        leaf = etree.SubElement(copy, WORD + ("delText" if deleted else "t"))
        if piece != piece.strip():
            leaf.set(XML_SPACE, "preserve")
        leaf.text = piece
    return copy


def with_text(
    template: etree._Element | None, text: str, *, deleted: bool = False
) -> etree._Element:
    """Copy the original run properties and replace only its visible words."""
    run = etree.Element(WORD + "r") if template is None else deepcopy(template)
    for child in list(run):
        if child.tag != WORD + "rPr":
            run.remove(child)
    for piece in filter(None, _SPLIT_CONTROL.split(text)):
        if piece in ("\n", "\t"):
            etree.SubElement(run, WORD + ("tab" if piece == "\t" else "br"))
            continue
        leaf = etree.SubElement(run, WORD + ("delText" if deleted else "t"))
        if piece != piece.strip():
            leaf.set(XML_SPACE, "preserve")
        leaf.text = piece
    return run
