"""A LIA proposal on a Word document, written as the document itself in Word revision markup.

Each edit replaces a range of sibling paragraphs (the body, or one table cell) with the paragraphs
LIA proposes. The range is read as words and paragraph marks. Marks are aligned first. A held
paragraph (protected, or carrying another author's pending revision) always closes with its own
mark, untouched; a section break stays on its paragraph; a paragraph is paired with the proposed
paragraph that takes its form; and the range's last mark is kept wherever the range ends its
container, so that no text merges past a container's end. Words are then compared between two
kept marks. The result is cut into paragraphs at marks: a kept mark keeps its paragraph's
properties (another form is a tracked ``w:pPrChange``), a deleted mark joins its paragraph to the
next, an inserted mark takes the form of the paragraph named by ``like``. Equal and deleted words
keep their runs' own elements, inserted words take a neighbouring run's formatting.

Accepting exactly the ids this writes gives the proposal; rejecting them gives the document read.
"""

from __future__ import annotations

import re
from collections.abc import Iterator, Sequence
from copy import copy, deepcopy
from dataclasses import dataclass, replace
from difflib import SequenceMatcher
from io import BytesIO
from typing import Literal
from zipfile import ZipFile, ZipInfo

from lxml import etree

from src.core.constants import (
    WRITING_REVISION_DIFF_MAX_PAIRS,
    WRITING_REVISION_DIFF_MIN_SIMILARITY,
)
from src.domains.writing.errors import refuse
from src.domains.writing.review_schemas import WordRangeEdit
from src.domains.writing.review_scope import PassageSlice
from src.domains.writing.schemas import WordBlock
from src.domains.writing.word_package import MAIN, WORD, open_body, read_xml
from src.domains.writing.word_paragraphs import paragraph_count
from src.domains.writing.word_revisions import (
    RevisionWriter,
    carries_revision,
    form_of,
    resolve_revisions,
    same_form,
    sibling_paragraph,
)
from src.domains.writing.word_runs import read_text, slice_run, with_text

_PARAGRAPH = WORD + "p"
_RUN = WORD + "r"
_PROPERTIES = WORD + "pPr"
# A word carries the spaces after it: a lone space never matches as « equal » between two
# rewrites, which would cut the redline into one deletion and one insertion per word.
_TOKENS = re.compile(r"\w+\s*|[^\w\s]\s*|\s+")
_REFUSAL = "writing_word_edit_invalid"
# Parts beside the body whose revisions, comments and bookmarks share its id space.
_ANNOTATED_PARTS = re.compile(r"word/(?:header\d*|footer\d*|footnotes|endnotes|comments)\.xml")
# Run properties that record somebody's revision: never copied into LIA's own words.
_RUN_REVISIONS = frozenset(WORD + tag for tag in ("rPrChange", "ins", "del"))


@dataclass(frozen=True)
class WordRevisionPackage:
    """The proposal as Word shows it: the document with the proposal's revisions."""

    revision: bytes
    issued: frozenset[str]


@dataclass(frozen=True)
class WordProposalPackages(WordRevisionPackage):
    """The proposal as Word shows it (revisions) and as accepting it writes it (final)."""

    final: bytes


@dataclass(frozen=True)
class _Original:
    """One paragraph of an edited range, as the document holds it before the proposal.

    ``held`` paragraphs (protected, or carrying another author's pending revision) close with
    their own mark and keep their content whole; ``revised`` ones carry such a revision.
    """

    element: etree._Element
    block: int
    key: object
    text: str
    held: bool
    revised: bool
    section_break: bool
    runs: tuple[tuple[etree._Element, int, int], ...]


@dataclass(frozen=True)
class _Target:
    """One proposed paragraph: its words, the paragraph whose form it takes, what it keeps whole."""

    content: str
    like: int
    keeps: int | None = None


@dataclass(frozen=True)
class _Piece:
    """A stretch of one output paragraph's content, in writing order."""

    op: Literal["equal", "delete", "insert", "atom"]
    original: int = -1
    start: int = 0
    end: int = 0
    text: str = ""


@dataclass(frozen=True)
class _Close:
    """How one output paragraph ends: its mark is kept, deleted or inserted."""

    kind: Literal["kept", "deleted", "inserted"]
    original: int = -1
    target: int = -1


@dataclass(frozen=True)
class _Slice:
    """A run's characters ``start:end`` (run offsets) written one way, or inserted words."""

    op: str
    run: etree._Element | None
    start: int = 0
    end: int = 0
    text: str = ""


_Item = _Piece | _Close
_Token = tuple[object, _Item]


def _words(text: str) -> list[tuple[int, int]]:
    return [(match.start(), match.end()) for match in _TOKENS.finditer(text)]


def _runs(paragraph: etree._Element) -> tuple[tuple[etree._Element, int, int], ...]:
    spans: list[tuple[etree._Element, int, int]] = []
    offset = 0
    for run in paragraph.findall(_RUN):
        size = len(read_text(run))
        spans.append((run, offset, offset + size))
        offset += size
    return tuple(spans)


def _plain(run: etree._Element | None) -> etree._Element | None:
    """A run's formatting for new words: no revision record of anybody travels with it."""
    if run is None:
        return None
    template = deepcopy(run)
    props = template.find(WORD + "rPr")
    if props is not None:
        for record in [child for child in props if child.tag in _RUN_REVISIONS]:
            props.remove(record)
    return template


def _dominant_run(paragraph: etree._Element) -> etree._Element | None:
    """The paragraph's own longest run; a hyperlink's or a text box's run is not its formatting."""
    runs = paragraph.findall(_RUN)
    return max(runs, key=lambda run: len(read_text(run))) if runs else None


def _compare(left: list[_Token], right: list[_Token]) -> Iterator[_Item]:
    """Compare two token lists; held paragraphs (atoms) are matched before anything else."""
    left_atoms = [value for value, _ in left if _is_atom(value)]
    if left_atoms != [value for value, _ in right if _is_atom(value)]:
        refuse(_REFUSAL, 422)
    left_start = right_start = 0
    for atom in [*left_atoms, None]:
        left_end = next((k for k in range(left_start, len(left)) if left[k][0] == atom), len(left))
        right_end = next(
            (k for k in range(right_start, len(right)) if right[k][0] == atom), len(right)
        )
        yield from _diff(left[left_start:left_end], right[right_start:right_end])
        if atom is not None:
            yield left[left_end][1]
        left_start, right_start = left_end + 1, right_end + 1


def _is_atom(value: object) -> bool:
    return isinstance(value, tuple) and value[0] == "atom"


def _diff(left: list[_Token], right: list[_Token]) -> Iterator[_Item]:
    """Word-level redline of one stretch, or one deletion and one insertion for a rewrite."""
    before, after = [v for v, _ in left], [v for v, _ in right]
    matcher = SequenceMatcher(None, before, after, autojunk=False)
    if _rewritten(matcher, len(before), len(after)):
        yield from (item for _, item in left)
        yield from (item for _, item in right)
        return
    for tag, i1, i2, j1, j2 in matcher.get_opcodes():
        if tag == "equal":
            for _, item in left[i1:i2]:
                yield replace(item, op="equal") if isinstance(item, _Piece) else item
            continue
        yield from (item for _, item in left[i1:i2])
        yield from (item for _, item in right[j1:j2])


def _rewritten(matcher: SequenceMatcher[object], before: int, after: int) -> bool:
    """Whether a stretch is rewritten rather than edited: too long to compare word by word,
    or too different for a word-by-word redline to read as anything but noise."""
    if not before or not after:
        return False
    return (
        before * after > WRITING_REVISION_DIFF_MAX_PAIRS
        or matcher.quick_ratio() < WRITING_REVISION_DIFF_MIN_SIMILARITY
    )


class _Range:
    """One edit: its paragraphs as read, the paragraphs proposed, and the markup between them."""

    def __init__(
        self,
        originals: list[_Original],
        targets: list[_Target],
        forms: dict[int, etree._Element],
        writer: RevisionWriter,
        *,
        closes: bool,
    ) -> None:
        self.originals = originals
        self.targets = targets
        self.forms = forms
        self.writer = writer
        # The range ends its container: its last mark may be neither deleted nor inserted.
        self.closes = closes

    def paragraphs(self) -> list[etree._Element]:
        """Return the paragraphs, in revision markup, that replace the range's own."""
        items: list[_Item] = []
        previous = (-1, -1)
        for pair in self._pairs():
            items.extend(self._segment(previous, pair))
            items.append(_Close("kept", *pair))
            previous = pair
        items.extend(self._segment(previous, None))
        paragraphs: list[etree._Element] = []
        pieces: list[_Piece] = []
        for item in items:
            if isinstance(item, _Close):
                paragraphs.append(self._paragraph(pieces, item))
                pieces = []
            else:
                pieces.append(item)
        return paragraphs

    # -- marks ---------------------------------------------------------------------------------

    def _pairs(self) -> list[tuple[int, int]]:
        """The kept marks: mandatory anchors, the range's end, then paragraphs by their form."""
        if not self.targets:
            return []
        chain = self._chain()
        pairs: list[tuple[int, int]] = []
        previous = (-1, -1)
        for anchor in chain:
            pairs.extend(self._match(previous, anchor))
            pairs.append(anchor)
            previous = anchor
        return pairs

    def _chain(self) -> list[tuple[int, int]]:
        """Held paragraphs and section breaks where the proposal puts them, then the end."""
        chain = self._anchors()
        last, final = len(self.originals) - 1, len(self.targets) - 1
        if chain and chain[-1][0] == last:
            if chain[-1][1] != final and self.closes:
                self._enter_at_end(chain)
            return chain
        if chain and chain[-1][1] == final:
            if self.closes:
                # The container's last mark stays: its paragraph is kept, emptied.
                self.targets.append(_Target("", self.originals[last].block))
                chain.append((last, final + 1))
            return chain
        chain.append((last, final))
        return chain

    def _enter_at_end(self, chain: list[tuple[int, int]]) -> None:
        """Paragraphs proposed after a held last paragraph of a container, recorded as Word does.

        Word records « Enter » at the end: the held content closes with an inserted mark in its
        own form, and its original mark ends the last proposed paragraph. A mark carrying
        another author's revision cannot travel so: such an edit is refused.
        """
        last = len(self.originals) - 1
        original = self.originals[last]
        if original.revised or original.section_break:
            refuse(_REFUSAL, 422)
        chain[-1] = (last, len(self.targets) - 1)

    def _anchors(self) -> list[tuple[int, int]]:
        """Each held paragraph with the target keeping it, each section break with the first
        later target of its form, in reading order on both sides.

        Raises:
            BaseAPIException: 422 when one would be lost, or moved across another: a held
                paragraph's content stays where it is, so the edit is not one the range holds.
        """
        chain: list[tuple[int, int]] = []
        for index, original in enumerate(self.originals):
            if not (original.held or original.section_break):
                continue
            after = chain[-1][1] if chain else -1
            target = next(
                (
                    j
                    for j in range(after + 1, len(self.targets))
                    if self.targets[j].keeps == index
                    or (
                        not original.held
                        and self.targets[j].keeps is None
                        and self.targets[j].like == original.block
                    )
                ),
                None,
            )
            if target is None:
                refuse(_REFUSAL, 422)
            chain.append((index, target))
        return chain

    def _key(self, target: int) -> object:
        keeps = self.targets[target].keeps
        return self.originals[keeps].key if keeps is not None else self.targets[target].like

    def _match(self, after: tuple[int, int], before: tuple[int, int]) -> list[tuple[int, int]]:
        originals = range(after[0] + 1, before[0])
        # A held paragraph's content stays where it is: what lies before it in the document
        # pairs only with what the proposal puts before it.
        end = next((j for j in range(after[1] + 1, before[1]) if self._holds(j)), before[1])
        targets = range(after[1] + 1, end)
        left = [self.originals[i].key for i in originals]
        right = [self._key(j) for j in targets]
        pairs: list[tuple[int, int]] = []
        for tag, i1, i2, j1, j2 in SequenceMatcher(None, left, right, autojunk=False).get_opcodes():
            if tag in ("equal", "replace"):
                pairs.extend(
                    (originals[i], targets[j])
                    for i, j in zip(range(i1, i2), range(j1, j2), strict=False)
                    # A held paragraph closes with its own mark only, never another's.
                    if not self._holds(targets[j])
                )
        return pairs

    def _holds(self, target: int) -> bool:
        keeps = self.targets[target].keeps
        return keeps is not None and self.originals[keeps].held

    # -- words ---------------------------------------------------------------------------------

    def _segment(self, after: tuple[int, int], pair: tuple[int, int] | None) -> Iterator[_Item]:
        """Compare what lies between two kept marks; the marks in between are deleted or inserted."""
        last_original = len(self.originals) - 1 if pair is None else pair[0]
        last_target = len(self.targets) - 1 if pair is None else pair[1]
        left: list[_Token] = []
        for index in range(after[0] + 1, last_original + 1):
            left.extend(self._original_tokens(index, closed=pair is None or index < pair[0]))
        right: list[_Token] = []
        for index in range(after[1] + 1, last_target + 1):
            right.extend(self._target_tokens(index, closed=pair is None or index < pair[1]))
        yield from _compare(left, right)

    def _original_tokens(self, index: int, *, closed: bool) -> list[_Token]:
        original = self.originals[index]
        tokens: list[_Token]
        if original.held:
            tokens = [(("atom", index), _Piece("atom", index))]
        else:
            tokens = [
                (("word", original.text[start:end]), _Piece("delete", index, start, end))
                for start, end in _words(original.text)
            ]
        if closed:
            tokens.append((("mark", "original", index), _Close("deleted", original=index)))
        return tokens

    def _target_tokens(self, index: int, *, closed: bool) -> list[_Token]:
        target = self.targets[index]
        tokens: list[_Token]
        if target.keeps is not None and self.originals[target.keeps].held:
            tokens = [(("atom", target.keeps), _Piece("atom", target.keeps))]
        else:
            text = target.content
            tokens = [
                (("word", text[start:end]), _Piece("insert", text=text[start:end]))
                for start, end in _words(text)
            ]
        if closed:
            tokens.append((("mark", "target", index), _Close("inserted", target=index)))
        return tokens

    # -- output --------------------------------------------------------------------------------

    def _paragraph(self, pieces: list[_Piece], close: _Close) -> etree._Element:
        paragraph = etree.Element(_PARAGRAPH)
        if close.kind == "inserted":
            source = self.forms[self.targets[close.target].like]
            paragraph.append(form_of(source))
            self.writer.mark_paragraph(paragraph, "ins")
        else:
            original = self.originals[close.original]
            source = original.element
            for name, value in source.attrib.items():
                paragraph.set(name, value)
            props = source.find(_PROPERTIES)
            if props is not None:
                paragraph.append(deepcopy(props))
            if close.kind == "deleted":
                if original.held or original.section_break:
                    # Anchors keep them; a deleted one would be an edit that lost them.
                    refuse(_REFUSAL, 422)
                self.writer.mark_paragraph(paragraph, "del")
            else:
                self._take_form(paragraph, original, close.target)
        paragraph.extend(self._content(pieces, source))
        return paragraph

    def _take_form(self, paragraph: etree._Element, original: _Original, target: int) -> None:
        """A kept mark takes the form of the proposed paragraph it ends, as a tracked change."""
        keeps = self.targets[target].keeps
        block = self.originals[keeps].block if keeps is not None else self.targets[target].like
        if block == original.block or original.revised:
            return
        wanted = form_of(self.forms[block])
        if not same_form(original.element.find(_PROPERTIES), wanted):
            self.writer.change_form(paragraph, wanted)

    def _content(self, pieces: list[_Piece], form_source: etree._Element) -> list[etree._Element]:
        output: list[etree._Element] = []
        pending: list[etree._Element] = []
        pending_op = ""
        for op, element in self._fragments(pieces, form_source):
            if pending and op != pending_op:
                output.append(self.writer.wrap("del" if pending_op == "delete" else "ins", pending))
                pending = []
            if op in ("delete", "insert"):
                pending.append(element)
                pending_op = op
            else:
                output.append(element)
                pending_op = ""
        if pending:
            output.append(self.writer.wrap("del" if pending_op == "delete" else "ins", pending))
        return output

    def _fragments(
        self, pieces: list[_Piece], form_source: etree._Element
    ) -> Iterator[tuple[str, etree._Element]]:
        slices = _coalesce(slice_ for piece in pieces for slice_ in self._slices(piece))
        fallback = _dominant_run(form_source)
        for index, item in enumerate(slices):
            if item.op == "atom":
                assert item.run is not None
                yield "atom", item.run
            elif item.op == "insert":
                yield "insert", with_text(_plain(_template(slices, index, fallback)), item.text)
            else:
                assert item.run is not None
                yield item.op, slice_run(
                    item.run, item.start, item.end, deleted=item.op == "delete"
                )

    def _slices(self, piece: _Piece) -> Iterator[_Slice]:
        if piece.op == "insert":
            yield _Slice("insert", None, text=piece.text)
            return
        original = self.originals[piece.original]
        if piece.op == "atom":
            for child in original.element:
                if child.tag != _PROPERTIES:
                    yield _Slice("atom", deepcopy(child))
            return
        for run, start, end in original.runs:
            left, right = max(start, piece.start), min(end, piece.end)
            if left < right:
                yield _Slice(piece.op, run, left - start, right - start)


def _coalesce(slices: Iterator[_Slice]) -> list[_Slice]:
    """Join neighbouring slices written the same way from the same run."""
    joined: list[_Slice] = []
    for item in slices:
        if joined and item.op != "atom":
            last = joined[-1]
            if last.op == item.op and last.run is item.run:
                if item.op == "insert":
                    joined[-1] = replace(last, text=last.text + item.text)
                    continue
                if last.end == item.start:
                    joined[-1] = replace(last, end=item.end)
                    continue
        joined.append(item)
    return joined


def _template(
    slices: list[_Slice], index: int, fallback: etree._Element | None
) -> etree._Element | None:
    """Inserted words take the formatting of the nearest original words of their paragraph."""
    for position in [*range(index - 1, -1, -1), *range(index + 1, len(slices))]:
        item = slices[position]
        if item.op in ("equal", "delete") and item.run is not None:
            return item.run
    return fallback


class _Document:
    """The rendered document's paragraphs, by the projection's block identities."""

    def __init__(
        self, body: etree._Element, blocks: Sequence[WordBlock], passage: Sequence[PassageSlice]
    ) -> None:
        paragraphs = list(body.iter(_PARAGRAPH))
        self.blocks = {block.id: block for block in blocks}
        self.parts: dict[int, list[etree._Element]] = {}
        self.where: dict[etree._Element, tuple[int, int, int]] = {}
        position = 0
        for block in blocks:
            count = paragraph_count(block)
            self.parts[block.id] = paragraphs[position : position + count]
            for part, element in enumerate(self.parts[block.id]):
                self.where[element] = (block.id, part, count)
            position += count
        if position != len(paragraphs):
            refuse("writing_word_scope_conflict")
        self.slices = {piece.block.id: piece for piece in passage}
        self.first = passage[0].block.id if passage else -1
        self.last = passage[-1].block.id if passage else -1
        self.forms = {block_id: parts[0] for block_id, parts in self.parts.items() if parts}

    def apply(self, edit: WordRangeEdit, writer: RevisionWriter) -> None:
        """Replace one edit's paragraphs with the same range in revision markup."""
        members = self._members(edit)
        originals = [self._original(element) for element in members]
        targets = self._targets(edit, originals)
        closes = sibling_paragraph(members[-1], forward=True) is None
        if not targets and closes:
            previous = sibling_paragraph(members[0], forward=False)
            lender = self._original(previous) if previous in self.where else None
            if lender is not None and not (lender.held or lender.section_break):
                # A container's last mark cannot go: the paragraph before the range keeps its
                # words and lends its form to that mark, as Word records it.
                assert previous is not None
                members.insert(0, previous)
                originals.insert(0, lender)
                targets = [_Target(lender.text, lender.block, keeps=0)]
            else:
                # Nothing to lend it: the last paragraph stays, emptied.
                targets = [_Target("", originals[-1].block)]
        for paragraph in _Range(originals, targets, self.forms, writer, closes=closes).paragraphs():
            members[0].addprevious(paragraph)
        container = members[0].getparent()
        assert container is not None
        for element in members:
            container.remove(element)

    def _members(self, edit: WordRangeEdit) -> list[etree._Element]:
        """The range's paragraphs: siblings in one container, with nothing else between them."""
        elements = [
            element
            for block_id in range(edit.first, edit.last + 1)
            for element in self.parts.get(block_id, ())
        ]
        if not elements:
            refuse("writing_word_scope_conflict")
        container = elements[0].getparent()
        members: list[etree._Element] = []
        for element in elements:
            if element.getparent() is container:
                members.append(element)
            elif not any(ancestor in members for ancestor in element.iterancestors()):
                # Normalization splits ranges by container: one that crosses is not ours.
                refuse(_REFUSAL, 422)
        for previous, current in zip(members, members[1:], strict=False):
            if previous.getnext() is not current:
                refuse(_REFUSAL, 422)
        return members

    def _original(self, element: etree._Element) -> _Original:
        block_id, part, count = self.where[element]
        block = self.blocks[block_id]
        text = read_text(element)
        if count == 1 and block.editable and text != block.text:
            refuse("writing_word_scope_conflict")
        revised = carries_revision(element)
        held = not block.editable or revised
        return _Original(
            element=element,
            block=block_id,
            key=block_id if part == count - 1 else ("part", block_id, part),
            text=text,
            held=held,
            revised=revised,
            section_break=element.find(f"{_PROPERTIES}/{WORD}sectPr") is not None,
            runs=() if held else _runs(element),
        )

    def _targets(self, edit: WordRangeEdit, originals: list[_Original]) -> list[_Target]:
        parts: dict[int, list[int]] = {}
        for index, original in enumerate(originals):
            parts.setdefault(original.block, []).append(index)
        targets: list[_Target] = []
        for planned in edit.paragraphs:
            if planned.text is not None:
                targets.append(_Target(planned.text, planned.like))
                continue
            selected = self._selected_part(planned.like)
            if selected is not None:
                targets.append(_Target(selected, planned.like))
            else:
                targets.extend(
                    _Target(originals[index].text, planned.like, keeps=index)
                    for index in parts.get(planned.like, ())
                )
        return self._with_edges(targets, originals)

    def _selected_part(self, block_id: int) -> str | None:
        """The selected words of a paragraph the selection cuts: what keeping it keeps."""
        piece = self.slices.get(block_id)
        if piece is None or not piece.block.editable or not self._cut(piece):
            return None
        return piece.block.text[piece.start : piece.end]

    def _cut(self, piece: PassageSlice) -> bool:
        cut = piece.start > 0 or piece.end < len(piece.block.text)
        if cut and paragraph_count(self.blocks[piece.block.id]) > 1:
            refuse("writing_word_scope_conflict")
        return cut

    def _with_edges(self, targets: list[_Target], originals: list[_Original]) -> list[_Target]:
        """Join the words before and after a selection to the first and last proposed paragraph."""
        head = self._edge(originals[0], before=True)
        tail = self._edge(originals[-1], before=False)
        if (head or tail) and not targets:
            targets = [_Target("", originals[0].block)]
        if head:
            if targets[0].keeps is not None:
                targets.insert(0, _Target("", originals[0].block))
            targets[0] = replace(targets[0], content=head + targets[0].content)
        if tail:
            if targets[-1].keeps is not None:
                targets.append(_Target("", originals[-1].block))
            targets[-1] = replace(targets[-1], content=targets[-1].content + tail)
        return targets

    def _edge(self, original: _Original, *, before: bool) -> str:
        boundary = self.first if before else self.last
        piece = self.slices.get(original.block)
        if original.block != boundary or piece is None or original.held:
            return ""
        if not self._cut(piece):
            return ""
        return original.text[: piece.start] if before else original.text[piece.end :]


def _other_parts(package: ZipFile) -> list[etree._Element]:
    """The other parts holding annotation ids, which a revision id must stay above."""
    return [
        read_xml(package, info.filename)
        for info in package.infolist()
        if _ANNOTATED_PARTS.fullmatch(info.filename)
    ]


def _repack(entries: Sequence[tuple[ZipInfo, bytes]], main: bytes) -> bytes:
    """Write the package again with another main part; writing a ZipInfo changes it, so copy."""
    output = BytesIO()
    with ZipFile(output, "w") as target:
        for info, data in entries:
            target.writestr(copy(info), main if info.filename == MAIN else data)
    return output.getvalue()


def _write(
    rendered: bytes,
    blocks: Sequence[WordBlock],
    passage: Sequence[PassageSlice],
    edits: Sequence[WordRangeEdit],
    *,
    author: str,
    date: str,
) -> tuple[etree._Element, list[tuple[ZipInfo, bytes]], RevisionWriter]:
    """Write the edits into the rendered body as revisions; the package's parts beside it."""
    with ZipFile(BytesIO(rendered)) as package:
        body = open_body(package)
        others = _other_parts(package)
        entries = [(copy(info), package.read(info)) for info in package.infolist()]
    writer = RevisionWriter(body, author=author, date=date, others=others)
    document = _Document(body, blocks, passage)
    # Later ranges first: the paragraph before a range is still the one the document read.
    for edit in sorted(edits, key=lambda item: item.first, reverse=True):
        document.apply(edit, writer)
    return body, entries, writer


def _serialized(body: etree._Element) -> bytes:
    data: bytes = etree.tostring(body.getroottree(), encoding="UTF-8", xml_declaration=True)
    return data


def build_word_revision(
    rendered: bytes,
    blocks: Sequence[WordBlock],
    passage: Sequence[PassageSlice],
    edits: Sequence[WordRangeEdit],
    *,
    author: str,
    date: str,
) -> WordRevisionPackage:
    """Write a proposal into the document as Word revisions, as the reader shows it.

    Raises:
        BaseAPIException: As :func:`build_word_proposal`.
    """
    body, entries, writer = _write(rendered, blocks, passage, edits, author=author, date=date)
    return WordRevisionPackage(revision=_repack(entries, _serialized(body)), issued=writer.issued)


def build_word_proposal(
    rendered: bytes,
    blocks: Sequence[WordBlock],
    passage: Sequence[PassageSlice],
    edits: Sequence[WordRangeEdit],
    *,
    author: str,
    date: str,
) -> WordProposalPackages:
    """Write a proposal into the document as Word revisions, and the document it proposes.

    Args:
        rendered: The current revision's package, as the editor shows it.
        blocks: Its paragraphs, editable as every rule (parser, protected phrases) says.
        passage: The authorized passage, paragraph by paragraph.
        edits: The normalized edits, disjoint.
        author: Name written on every revision.
        date: ISO 8601 instant written on every revision.

    Returns:
        The package with the proposal's revisions, the package once they are accepted, and the
        revision ids issued.

    Raises:
        BaseAPIException: 409 ``writing_word_scope_conflict`` when the document is not the one
            the edits were made on; 422 ``writing_word_edit_invalid`` when an edit would lose a
            held paragraph or a section break, or crosses what normalization keeps apart.
    """
    body, entries, writer = _write(rendered, blocks, passage, edits, author=author, date=date)
    revision = _repack(entries, _serialized(body))
    resolve_revisions(body, writer.issued, accept=True)
    return WordProposalPackages(
        revision=revision, final=_repack(entries, _serialized(body)), issued=writer.issued
    )
