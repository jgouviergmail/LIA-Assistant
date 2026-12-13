"""One structure normaliser for a model-authored HTML answer: stream and archive alike.

The response model writes its ``lia-response`` document by hand, and a prompt
alone cannot make every answer well formed (production, 2026-11-23: a key-value
list opened on a ``div`` and ended as a ``dl`` never closed, and a whole
briefing was laid out as the cells of its grid). This module holds every answer
to the vocabulary :mod:`~src.domains.agents.display.response_vocabulary`
declares, by rules that name no incident:

- a component sits on the element its class declares, and its end tag follows;
- a component left open ends where the first block it cannot hold begins;
- a section heading ends every component still open, and what stands inside
  it: the loss an unclosed component can cause stops at one section;
- a component opened first thing inside its twin is one component written
  twice, and is written once;
- in an item laid out on named tracks, a run of words written outside the
  item's parts is written inside the part its component declares for it, and a
  line break written straight in the item is removed: a stylesheet places an
  element, never a text node;
- an element closed by implication is closed in writing, and an end tag that
  closes nothing is removed, so a reader that counts tags and a reader that
  builds a tree read the same answer.

It is ONE implementation for both readers of the answer, on the doctrine of
``services/streaming/machine_tags``: the token stream is written through
:class:`ResponseStructureNormalizer`, the response node settles the final text
through :func:`settle_response_structure`, and the two say the same thing
however the provider cut its tokens. Outside a ``lia-response`` root nothing is
read: a Markdown answer passes byte for byte.

Three properties are held by ``test_response_structure.py``: a conformant
answer is returned unchanged; only tags are ever renamed, added or removed,
never a word; each character is read a bounded number of times (ADR-326), an
unfinished tag being the only thing held back, up to
``HTML_RESPONSE_TAG_MAX_CHARS``.
"""

from __future__ import annotations

import re
from collections import Counter
from enum import StrEnum
from typing import Final

from src.core.constants import HTML_RESPONSE_TAG_MAX_CHARS
from src.domains.agents.display.response_vocabulary import (
    COMPONENT_BY_CLASS,
    RESPONSE_ROOT_CLASS,
    SECTION_HEADINGS,
    ItemRuns,
    ResponseComponent,
)
from src.infrastructure.observability.logging import get_logger
from src.infrastructure.observability.metrics_registry import (
    html_response_structure_answers_total,
    html_response_structure_repairs_total,
)

logger = get_logger(__name__)


class StructureRepair(StrEnum):
    """What the normaliser did to an answer: the label of its counter."""

    REHOMED = "rehomed"
    END_TAG_RESOLVED = "end_tag_resolved"
    CLOSED_BEFORE_FOREIGN_BLOCK = "closed_before_foreign_block"
    CLOSED_AT_HEADING = "closed_at_heading"
    CLOSED_BY_PARENT_END = "closed_by_parent_end"
    CLOSED_AT_END = "closed_at_end"
    STRAY_END_DROPPED = "stray_end_dropped"
    SELF_CLOSING_EXPANDED = "self_closing_expanded"
    DUPLICATE_WRAPPER_DROPPED = "duplicate_wrapper_dropped"
    RUN_WRAPPED = "run_wrapped"
    BREAK_DROPPED = "break_dropped"


#: Elements that never hold content: they open nothing.
_VOID: Final = frozenset(
    {
        "area",
        "base",
        "br",
        "col",
        "embed",
        "hr",
        "img",
        "input",
        "link",
        "meta",
        "source",
        "track",
        "wbr",
    }
)
#: Elements whose end tag HTML lets an author omit: closed in silence, never in writing.
_OPTIONAL_END: Final = frozenset(
    {
        "p",
        "li",
        "dt",
        "dd",
        "tr",
        "td",
        "th",
        "thead",
        "tbody",
        "tfoot",
        "option",
        "optgroup",
        "colgroup",
        "caption",
    }
)
#: The block-level elements a component's layout may or may not hold.
_BLOCKS: Final = frozenset(
    {
        "address",
        "article",
        "aside",
        "blockquote",
        "details",
        "div",
        "dl",
        "dt",
        "dd",
        "fieldset",
        "figcaption",
        "figure",
        "footer",
        "form",
        "h1",
        "h2",
        "h3",
        "h4",
        "h5",
        "h6",
        "header",
        "hr",
        "li",
        "main",
        "nav",
        "ol",
        "p",
        "pre",
        "section",
        "summary",
        "table",
        "ul",
    }
)
_TABLE_SECTIONS: Final = frozenset({"thead", "tbody", "tfoot"})
_TABLE_CELLS: Final = frozenset({"td", "th"})
#: What an arriving start tag ends by HTML's own rule, for each element whose
#: end tag may be omitted. Bookkeeping only: nothing is written for them.
_ENDED_BY: Final[dict[str, frozenset[str]]] = {
    "p": _BLOCKS,
    "li": frozenset({"li"}),
    "dt": frozenset({"dt", "dd"}),
    "dd": frozenset({"dt", "dd"}),
    "tr": _TABLE_SECTIONS | {"tr"},
    "td": _TABLE_SECTIONS | _TABLE_CELLS | {"tr"},
    "th": _TABLE_SECTIONS | _TABLE_CELLS | {"tr"},
    "thead": _TABLE_SECTIONS,
    "tbody": _TABLE_SECTIONS,
    "option": frozenset({"option", "optgroup"}),
}
#: Inside these, markup is a quotation: read as the browser reads it, never repaired.
_QUOTING: Final = frozenset({"pre"})

#: A start or an end tag whose attributes never cross another « < » (ADR-326).
_TAG: Final = re.compile(r"<(/?)([a-zA-Z][a-zA-Z0-9-]*)(?=[\s/>])([^<>]*?)(/?)>")
_CLASS: Final = re.compile(r"""\bclass\s*=\s*(?:"([^"]*)"|'([^']*)')""", re.IGNORECASE)
#: The tail of a text that may still become a tag or open a comment.
_MAY_BECOME_A_TAG: Final = re.compile(r"</?(?:[a-zA-Z][^<>]*)?|<!-?")
_COMMENT_OPENING: Final = "<!--"
_COMMENT_ENDING: Final = "-->"


class _Open:
    """An element the answer has opened and not yet ended."""

    __slots__ = (
        "component",
        "name",
        "runs",
        "synthetic",
        "titled",
        "touched",
        "twin_ends",
        "written",
    )

    def __init__(
        self,
        name: str,
        written: str,
        component: ResponseComponent | None,
        *,
        runs: ItemRuns | None = None,
        synthetic: bool = False,
    ) -> None:
        #: The element as it is emitted.
        self.name = name
        #: The element as the model wrote it: what its end tag may still name.
        self.written = written
        self.component = component
        #: Whether anything was written inside it yet: text, or another element.
        self.touched = False
        #: The end tags of the twins dropped inside it, each still to be dropped.
        self.twin_ends: list[str] = []
        #: For an item laid out on named tracks: where it writes its runs of words.
        self.runs = runs
        #: Whether the item has a title yet: its next run is then its detail.
        self.titled = False
        #: Whether the normaliser opened it around a run of words: it ends where the
        #: run does, and no end tag the model writes ever names it.
        self.synthetic = synthetic


class ResponseStructureNormalizer:
    """Holds ONE answer to the declared vocabulary, token after token.

    Everything outside a ``lia-response`` root is returned as it arrives. Inside
    one, text is returned at once and only an unfinished tag is held back. One
    instance per answer: it carries the elements the answer left open.
    """

    def __init__(self) -> None:
        #: What was done to the answer so far, by kind.
        self.repairs: Counter[StructureRepair] = Counter()
        #: Whether the answer opened a ``lia-response`` root: whether it is an HTML answer.
        self.saw_root = False
        self._pending = ""
        self._in_comment = False
        self._stack: list[_Open] = []
        #: How many open elements each name ends: an end tag that names none is
        #: known at once, however deep the answer is nested.
        self._ended_by: Counter[str] = Counter()
        #: How many open elements are components: a section heading has nothing
        #: to end when there is none, however many plain wrappers are open.
        self._components_open = 0
        self._quoting = 0

    def feed(self, text: str) -> str:
        """The answer's next part, as its reader may receive it.

        Args:
            text: The next token of the answer.

        Returns:
            The text to write now — everything but an unfinished tag, which waits
            for the token that completes it.
        """
        data = self._pending + text
        self._pending = ""
        out: list[str] = []
        position = 0
        while position < len(data):
            if self._in_comment:
                position = self._read_comment(data, position, out)
                continue
            mark = data.find("<", position)
            if mark < 0:
                self._write_text(data[position:], out)
                break
            self._write_text(data[position:mark], out)
            position = self._read_mark(data, mark, out)
        return "".join(out)

    def flush(self) -> str:
        """What is still held when the answer ends, and the end of what it left open.

        Returns:
            The unfinished tag as text, then an end tag for every element still open.
        """
        out = [self._pending]
        self._pending = ""
        self._in_comment = False
        while self._stack:
            self._close_top(out, StructureRepair.CLOSED_AT_END)
        return "".join(out)

    def _write_text(self, text: str, out: list[str]) -> None:
        """Write the answer's text, and note that the innermost open element holds some.

        Words written straight in an item laid out on named tracks open the part it
        writes its runs in, at their first visible character: the decision is the
        same however the provider cut its tokens.
        """
        top = self._stack[-1] if self._stack else None
        if top is not None and top.runs is not None and not self._quoting and text.strip():
            lead = len(text) - len(text.lstrip())
            out.append(text[:lead])
            self._open_run(top, out)
            text = text[lead:]
        out.append(text)
        if self._stack and not self._stack[-1].touched and not text.isspace() and text:
            self._stack[-1].touched = True

    # ------------------------------------------------------------------ reading

    def _read_comment(self, data: str, position: int, out: list[str]) -> int:
        """Pass a comment through to its end: nothing in it is a tag."""
        end = data.find(_COMMENT_ENDING, position)
        if end >= 0:
            out.append(data[position : end + len(_COMMENT_ENDING)])
            self._in_comment = False
            return end + len(_COMMENT_ENDING)
        # The last « - » or « -- » may be the start of the ending.
        hold = max(position, len(data.rstrip("-")), len(data) - 2)
        out.append(data[position:hold])
        self._pending = data[hold:]
        return len(data)

    def _read_mark(self, data: str, mark: int, out: list[str]) -> int:
        """Read the « < » at ``mark``: a tag, the start of one, a comment, or text.

        Args:
            data: The text being read.
            mark: The index of a « < » in ``data``.
            out: The text written so far.

        Returns:
            Where the reading resumes in ``data``.
        """
        if data.startswith(_COMMENT_OPENING, mark):
            self._in_comment = True
            out.append(_COMMENT_OPENING)
            return mark + len(_COMMENT_OPENING)
        tag = _TAG.match(data, mark)
        if tag is None:
            if self._may_become_a_tag(data, mark):
                self._pending = data[mark:]
                return len(data)
            self._write_text("<", out)
            return mark + 1
        closing, name, _attributes, self_closing = tag.groups()
        if closing:
            self._end_tag(name.lower(), tag.group(), out)
        else:
            self._start_tag(name.lower(), tag.group(), bool(self_closing), out)
        return tag.end()

    @staticmethod
    def _may_become_a_tag(data: str, mark: int) -> bool:
        """Whether the rest of ``data`` from ``mark`` is a tag the next token may finish."""
        return (
            len(data) - mark < HTML_RESPONSE_TAG_MAX_CHARS
            and _MAY_BECOME_A_TAG.fullmatch(data, mark) is not None
        )

    # --------------------------------------------------------------------- tags

    def _start_tag(self, name: str, raw: str, self_closing: bool, out: list[str]) -> None:
        """Write a start tag, on the element its component declares."""
        classes = _classes_of(raw)
        if not self._stack:
            out.append(raw)
            if RESPONSE_ROOT_CLASS in classes:
                self.saw_root = True
                self._push(_Open(name, name, None))
            return
        component = None if self._quoting else _component_of(classes)
        if self._is_its_own_wrapper(component):
            self._stack[-1].twin_ends.append(name)
            self.repairs[StructureRepair.DUPLICATE_WRAPPER_DROPPED] += 1
            return
        target = component.element if component else name
        if not self._quoting:
            self._make_room_for(target, out)
            settled = self._settle_run(target, classes, raw, out)
            if settled is None:
                return
            target, raw = settled
        self._stack[-1].touched = True
        if component is not None and target != name:
            raw = f"<{target}{raw[1 + len(name) :]}"
            self.repairs[StructureRepair.REHOMED] += 1
        if target in _VOID:
            out.append(raw)
            return
        if self_closing:
            out.append(f"{raw[: raw.rindex('/')].rstrip()}></{target}>")
            self.repairs[StructureRepair.SELF_CLOSING_EXPANDED] += 1
            return
        out.append(raw)
        self._push(_Open(target, name, component, runs=self._item_runs_of(target)))

    def _item_runs_of(self, target: str) -> ItemRuns | None:
        """Where an arriving element writes its runs: an item of a track layout only."""
        parent = self._stack[-1].component
        return parent.item_runs if target == "li" and parent is not None else None

    def _settle_run(
        self, name: str, classes: list[str], raw: str, out: list[str]
    ) -> tuple[str, str] | None:
        """Keep an item's words inside its parts as an element arrives (``ItemRuns``).

        A run the normaliser opened ends before a part or a block; in an item, a line
        break is dropped (the tracks already separate its parts), a paragraph that is
        a run is renamed into the item's part, and an inline element opens a run.

        Args:
            name: The element as it will be written.
            classes: The classes its start tag carries.
            raw: Its start tag.
            out: The text written so far.

        Returns:
            The element and start tag to write, or None when the tag is dropped.
        """
        top = self._stack[-1]
        if top.synthetic:
            item = self._stack[-2]
            if item.runs is not None and _continues_run(item.runs, name, classes):
                return name, raw
            self._close_top(out, StructureRepair.RUN_WRAPPED)
            top = item
        runs = top.runs
        if runs is None:
            return name, raw
        if name == "br":
            self.repairs[StructureRepair.BREAK_DROPPED] += 1
            return None
        if _listed(runs.parts | runs.titles, name, classes):
            top.titled = top.titled or _listed(runs.titles, name, classes)
            return name, raw
        if name == "p" and runs.paragraph_is_a_run:
            element, css_class = self._run_part(top)
            self.repairs[StructureRepair.RUN_WRAPPED] += 1
            return element, _renamed(raw, len(name), element, css_class)
        if name not in _BLOCKS:
            self._open_run(top, out)
        return name, raw

    def _run_part(self, item: _Open) -> tuple[str, str | None]:
        """The part an item's next run takes: its title line first, then its detail."""
        assert item.runs is not None
        part = item.runs.detail_run if item.titled else item.runs.title_run
        item.titled = True
        return part

    def _open_run(self, item: _Open, out: list[str]) -> None:
        """Open, around a run of an item's words, the part the run takes."""
        element, css_class = self._run_part(item)
        out.append(f'<{element} class="{css_class}">' if css_class else f"<{element}>")
        item.touched = True
        self.repairs[StructureRepair.RUN_WRAPPED] += 1
        self._push(_Open(element, "", None, synthetic=True))

    def _is_its_own_wrapper(self, component: ResponseComponent | None) -> bool:
        """Whether an arriving component opens first thing inside its twin.

        A component that declares the blocks it holds never holds itself: the
        model wrote one component twice (a ``div`` of the class around the list
        of the class). Ending the outer one there would leave an empty shell,
        so the inner opening is dropped, and its end tag with it.
        """
        top = self._stack[-1]
        return (
            component is not None
            and component.holds is not None
            and top.component is component
            and not top.touched
        )

    def _make_room_for(self, target: str, out: list[str]) -> None:
        """End what an arriving element cannot be written inside.

        A section heading ends every open component, and what stands inside it:
        a plain wrapper around a section is no component and stays. HTML ends
        the elements whose end tag is optional. A component ends before a block
        it cannot hold.
        """
        if target in SECTION_HEADINGS:
            while self._components_open:
                self._close_top(out, StructureRepair.CLOSED_AT_HEADING)
        while len(self._stack) > 1 and not self._stack[-1].synthetic:
            top = self._stack[-1]
            ended_by = _ENDED_BY.get(top.name) or _ENDED_BY.get(top.written) or frozenset()
            if target not in ended_by:
                break
            if top.name in _OPTIONAL_END:
                self._pop()
            else:
                # A paragraph renamed into an item's part, ended as a paragraph is.
                self._close_top(out, StructureRepair.CLOSED_BEFORE_FOREIGN_BLOCK)
        if target not in _BLOCKS:
            return
        while len(self._stack) > 1 and not _may_hold(self._stack[-1].component, target):
            self._close_top(out, StructureRepair.CLOSED_BEFORE_FOREIGN_BLOCK)

    def _end_tag(self, name: str, raw: str, out: list[str]) -> None:
        """Write an end tag for the nearest open element it names, ending what is above it."""
        if not self._stack:
            out.append(raw)
            return
        index = self._nearest_open(name)
        if index is None:
            self.repairs[StructureRepair.STRAY_END_DROPPED] += 1
            return
        if name in self._stack[index].twin_ends:
            # The end of a twin whose opening was dropped: it goes with it.
            self._stack[index].twin_ends.remove(name)
            return
        while len(self._stack) - 1 > index:
            self._close_top(out, StructureRepair.CLOSED_BY_PARENT_END)
        ended = self._pop()
        if ended.name == name:
            out.append(raw)
        else:
            out.append(f"</{ended.name}>")
            self.repairs[StructureRepair.END_TAG_RESOLVED] += 1

    def _nearest_open(self, name: str) -> int | None:
        """The innermost open element ``name`` ends: by its element, or as the model wrote it."""
        if not self._ended_by[name]:
            return None
        for index in range(len(self._stack) - 1, -1, -1):
            element = self._stack[index]
            if not element.synthetic and name in (element.name, element.written):
                return index
        return None

    def _close_top(self, out: list[str], repair: StructureRepair) -> None:
        """End the innermost open element, in writing unless HTML implies its end.

        A run the normaliser opened is always ended in writing, and counted when it
        was opened, never again here.
        """
        ended = self._pop()
        if ended.synthetic:
            out.append(f"</{ended.name}>")
            return
        if ended.name in _OPTIONAL_END:
            return
        out.append(f"</{ended.name}>")
        self.repairs[repair] += 1

    def _push(self, opened: _Open) -> None:
        self._stack.append(opened)
        if not opened.synthetic:
            self._ended_by.update({opened.name, opened.written})
        self._components_open += opened.component is not None
        self._quoting += opened.name in _QUOTING

    def _pop(self) -> _Open:
        ended = self._stack.pop()
        if not ended.synthetic:
            self._ended_by.subtract({ended.name, ended.written})
        self._components_open -= ended.component is not None
        self._quoting -= ended.name in _QUOTING
        return ended


def _classes_of(raw: str) -> list[str]:
    """The classes a start tag carries."""
    match = _CLASS.search(raw)
    return (match.group(1) or match.group(2) or "").split() if match else []


def _component_of(classes: list[str]) -> ResponseComponent | None:
    """The component a start tag names, when its classes name one."""
    for css_class in classes:
        component = COMPONENT_BY_CLASS.get(css_class)
        if component is not None:
            return component
    return None


def _listed(entries: frozenset[str], name: str, classes: list[str]) -> bool:
    """Whether an element is one of ``entries``, by its name or by one of its classes."""
    return name in entries or any(css_class in entries for css_class in classes)


def _continues_run(runs: ItemRuns, name: str, classes: list[str]) -> bool:
    """Whether an element arriving inside a run of an item's words belongs to the run.

    An inline element does — emphasis within the words included, even when the item
    reads that element as a title elsewhere — unless it is one of the item's parts.
    """
    return (
        name not in _BLOCKS
        and not _listed(runs.parts, name, classes)
        and not any(css_class in runs.titles for css_class in classes)
    )


def _renamed(raw: str, name_length: int, element: str, css_class: str | None) -> str:
    """A start tag renamed to ``element``, its attributes kept, ``css_class`` added first."""
    rest = raw[1 + name_length :]
    if css_class is None:
        return f"<{element}{rest}"
    match = _CLASS.search(rest)
    if match is None:
        return f'<{element} class="{css_class}"{rest}'
    start = match.start(1) if match.group(1) is not None else match.start(2)
    return f"<{element}{rest[:start]}{css_class} {rest[start:]}"


def _may_hold(component: ResponseComponent | None, block: str) -> bool:
    """Whether an open element may directly hold ``block``: anything, unless it is a
    component that declares the blocks it holds."""
    return component is None or component.holds is None or block in component.holds


def normalize_response_structure(text: str) -> tuple[str, Counter[StructureRepair]]:
    """Hold a whole answer to the declared vocabulary.

    Args:
        text: The answer as the model wrote it, its machine tags removed.

    Returns:
        The answer and what was repaired in it — the answer unchanged, and an
        empty counter, when it is conformant or carries no ``lia-response`` root.
    """
    normalizer = ResponseStructureNormalizer()
    return normalizer.feed(text) + normalizer.flush(), normalizer.repairs


def settle_response_structure(content: str, *, run_id: str) -> str:
    """The answer the response node archives: normalised, its verdict counted.

    Args:
        content: The answer once its machine tags were removed, before the host
            appends its cards.
        run_id: The run, for the log.

    Returns:
        The answer held to the declared vocabulary. An answer that is not an
        HTML answer is returned as it is, and is not counted.
    """
    normalizer = ResponseStructureNormalizer()
    settled = normalizer.feed(content) + normalizer.flush()
    if not normalizer.saw_root:
        return settled
    repaired = bool(normalizer.repairs)
    html_response_structure_answers_total.labels(
        verdict="repaired" if repaired else "conformant"
    ).inc()
    for repair, count in normalizer.repairs.items():
        html_response_structure_repairs_total.labels(kind=repair.value).inc(count)
    if repaired:
        logger.info(
            "html_response_structure_repaired",
            run_id=run_id,
            repairs={repair.value: count for repair, count in normalizer.repairs.items()},
        )
    return settled
