"""What a page is held to show of its data, and what its views do show (ADR-370).

A page built on a dataset answers a REQUEST: all the data, some fields of it for the
records a condition keeps, or figures its own code computes. Only its writer knows which,
so the page says it (``data_slot.declared``), in the names a generated document's tables
are written with (``shared.artefact_fields``):

- nothing declared: every field of every record, and every remark, of every document;
- ``{score} {remark.text} {discipline=Nage libre}``: those fields, for the items the
  conditions keep; a condition alone holds everything of what it keeps;
- ``part``: a part its own code chooses, or figures it computes. Nothing is held; what the
  page shows of the data is still looked for to the end, to be SAID.

The run of the page (``interactive_pages.page_run``) presses its controls and hands every
view's rendered text to :class:`Seen`. A value is shown when a view writes it: a figure by
its value (``figures``), a text a respelling apart (the lookup the transcription's own
check uses, ``rag_spaces.datasets.control.Written``). What only one document has tells
that document apart: a document none of whose own values is shown is ABSENT, which is the
defect this check exists for (four documents shown out of thirteen, measured 2026-12-23).
One all of whose values are shown is there WHOLE, and one the views show for certain, but
not all of, is there IN PART: a page built on fifty documents of which it shows three is
told by those three, and nobody has to doubt it.

Pure: no browser, no model, no setting. The same data, declaration and texts give the same
counts.
"""

from __future__ import annotations

from collections import Counter
from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from enum import StrEnum
from typing import Final

from src.domains.interactive_pages.data_slot import SHOWS_PART
from src.domains.interactive_pages.figures import figures_in, figures_of
from src.domains.rag_spaces.datasets.control import Spelling, Written
from src.domains.shared.artefact_fields import (
    PREFIXES,
    RECORDS,
    REMARKS,
    ArtefactFields,
    Entry,
    Read,
    holds,
    references_in,
    text_of,
)

#: The field of a remark that holds the document's words; its label is the transcriber's.
_REMARK_TEXT: Final = "text"


class Shows(StrEnum):
    """What a page says it shows of its data."""

    #: Every field of every record and every remark: what a page that says nothing is held to.
    EVERYTHING = "everything"
    #: The fields it names, for the items its conditions keep.
    FIELDS = "fields"
    #: A part its own code chooses, or figures it computes: nothing is held.
    PART = "part"


@dataclass(frozen=True, slots=True)
class DocumentHeld:
    """What a page is held to show of one document.

    Attributes:
        values: Every value held of it.
        own: Those no other document has, its own copies aside: they tell it apart.
    """

    values: frozenset[str]
    own: frozenset[str]


@dataclass(frozen=True, slots=True)
class Held:
    """What a page is held to show.

    Attributes:
        shows: What the page declared.
        fields: Each field held, with the values it has in the items kept: distinct, in
            the data's order, those that say nothing left out.
        unknown: The names the declaration wrote that the data does not have.
        chosen: The page shows the documents it chose, by its code (a part) or by its
            conditions. A page that declares fields alone, or nothing, is about them all.
        documents: What is held of each document, in the data's order.
    """

    shows: Shows
    fields: tuple[tuple[str, tuple[str, ...]], ...]
    unknown: tuple[str, ...]
    chosen: bool
    documents: tuple[DocumentHeld, ...]


@dataclass(frozen=True, slots=True)
class FieldShown:
    """How much of one field a page shows.

    Attributes:
        name: The field, as the declaration or the data names it.
        values: The distinct values the page is held to show of it.
        shown: Those a view writes.
    """

    name: str
    values: int
    shown: int


def _says_something(value: str) -> bool:
    """Whether a value holds a letter or a digit: a dash or a blank is nothing to show."""
    return any(char.isalnum() for char in value)


def _is_worded(value: str) -> bool:
    """Whether a value holds a letter: a text, read by its spelling, and not a figure."""
    return any(char.isalpha() for char in value)


def _most(some: int, every: int) -> bool:
    """Whether some are more than half of all."""
    return 2 * some > every


def _every_field(data: ArtefactFields) -> list[tuple[str, str]]:
    """Every field of a record, then a remark's words: the name to tell it by, and its kind."""
    named = [(name, RECORDS) for name in data.fields[RECORDS].values()]
    if _REMARK_TEXT in data.fields[REMARKS]:
        named.append((f"{PREFIXES[REMARKS]}.{_REMARK_TEXT}", REMARKS))
    return named


def _fields_named(
    data: ArtefactFields, names: Iterable[str]
) -> tuple[list[tuple[str, str]], list[str]]:
    """The names a declaration wrote that the data has, each with its kind, and those it lacks."""
    known: list[tuple[str, str]] = []
    unknown: list[str] = []
    for name in dict.fromkeys(names):
        kind = data.kind_of([name])
        if kind is None:
            unknown.append(name)
        else:
            known.append((name, kind))
    return known, unknown


class _Declaration:
    """A declaration read against the data: the fields it holds, the items it keeps."""

    def __init__(self, data: ArtefactFields, written: str | None) -> None:
        self._data = data
        references = references_in(written or "")
        self._conditions = [(name, wanted) for name, wanted in references if wanted is not None]
        known, self._unknown = _fields_named(
            data, (name for name, wanted in references if wanted is None)
        )
        self.part = (written or "").strip().casefold() == SHOWS_PART
        self.named = bool(references) and not self.part
        self.chooses = self.part or bool(self._conditions)
        self.fields = known or _every_field(data)

    def _tests(self, kind: str) -> list[tuple[Read | None, str]]:
        """What each condition reads in an item of a kind, and the value it asks there."""
        return [(self._data.reader(name, kind), wanted) for name, wanted in self._conditions]

    @property
    def unknown(self) -> tuple[str, ...]:
        """The names the data does not have: fields, and conditions no held item can be tested by."""
        kinds = {kind for _, kind in self.fields}
        untested = [
            name
            for name, _ in self._conditions
            if all(self._data.reader(name, kind) is None for kind in kinds)
        ]
        return tuple(dict.fromkeys([*self._unknown, *untested]))

    def values(self, name: str, kind: str) -> list[tuple[int, str]]:
        """The values of one field in the items kept, each with the document it comes from."""
        read = self._data.reader(name, kind)
        if read is None:
            return []
        tests = self._tests(kind)
        found: list[tuple[int, str]] = []
        for entry, item in self._data.items(kind):
            if all(holds(test, wanted, entry, item) for test, wanted in tests):
                value = text_of(read(entry, item)).strip()
                if _says_something(value):
                    found.append((self._data.place(entry), value))
        return found


def _told_apart(held: Iterable[set[str]]) -> tuple[DocumentHeld, ...]:
    """What is held of each document, and what of it no other has.

    Documents that hold the very same values are copies (a file saved twice): what tells
    one of them from the others tells its copies from the others too. Without that, neither
    has anything of its own, and neither could ever be found.
    """
    contents = [frozenset(values) for values in held]
    holders = Counter(value for content in set(contents) for value in content)
    return tuple(
        DocumentHeld(content, frozenset(value for value in content if holders[value] == 1))
        for content in contents
    )


def held_to_show(data: Sequence[Entry], declaration: str | None) -> Held:
    """What a page is held to show of the data it is built on.

    Args:
        data: The data, one entry per document (``file``, ``document``, ``records``,
            ``remarks``).
        declaration: What the page says it shows (``data_slot.declared``); None for a page
            that says nothing.

    Returns:
        The fields held and their values, the names the data does not have, and what
        tells each document apart.
    """
    read = _Declaration(ArtefactFields(data), declaration)
    fields: list[tuple[str, tuple[str, ...]]] = []
    of_each: list[set[str]] = [set() for _ in data]
    for name, kind in read.fields:
        found = read.values(name, kind)
        for document, value in found:
            of_each[document].add(value)
        if found:
            fields.append((name, tuple(dict.fromkeys(value for _, value in found))))
    return Held(
        shows=Shows.PART if read.part else Shows.FIELDS if read.named else Shows.EVERYTHING,
        fields=tuple(fields),
        unknown=read.unknown,
        chosen=read.chooses,
        documents=_told_apart(of_each),
    )


class Seen:
    """What the views of a page show of what it is held to show.

    A value is looked for until a view writes it; every view adds to what was seen.
    """

    def __init__(self, held: Held | None) -> None:
        self._held = held
        self._documents = held.documents if held else ()
        values = {value for _, values in held.fields for value in values} if held else set()
        self._texts = {value: Spelling.of(value) for value in values if _is_worded(value)}
        self._numbers = {value: figures_of(value) for value in values - self._texts.keys()}
        self._seen: set[str] = set()

    def add(self, text: str) -> bool:
        """Take one view's rendered text.

        Args:
            text: What the view shows.

        Returns:
            Whether every value has now been seen: nothing is left to look for. A page that
            shows a part is looked at to its end as well: which documents it shows is said.
        """
        if self._texts:
            written = Written(text)
            shown = [value for value, spelled in self._texts.items() if written.spells(spelled)]
            for value in shown:
                del self._texts[value]
            self._seen.update(shown)
        if self._numbers:
            # A value of several numbers (a date, a range) is shown where ONE view writes
            # them all: its pieces scattered over two views show nothing of it.
            figures = figures_in(text)
            shown = [
                value
                for value, asked in self._numbers.items()
                if all(readings & figures for readings in asked)
            ]
            for value in shown:
                del self._numbers[value]
            self._seen.update(shown)
        return self.complete

    @property
    def complete(self) -> bool:
        """Whether every value was seen: there is nothing left to look for."""
        return not self._texts and not self._numbers

    @property
    def missing(self) -> bool:
        """Whether the views lack what the page is held to show; a part is held to nothing."""
        if self._held is None or self._held.shows is Shows.PART:
            return False
        return not self.complete

    @property
    def fields(self) -> tuple[FieldShown, ...]:
        """How much of each field the views show."""
        if self._held is None:
            return ()
        return tuple(
            FieldShown(name, len(values), sum(1 for value in values if value in self._seen))
            for name, values in self._held.fields
        )

    @property
    def documents_absent(self) -> int:
        """How many documents have values of their own, none of which a view shows."""
        return sum(1 for held in self._documents if held.own and not held.own & self._seen)

    @property
    def documents_whole(self) -> tuple[int, ...]:
        """The places of the documents the views show whole: every value held of each."""
        return tuple(
            place
            for place, held in enumerate(self._documents)
            if held.values and held.values <= self._seen
        )

    @property
    def documents_in_part(self) -> tuple[int, ...]:
        """The places of the documents the views show, and do not show whole."""
        whole = set(self.documents_whole)
        return tuple(
            place
            for place, held in enumerate(self._documents)
            if place not in whole and self._shows(held)
        )

    def _shows(self, held: DocumentHeld) -> bool:
        """Whether the views show this document, and not figures any other could write.

        A word only it has is enough. Without one (its figures shown, its words not), most
        of it must be there, and most of what only it has: the few figures of a short
        document are all read on a page of hundreds, by coincidence, and most of a
        document is in the version that replaced it (measured 2026-12-25 on eighteen real
        pages: up to 27 % of a document nobody showed, never under 69 % of one shown).
        """
        own = held.own & self._seen
        if any(_is_worded(value) for value in own):
            return True
        return _most(len(own), len(held.own)) and _most(
            len(held.values & self._seen), len(held.values)
        )
