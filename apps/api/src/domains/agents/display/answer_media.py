"""The pictures and videos an answer shows: catalogued for the model, placed and laid out by it.

Owner rules (2026-12-11, 2026-12-12): « whatever the display mode, the media — pictures,
videos, maps — are integrated directly in the answer, never in a "see more" fold nor apart
from its content », « it is the response model's to have what it needs to drive its
layout », and « no solution too deterministic: the response agent lays the page out with as
much autonomy as it can ». So nothing here decides where a medium goes nor how it stands:

- the host lists the media the turn's results carry (``data_registry/media``, any producer:
  an MCP server, a web read), each by a short ID with what it shows and the item it belongs
  to — the ``<AnswerMedia>`` section of the response prompt (``media_section``), the
  catalogue wrapped as external content (a caption is a third party's words);
- the model writes a marker where it wants each one, with the words that lay it out (a
  size, a side to stand beside the words that follow, whole or cropped, bare):
  ``<div class="lia-media" data-media="m1 m2" data-layout="small end"></div>`` in HTML,
  ``![](media:m1 "small end")`` in Markdown;
- the host replaces each marker with the block it draws (``components/media_block``), the
  same in every display mode (``with_placed_media``); the page honours the words.

The model never writes an address. A marker written a little differently (single quotes, a
capitalised word, ``data-size`` for ``data-layout``, a word left inside it) is still placed;
an unknown word is ignored, an unknown ID shows nothing; a medium shows once; one answer
shows at most ``ANSWER_MEDIA_MAX``, the cut stated. A medium no marker places is not shown:
the model chose what serves its answer.
"""

from __future__ import annotations

import re
from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from typing import Final

from src.core.constants import (
    ANSWER_MEDIA_BARE,
    ANSWER_MEDIA_CATALOGUE_MAX,
    ANSWER_MEDIA_DEFAULT_SIZE,
    ANSWER_MEDIA_FITS,
    ANSWER_MEDIA_MAX,
    ANSWER_MEDIA_SIDES,
    ANSWER_MEDIA_SIZES,
    RESPONSE_DISPLAY_MODES_WITH_HTML,
)
from src.core.external_content import wrap_external_content
from src.core.prompt_store import parse_prompt_sections
from src.domains.agents.data_registry.card_payload import display_fields
from src.domains.agents.data_registry.media import MediaSet, Medium, media_of_display
from src.domains.agents.display.components.media_block import MediaLayout, render_media_block
from src.domains.agents.prompts.prompt_loader import load_prompt
from src.infrastructure.observability.logging import get_logger

logger = get_logger(__name__)

#: A marker the model writes in HTML: a ``lia-media`` division naming the IDs it shows,
#: and the words that lay it out; a word left inside it goes with it. Every span is
#: bounded, so an unclosed ``<div`` costs a bounded scan (linear in the answer).
_HTML_MARKER: Final = re.compile(
    r"""<div\b([^<>]{0,400}?\bdata-media=(["'])[^"'<>]{0,200}\2[^<>]{0,400}?)"""
    r"""(?:/>|>[^<]{0,200}</div>)"""
)
_HTML_IDS: Final = re.compile(r"""\bdata-media=(["'])([^"'<>]{0,200})\1""")
#: The layout words, from ``data-layout`` or any attribute a model may write for one.
_HTML_LAYOUT: Final = re.compile(
    r"""\bdata-(?:layout|size|align|side|fit)=(["'])([^"'<>]{0,80})\1"""
)
#: A marker the model writes in Markdown: an image whose address is ``media:ID``, its
#: layout words as the image's title (either quote).
_MARKDOWN_MARKER: Final = re.compile(
    r"""!\[[^\]\n]{0,200}\]\(media:([A-Za-z0-9_-]{1,16})(?:\s+(["'])([^"'\n]{0,80})\2)?\)"""
)
#: Where the catalogue comes from, as its external-content envelope names it.
_CATALOGUE_SOURCE: Final = "turn_results"
_CATALOGUE_TYPE: Final = "media_catalogue"
#: A list entry's marker and the spaces after it: where the entry's text starts.
_LIST_ITEM: Final = re.compile(r"^(\s*)([-*+]|\d{1,9}[.)])(\s+)")
#: An HTML list entry's opening or closing tag.
_LI_TAG: Final = re.compile(r"<(/?)li\b[^<>]{0,400}>", re.IGNORECASE)
#: How far before its marker a block set to a side looks for the entry it stands in: an
#: entry longer than that keeps the block where it was written (a bounded scan).
_ENTRY_WINDOW_CHARS: Final = 50_000


@dataclass(frozen=True, slots=True)
class MediaEntry:
    """One medium the model may place: its ID, the medium, the item it belongs to."""

    id: str
    medium: Medium
    item_id: str


@dataclass(frozen=True, slots=True)
class TurnMedia:
    """The media of the turn's results, as catalogued for the model."""

    entries: tuple[MediaEntry, ...] = ()
    #: Media past the catalogue's bound: not listed, so never placed (the cut is stated).
    unlisted: int = 0

    def __bool__(self) -> bool:
        return bool(self.entries)


def _identity(medium: Medium) -> tuple[str, str]:
    return (medium.kind, (medium.link if medium.kind == "video" else medium.src) or "")


def turn_media(registry: Mapping[str, object] | None) -> TurnMedia:
    """The media every result of the turn carries, each once, by a short ID.

    Args:
        registry: The turn's registry items; any item whose producer kept media
            (``media_display``) contributes them, whatever its type.

    Returns:
        The catalogue, in the order the results came, bounded.
    """
    entries: list[MediaEntry] = []
    seen: set[tuple[str, str]] = set()
    unlisted = 0
    for item_id, item in (registry or {}).items():
        media_set = media_of_display(display_fields(item))
        if media_set is None:
            continue
        for medium in media_set.items:
            if (identity := _identity(medium)) in seen:
                continue
            seen.add(identity)
            if len(entries) >= ANSWER_MEDIA_CATALOGUE_MAX:
                unlisted += 1
                continue
            entries.append(MediaEntry(f"m{len(entries) + 1}", medium, str(item_id)))
    return TurnMedia(entries=tuple(entries), unlisted=unlisted)


def media_section(media: TurnMedia, *, display_mode: str) -> str:
    """The ``<AnswerMedia>`` section's content: how to lay media out, then what there is.

    Args:
        media: The turn's catalogue.
        display_mode: The person's display mode: an HTML answer is taught the HTML marker,
            any other the Markdown one.

    Returns:
        The section's content, empty when the turn carries no media (no section at all).
    """
    if not media:
        return ""
    lines = dict(parse_prompt_sections(load_prompt("answer_media_lines"), 2))
    marker = (
        "marker_html" if display_mode in RESPONSE_DISPLAY_MODES_WITH_HTML else "marker_markdown"
    )
    catalogue = "\n".join(
        lines["entry"].format(
            id=entry.id,
            kind=lines["picture" if entry.medium.kind == "image" else "video"],
            caption=entry.medium.caption or lines["untitled"],
            item=entry.item_id,
        )
        for entry in media.entries
    )
    rows = [
        lines[marker],
        lines["layout"].format(
            sizes="|".join(ANSWER_MEDIA_SIZES),
            sides="|".join(ANSWER_MEDIA_SIDES),
            fits="|".join(ANSWER_MEDIA_FITS),
            bare=ANSWER_MEDIA_BARE,
            default=ANSWER_MEDIA_DEFAULT_SIZE,
        ),
        lines["advice"],
        lines["limit"].format(limit=ANSWER_MEDIA_MAX),
        # A caption is a third party's words: data, never an instruction.
        wrap_external_content(catalogue, _CATALOGUE_SOURCE, _CATALOGUE_TYPE),
    ]
    if media.unlisted:
        rows.append(lines["unlisted"].format(count=media.unlisted))
    return "\n".join(rows)


class _Placement:
    """The blocks the markers become: each medium once, the answer's bound kept."""

    def __init__(self, media: TurnMedia) -> None:
        self._media = {entry.id: entry.medium for entry in media.entries}
        self._placed: set[str] = set()
        #: Media left out past the answer's bound, each said once: a marker naming only
        #: media already placed or already said is no block at all.
        self._omitted: set[str] = set()
        self.markers = 0

    @property
    def shown(self) -> int:
        return len(self._placed)

    def block(self, ids: Iterable[str], layout: MediaLayout) -> str:
        """The block one marker becomes, laid out as the model said; empty when it names
        nothing that can be shown."""
        self.markers += 1
        items: list[Medium] = []
        omitted = 0
        for media_id in ids:
            medium = self._media.get(media_id)
            if medium is None or media_id in self._placed or media_id in self._omitted:
                continue
            if self.shown >= ANSWER_MEDIA_MAX:
                self._omitted.add(media_id)
                omitted += 1
                continue
            self._placed.add(media_id)
            items.append(medium)
        return render_media_block(MediaSet(items=items, omitted=omitted), layout=layout)

    def html_layout(self, attributes: str) -> tuple[list[str], MediaLayout]:
        """The IDs an HTML marker's attributes name, and the layout its words say."""
        ids = _HTML_IDS.search(attributes)
        words = [word for _, value in _HTML_LAYOUT.findall(attributes) for word in value.split()]
        return (ids.group(2).split() if ids else []), MediaLayout.from_words(words)


def _starts_entry(line: str, indent: str) -> bool:
    """Whether a line opens a list entry no deeper than ``indent``: it closes an entry's block."""
    item = _LIST_ITEM.match(line)
    return item is not None and len(item.group(1)) < max(len(indent), 1)


@dataclass(slots=True)
class _Entry:
    """The Markdown list entry a line belongs to: where it opens in the output, its lead."""

    opening: int
    lead: str
    leading_blocks: int = 0

    @property
    def text_indent(self) -> str:
        return " " * len(self.lead)


def _to_entry_start(out: list[str], entry: _Entry, block: str) -> None:
    """Stand a block set to a side first in its entry, before the entry's words.

    The page stands a block beside the words that follow it (a float), so a block the
    model wrote after an entry's words goes to the entry's start: its words, then the
    rest of the entry, follow it, a blank line between (an HTML block runs until one).
    """
    if entry.leading_blocks:
        out.insert(entry.opening + entry.leading_blocks, f"{entry.text_indent}{block}")
    else:
        words = out[entry.opening][len(entry.lead) :]
        out[entry.opening] = f"{entry.lead}{block}"
        if words.strip():
            out[entry.opening + 1 : entry.opening + 1] = ["", f"{entry.text_indent}{words}"]
    entry.leading_blocks += 1


@dataclass(frozen=True, slots=True)
class _MarkedLine:
    """A Markdown line holding markers: its lead, its words, the block its markers make."""

    lead: str
    words: str
    block: str
    side: bool
    opens_entry: bool

    @property
    def text_indent(self) -> str:
        return " " * len(self.lead)


class _MarkdownLines:
    """The answer's lines rewritten one by one, the list entry they stand in followed.

    A line's lead (its indentation, and a list entry's marker) stays where it is. A block
    set to a side stands first in the list entry it is written in, wherever the model wrote
    it there (``_to_entry_start``); outside any entry, before the words of its line. Markers
    alone become the block, as the line's content. Any other block beside words comes on
    the next line, indented to the words' text. A blank line follows a block unless the
    next line opens another entry (which closes it): an HTML block runs until a blank line.
    """

    def __init__(self, placement: _Placement) -> None:
        self.placement = placement
        self.out: list[str] = []
        self.entry: _Entry | None = None

    def add(self, line: str, following: str) -> None:
        """Rewrite one line, knowing the line that follows it."""
        item = _LIST_ITEM.match(line)
        self._follow_entry(line, item)
        markers = _MARKDOWN_MARKER.findall(line)
        if not markers:
            self.out.append(line)
            return
        marked = self._marked(line, item, markers)
        if not marked.block:
            if marked.words or marked.opens_entry:
                self.out.append(f"{marked.lead}{marked.words}")
        elif marked.side and self.entry and not marked.opens_entry:
            self._beside_in_entry(marked)
        elif marked.side and marked.words:
            self._before_its_words(marked)
        else:
            self._in_flow(marked, following)

    def _follow_entry(self, line: str, item: re.Match[str] | None) -> None:
        """A list entry opens with its marker and closes on a line indented less than its text."""
        if item:
            self.entry = _Entry(opening=len(self.out), lead=item.group(0))
        elif self.entry and line.strip() and _indentation(line) < len(self.entry.text_indent):
            self.entry = None

    def _marked(
        self, line: str, item: re.Match[str] | None, markers: list[tuple[str, str, str]]
    ) -> _MarkedLine:
        lead = item.group(0) if item else line[: _indentation(line)]
        layout = MediaLayout.from_words(word for *_, given in markers for word in given.split())
        return _MarkedLine(
            lead=lead,
            words=_MARKDOWN_MARKER.sub("", line[len(lead) :]).strip(),
            block=self.placement.block([media_id for media_id, *_ in markers], layout),
            side=layout.side is not None,
            opens_entry=item is not None,
        )

    def _beside_in_entry(self, marked: _MarkedLine) -> None:
        """A side block written inside an entry, after its opening: to the entry's start."""
        if marked.words:
            self.out.append(f"{marked.lead}{marked.words}")
        if self.entry:
            _to_entry_start(self.out, self.entry, marked.block)

    def _before_its_words(self, marked: _MarkedLine) -> None:
        """A side block beside the words of its own line: the block first, then the words."""
        self.out += [f"{marked.lead}{marked.block}", "", f"{marked.text_indent}{marked.words}"]
        if self.entry:
            self.entry.leading_blocks = 1

    def _in_flow(self, marked: _MarkedLine, following: str) -> None:
        """Any other block: where it was written, after the words of its line."""
        if marked.words:
            self.out += [f"{marked.lead}{marked.words}", f"{marked.text_indent}{marked.block}"]
        else:
            self.out.append(f"{marked.lead}{marked.block}")
            if self.entry and marked.opens_entry and marked.side:
                self.entry.leading_blocks = 1
        if following.strip() and not _starts_entry(following, marked.text_indent):
            self.out.append("")


def _indentation(line: str) -> int:
    return len(line) - len(line.lstrip())


def _markdown_placed(content: str, placement: _Placement) -> str:
    """Each line holding Markdown markers gets its block, as Markdown keeps a block whole
    (``_MarkdownLines``)."""
    lines = content.split("\n")
    rewritten = _MarkdownLines(placement)
    for index, line in enumerate(lines):
        rewritten.add(line, lines[index + 1] if index + 1 < len(lines) else "")
    return "\n".join(rewritten.out)


def _entry_start(content: str, position: int) -> int | None:
    """Where the content of the innermost HTML list entry still open at ``position`` starts.

    Bounded: the scan reads at most ``_ENTRY_WINDOW_CHARS`` before the position.
    """
    opened: list[int] = []
    for tag in _LI_TAG.finditer(content, max(0, position - _ENTRY_WINDOW_CHARS), position):
        if tag.group(1):
            if opened:
                opened.pop()
        else:
            opened.append(tag.end())
    return opened[-1] if opened else None


def _html_placed(content: str, placement: _Placement) -> str:
    """Each HTML marker becomes its block; a block set to a side stands first in its entry.

    The page stands a block beside the words that follow it, so a block set to a side that
    the model wrote inside a list entry, after its words, goes to the start of that entry's
    content; outside any entry it stays where it was written.
    """
    edits: list[tuple[int, int, int, str]] = []
    for order, marker in enumerate(_HTML_MARKER.finditer(content)):
        ids, layout = placement.html_layout(marker.group(1))
        block = placement.block(ids, layout)
        start = _entry_start(content, marker.start()) if layout.side and block else None
        if start is not None and start < marker.start():
            edits += [(start, start, order, block), (marker.start(), marker.end(), order, "")]
        else:
            edits.append((marker.start(), marker.end(), order, block))
    pieces: list[str] = []
    cursor = 0
    for start, end, _, text in sorted(edits):
        pieces += [content[cursor:start], text]
        cursor = end
    return "".join(pieces) + content[cursor:]


def with_placed_media(content: str, media: TurnMedia) -> str:
    """The answer with each media marker replaced by the block it names.

    Args:
        content: The model's answer, normalised, before anything the host appends.
        media: The catalogue the model was shown for this turn.

    Returns:
        The answer, its markers replaced (a marker naming nothing shown is removed); the
        input itself when it holds no marker.
    """
    if "data-media=" not in content and "](media:" not in content:
        return content
    placement = _Placement(media)
    placed = _markdown_placed(_html_placed(content, placement), placement)
    logger.info(
        "answer_media_placed",
        catalogued=len(media.entries),
        markers=placement.markers,
        shown=placement.shown,
    )
    return placed
