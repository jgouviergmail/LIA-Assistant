"""The Word passage a request authorizes: how the model reads it, and how its edits are held.

The model reads each paragraph of the passage with what it looks like (heading, list item and its
level, table cell), whether it may be rewritten, and whether words outside the selection stay
before or after it. It answers with range edits (``first``..``last`` replaced by paragraphs, each
in the form of a passage paragraph, ``text: null`` keeping one). This module turns that answer
into the edits the document can take: what is mechanically repairable is repaired (ADR-184), what
would need an invented intent is refused.
"""

from __future__ import annotations

import re
from collections.abc import Sequence
from dataclasses import dataclass, replace
from io import BytesIO
from typing import Protocol
from zipfile import ZipFile

from lxml import etree

from src.core.constants import WRITING_WORD_MAX_BLOCKS
from src.domains.writing.errors import refuse
from src.domains.writing.review_schemas import WordParagraphPlan, WordRangeEdit
from src.domains.writing.review_scope import PassageSlice
from src.domains.writing.schemas import WordBlock
from src.domains.writing.word_layout import NativeParagraph, read_word_presentation
from src.domains.writing.word_package import WORD, open_body
from src.domains.writing.word_paragraphs import paragraph_count
from src.domains.writing.word_revisions import carries_revision

# Characters XML 1.0 cannot carry, lone surrogates included (a model's JSON may escape one).
_INVALID_XML = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\ud800-\udfff￾￿]")
_REFUSAL = "writing_word_edit_invalid"


class ModelParagraph(Protocol):
    """One paragraph of a model edit, as the answer schema reads it."""

    @property
    def text(self) -> str | None:
        """The paragraph's words, or None to keep ``like`` unchanged."""
        ...

    @property
    def like(self) -> int:
        """The passage paragraph whose form it takes, or the one kept."""
        ...


class ModelEdit(Protocol):
    """One model edit, as the answer schema reads it."""

    @property
    def first(self) -> int:
        """First passage paragraph replaced."""
        ...

    @property
    def last(self) -> int:
        """Last passage paragraph replaced."""
        ...

    @property
    def paragraphs(self) -> Sequence[ModelParagraph]:
        """The paragraphs that replace them, in order."""
        ...


@dataclass(frozen=True)
class PassageParagraph:
    """One paragraph of the passage, with what the model and the edits need to know of it."""

    slice: PassageSlice
    form: str | None
    cell: str | None
    container: int
    host: int | None
    section_break: bool

    @property
    def id(self) -> int:
        """The paragraph's identity in the projection."""
        return self.slice.block.id

    @property
    def editable(self) -> bool:
        """Whether LIA may rewrite it (parser and protected phrases)."""
        return self.slice.block.editable


def _is_list_item(layout: NativeParagraph | None) -> bool:
    return layout is not None and layout.heading is None and layout.list_level is not None


def _nesting(layout: NativeParagraph) -> tuple[float, int]:
    """How deep a list item sits: its indentation first (a « List Bullet 2 » style is often
    another list at level 0, indented further), its list level second."""
    return layout.indent_pt, layout.list_level or 0


def _form(layout: NativeParagraph | None, depths: dict[tuple[float, int], int]) -> str | None:
    if layout is None:
        return None
    if layout.heading is not None:
        return f"heading {layout.heading}"
    if _is_list_item(layout):
        marker = f" {layout.marker}" if layout.marker else ""
        return f"list item{marker}, level {depths[_nesting(layout)]}"
    return None


def _cell(paragraph: etree._Element, tables: dict[etree._Element, int]) -> str | None:
    cell = next(paragraph.iterancestors(WORD + "tc"), None)
    row = cell.getparent() if cell is not None else None
    table = row.getparent() if row is not None else None
    if cell is None or row is None or table is None or table not in tables:
        return None
    rows = table.findall(WORD + "tr")
    cells = row.findall(WORD + "tc")
    return f"table {tables[table]}, row {rows.index(row) + 1}, column {cells.index(cell) + 1}"


def _first_paragraphs(blocks: Sequence[WordBlock]) -> dict[int, int]:
    """Each block's first physical paragraph: a block with paragraph styles renders several."""
    first: dict[int, int] = {}
    position = 0
    for block in blocks:
        first[block.id] = position
        position += paragraph_count(block)
    return first


def _depths(layouts: Sequence[NativeParagraph]) -> dict[tuple[float, int], int]:
    """The passage's list nestings, numbered from 1 for the outermost."""
    nestings = sorted({_nesting(layout) for layout in layouts if _is_list_item(layout)})
    return {nesting: level for level, nesting in enumerate(nestings, start=1)}


def _held(piece: PassageSlice, element: etree._Element, *, hosted: bool) -> PassageSlice:
    """Read as locked: a paragraph carrying another author's pending revision, and a text box's
    paragraph (its words travel with the paragraph that holds the text box)."""
    if piece.block.editable and (hosted or carries_revision(element)):
        return replace(piece, block=piece.block.model_copy(update={"editable": False}))
    return piece


def describe_passage(
    rendered: bytes, blocks: Sequence[WordBlock], passage: Sequence[PassageSlice]
) -> tuple[PassageParagraph, ...]:
    """Describe each paragraph of a passage from the package the editor shows.

    Args:
        rendered: The current revision's package.
        blocks: Its projection, in reading order.
        passage: The authorized slices.

    Returns:
        The passage's paragraphs, in reading order.
    """
    presentation = read_word_presentation(rendered).paragraphs
    with ZipFile(BytesIO(rendered)) as package:
        body = open_body(package)
    physical = list(body.iter(WORD + "p"))
    tables = {table: index for index, table in enumerate(body.iter(WORD + "tbl"), start=1)}
    first = _first_paragraphs(blocks)
    owner = {
        physical[index]: block_id for block_id, index in first.items() if index < len(physical)
    }
    indexes = [first.get(piece.block.id, -1) for piece in passage]
    if any(not 0 <= index < min(len(physical), len(presentation)) for index in indexes):
        refuse("writing_word_scope_conflict")
    depths = _depths([presentation[index] for index in indexes])
    containers: dict[etree._Element, int] = {}
    result: list[PassageParagraph] = []
    for piece, index in zip(passage, indexes, strict=True):
        element = physical[index]
        parent = element.getparent()
        assert parent is not None
        host = next((owner[a] for a in element.iterancestors(WORD + "p") if a in owner), None)
        result.append(
            PassageParagraph(
                slice=_held(piece, element, hosted=host is not None),
                form=_form(presentation[index], depths),
                cell=_cell(element, tables),
                container=containers.setdefault(parent, len(containers)),
                host=host,
                section_break=element.find(f"{WORD}pPr/{WORD}sectPr") is not None,
            )
        )
    return tuple(result)


def model_passage(paragraphs: Sequence[PassageParagraph]) -> list[dict[str, object]]:
    """What the model reads of each paragraph; optional facts only where they hold."""
    view: list[dict[str, object]] = []
    for paragraph in paragraphs:
        piece = paragraph.slice
        item: dict[str, object] = {
            "id": paragraph.id,
            "text": piece.block.text[piece.start : piece.end],
            "editable": paragraph.editable,
        }
        if paragraph.form:
            item["form"] = paragraph.form
        if paragraph.cell:
            item["cell"] = paragraph.cell
        if paragraph.section_break:
            item["ends_section"] = True
        if piece.start > 0:
            item["text_before_kept"] = True
        if piece.end < len(piece.block.text):
            item["text_after_kept"] = True
        view.append(item)
    return view


class _Passage:
    """The passage's paragraphs by identity and reading position."""

    def __init__(self, paragraphs: Sequence[PassageParagraph]) -> None:
        self.items = list(paragraphs)
        self.position = {item.id: index for index, item in enumerate(self.items)}

    def member(self, block_id: int) -> int:
        """Position of a range boundary; a text box's paragraph counts as its host."""
        position = self.position.get(block_id)
        if position is None:
            refuse(_REFUSAL, 422)
        host = self.items[position].host
        if host is None:
            return position
        if host not in self.position:
            # The text box's paragraph is in the passage, the paragraph holding it is not.
            refuse(_REFUSAL, 422)
        return self.position[host]

    def members(self, start: int, end: int) -> list[PassageParagraph]:
        """The range's own paragraphs (a text box's paragraphs travel with their host)."""
        return [item for item in self.items[start : end + 1] if item.host is None]


def normalize_edits(
    paragraphs: Sequence[PassageParagraph], edits: Sequence[ModelEdit]
) -> tuple[WordRangeEdit, ...]:
    """Turn the model's edits into edits the passage can take, repairing what is mechanical.

    Args:
        paragraphs: The passage, as :func:`describe_passage` read it.
        edits: The model's range edits.

    Returns:
        Disjoint edits in reading order, each within one container, unchanged ones dropped.

    Raises:
        BaseAPIException: 422 ``writing_word_edit_invalid`` when an edit leaves the passage,
            two edits overlap, or paragraphs of different containers are mixed in an order the
            passage cannot hold.
    """
    passage = _Passage(paragraphs)
    ranges: list[tuple[int, int, list[tuple[str | None, int]]]] = []
    for edit in edits:
        start, end = sorted((passage.member(edit.first), passage.member(edit.last)))
        planned = [(_clean(item.text), item.like) for item in edit.paragraphs]
        ranges.extend(_by_container(passage, start, end, planned))
    result: list[WordRangeEdit] = []
    for start, end, planned in _merged(passage, ranges):
        if len(planned) > WRITING_WORD_MAX_BLOCKS:
            # More paragraphs than a document holds: no repair gives what was meant.
            refuse(_REFUSAL, 422)
        members = passage.members(start, end)
        repaired = _repair(members, planned)
        if _unchanged(members, repaired):
            continue
        result.append(
            WordRangeEdit(
                first=passage.items[start].id,
                last=passage.items[end].id,
                paragraphs=tuple(
                    WordParagraphPlan(text=text, like=like) for text, like in repaired
                ),
            )
        )
    return tuple(result)


def _merged(
    passage: _Passage, ranges: list[tuple[int, int, list[tuple[str | None, int]]]]
) -> list[tuple[int, int, list[tuple[str | None, int]]]]:
    """Ranges in reading order, adjacent ones of one container joined, overlaps refused."""
    merged: list[tuple[int, int, list[tuple[str | None, int]]]] = []
    for start, end, planned in sorted(ranges, key=lambda item: item[0]):
        if merged and start <= merged[-1][1]:
            refuse(_REFUSAL, 422)
        previous = merged[-1] if merged else None
        if (
            previous is not None
            and start == previous[1] + 1
            and passage.items[start].container == passage.items[previous[1]].container
        ):
            merged[-1] = (previous[0], end, previous[2] + planned)
        else:
            merged.append((start, end, planned))
    return merged


def _clean(text: str | None) -> str | None:
    if text is None:
        return None
    return _INVALID_XML.sub("", text.replace("\r\n", "\n").replace("\r", "\n"))


def _by_container(
    passage: _Passage, start: int, end: int, planned: list[tuple[str | None, int]]
) -> list[tuple[int, int, list[tuple[str | None, int]]]]:
    """Split a range that crosses containers, each proposed paragraph going where its form is."""
    members = passage.members(start, end)
    segments: list[tuple[int, int]] = []
    for item in members:
        position = passage.position[item.id]
        if segments and passage.items[segments[-1][1]].container == item.container:
            segments[-1] = (segments[-1][0], position)
        else:
            segments.append((position, position))
    if len(segments) <= 1:
        return [(start, end, planned)]
    containers = [passage.items[segment[0]].container for segment in segments]
    shares: list[list[tuple[str | None, int]]] = [[] for _ in segments]
    current = 0
    for text, like in planned:
        form = passage.position.get(like)
        container = passage.items[form].container if form is not None else None
        if container in containers[current:]:
            current = containers.index(container, current)
        elif container in containers:
            refuse(_REFUSAL, 422)
        shares[current].append((text, like))
    return [
        (segment[0], segment[1], share) for segment, share in zip(segments, shares, strict=True)
    ]


def _repair(
    members: list[PassageParagraph], planned: list[tuple[str | None, int]]
) -> list[tuple[str | None, int]]:
    """Hold an edit to its range: forms within it, protected paragraphs and section breaks kept."""
    order = {member.id: index for index, member in enumerate(members)}
    locked = {member.id for member in members if not member.editable}
    fallback = next((member.id for member in members if member.editable), members[0].id)
    repaired, kept = _held_plan(planned, order, locked, fallback)
    formed = {like for _, like in repaired}
    for member in members:
        missing: tuple[str | None, int] | None = None
        if not member.editable and member.id not in kept:
            missing = (None, member.id)
        elif member.section_break and member.id not in formed:
            missing = ("", member.id)
        if missing is not None:
            repaired.insert(_place(repaired, order, order[member.id]), missing)
    _order_locked(repaired, locked, order)
    return _room_after_section(members, repaired)


def _held_plan(
    planned: list[tuple[str | None, int]], order: dict[int, int], locked: set[int], fallback: int
) -> tuple[list[tuple[str | None, int]], set[int]]:
    """The proposed paragraphs with their forms inside the range, and the paragraphs kept."""
    repaired: list[tuple[str | None, int]] = []
    kept: set[int] = set()
    for text, like in planned:
        if text is None:
            if like in order and like not in kept:
                kept.add(like)
                repaired.append((None, like))
            continue
        if like in locked and like not in kept:
            # A protected paragraph is never rewritten: it is kept, and the words follow it.
            kept.add(like)
            repaired.append((None, like))
        repaired.append((text, like if like in order else fallback))
    return repaired, kept


def _place(repaired: list[tuple[str | None, int]], order: dict[int, int], position: int) -> int:
    """Index after the last proposed paragraph whose form comes from before ``position``."""
    index = 0
    for current, (_, like) in enumerate(repaired):
        if order.get(like, -1) < position:
            index = current + 1
    return index


def _order_locked(
    repaired: list[tuple[str | None, int]], locked: set[int], order: dict[int, int]
) -> None:
    """Protected paragraphs keep their reading order among themselves."""
    slots = [
        index for index, (text, like) in enumerate(repaired) if text is None and like in locked
    ]
    ordered = sorted((repaired[index][1] for index in slots), key=order.__getitem__)
    for index, identity in zip(slots, ordered, strict=True):
        repaired[index] = (None, identity)


def _room_after_section(
    members: list[PassageParagraph], repaired: list[tuple[str | None, int]]
) -> list[tuple[str | None, int]]:
    """A section break the range does not end keeps a paragraph after it to end the range."""
    breaks = {member.id for member in members if member.section_break}
    if repaired and repaired[-1][1] in breaks and repaired[-1][1] != members[-1].id:
        repaired.append(("", members[-1].id))
    return repaired


def _unchanged(members: list[PassageParagraph], repaired: list[tuple[str | None, int]]) -> bool:
    """Whether an edit keeps every paragraph of its range, in place, as it was."""
    if len(members) != len(repaired):
        return False
    for member, (text, like) in zip(members, repaired, strict=True):
        piece = member.slice
        selected = piece.block.text[piece.start : piece.end]
        if like != member.id or text not in (None, selected):
            return False
    return True
