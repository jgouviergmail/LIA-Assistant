"""The data an artefact is built on, as a written name reads it.

An artefact made from whole documents (a generated document, a page) is built on one entry
per document: ``file``, ``document`` (what the document is as a whole), ``records`` and
``remarks`` (``rag_spaces.datasets.material.artefact_data`` writes them). Whoever writes
the artefact names fields of that data in braces — ``{discipline}``, ``{document.period}``,
``{remark.text}``, ``{file}``, and ``{discipline=Nage libre}`` for the items to keep. Two
readers resolve those names, and they resolve them HERE, the same way: the tables of a
generated document, written once per item (``document_generation.dataset_tables``), and
the check of what a page shows (``interactive_pages.run_check``).

A name is read in the item a row is made of, else in the document the item belongs to; a
name the data does not have reads nothing, and its reader says so (``None``): what becomes
of it is the caller's to state, never silent.
"""

from __future__ import annotations

import re
from collections.abc import Callable, Iterable, Iterator, Mapping, Sequence
from typing import Any, Final

from src.domains.shared.text_normalization import normalize_search_text

RECORDS: Final = "records"
REMARKS: Final = "remarks"
DOCUMENTS: Final = "documents"
#: The name a reference takes a document's file name by.
FILE: Final = "file"
#: What a reference opens with to name the item a field belongs to, by kind of item.
PREFIXES: Final[Mapping[str, str]] = {RECORDS: "record", REMARKS: "remark", DOCUMENTS: "document"}
_OF_DOCUMENT: Final = PREFIXES[DOCUMENTS]
#: The longest name a reference holds: a field's name is a few words (ADR-326, a bounded span).
_REFERENCE_MAX_CHARS: Final = 80
#: A field named in braces, one pair or two (a writer may copy a template's own doubling).
#: Braces around nothing name nothing: they stay the text they are.
REFERENCE: Final = re.compile(
    rf"\{{{{1,2}}\s*([^{{}}\s][^{{}}]{{0,{_REFERENCE_MAX_CHARS - 1}}}?)\s*\}}{{1,2}}"
)
_NOT_A_NAME: Final = re.compile(r"[^a-z0-9]+")

type Entry = Mapping[str, Any]
#: What reads one field: given a document's entry and one of its items.
type Read = Callable[[Entry, Entry], object]


def text_of(value: object) -> str:
    """A value of the data as text; nothing for a value that is not there."""
    return "" if value is None else str(value)


def same(value: object) -> str:
    """A value as two spellings of it compare: no case, no accent, one space between words."""
    return " ".join(normalize_search_text(text_of(value)).split())


def references_in(written: str) -> list[tuple[str, str | None]]:
    """Every field a text names in braces, in its order.

    Args:
        written: What a writer wrote: a cell, a declaration.

    Returns:
        For each reference, the field's name as written and the value it keeps the items
        of (``{field=value}``, as :func:`same` compares it); ``None`` for a reference that
        keeps every item.
    """
    references: list[tuple[str, str | None]] = []
    for found in REFERENCE.findall(written):
        name, condition, wanted = found.partition("=")
        references.append((name.strip(), same(wanted) if condition else None))
    return references


def holds(read: Read | None, wanted: str | None, entry: Entry, item: Entry) -> bool:
    """Whether an item has the value a reference asks of its field.

    A condition on a field the data does not have keeps every item: it cannot be tested,
    its field is said unknown by the caller, and an empty result would pass for « none ».

    Args:
        read: What reads the reference's field, ``None`` for a field the data lacks.
        wanted: The value asked, as :func:`same` compares it; ``None`` for no condition.
        entry: The document the item belongs to.
        item: The item.

    Returns:
        Whether the item is kept.
    """
    return read is None or wanted is None or same(read(entry, item)) == wanted


def _key(name: str) -> str:
    """A field's name as two spellings of it compare."""
    return _NOT_A_NAME.sub("_", name.casefold()).strip("_")


def _names(holders: Iterable[Entry]) -> dict[str, str]:
    """The fields some holders carry, by comparable name, in the order they appear."""
    names: dict[str, str] = {}
    for holder in holders:
        for name in holder:
            names.setdefault(_key(name), name)
    return names


def _file_name(entry: Entry, _item: Entry) -> object:
    """The file name of the document an item belongs to."""
    return entry[FILE]


def _of_item(name: str) -> Read:
    """What reads one field of an item."""

    def read(_entry: Entry, item: Entry) -> object:
        return item.get(name, "")

    return read


def _of_its_document(name: str) -> Read:
    """What reads one field of the document an item belongs to."""

    def read(entry: Entry, _item: Entry) -> object:
        return entry[_OF_DOCUMENT].get(name, "")

    return read


class ArtefactFields:
    """The data an artefact is built on, as the names written against it are read.

    Attributes:
        fields: For each kind of item, the fields the data has there, by comparable name.
    """

    def __init__(self, data: Sequence[Entry]) -> None:
        self._data = data
        self._places = {id(entry): place for place, entry in enumerate(data)}
        self.fields: Final[Mapping[str, dict[str, str]]] = {
            RECORDS: _names(record for entry in data for record in entry[RECORDS]),
            REMARKS: _names(remark for entry in data for remark in entry[REMARKS]),
            DOCUMENTS: _names(entry[_OF_DOCUMENT] for entry in data),
        }

    def items(self, kind: str) -> Iterator[tuple[Entry, Entry]]:
        """Each item of one kind, with the document it belongs to."""
        for entry in self._data:
            if kind == DOCUMENTS:
                yield entry, entry[_OF_DOCUMENT]
            else:
                for item in entry[kind]:
                    yield entry, item

    def place(self, entry: Entry) -> int:
        """Where a document ``items`` yielded stands in the data."""
        return self._places[id(entry)]

    def reader(self, written: str, kind: str) -> Read | None:
        """What reads one name in an item of a kind, or None when the data has no such field.

        A name is a field's own name before it is a prefix and a name: a field the data
        calls ``moy.classe`` is read by that name.
        """
        own, of_document = self.fields[kind], self.fields[DOCUMENTS]
        head, dot, tail = written.partition(".")
        readings: list[tuple[str | None, str]] = [(None, _key(written))]
        if dot:
            readings.append((_key(head), _key(tail)))
        for prefix, name in readings:
            if prefix in (None, PREFIXES[kind]) and name in own:
                return _of_item(own[name])
            if prefix in (None, _OF_DOCUMENT) and name in of_document:
                return _of_its_document(of_document[name])
        return _file_name if not dot and _key(written) == FILE else None

    def _names(self, names: Sequence[str], kind: str) -> bool:
        """Whether a name is a field of a kind, with its prefix or without."""
        own, prefix = self.fields[kind], PREFIXES[kind]
        for written in names:
            head, dot, tail = written.partition(".")
            if _key(tail if dot and _key(head) == prefix else written) in own:
                return True
        return False

    def kind_of(self, names: Sequence[str]) -> str | None:
        """What the items some names are read in are, or None when they name no field.

        A record when a name is a record's field; else a remark when one is a remark's;
        else a document, when all they name is the document's. A field is named with its
        prefix (``remark.text``) or without.
        """
        for kind in (RECORDS, REMARKS):
            if self._names(names, kind):
                return kind
        if any(self.reader(written, DOCUMENTS) is not None for written in names):
            return DOCUMENTS
        return None
