"""Bounded, fair value projection for the optional observer; no arbitrary object conversion.

A fact is copied in two passes over the same bounded walk. The first measures every
text; the second gives each text the same character allowance, found by filling the
event's byte budget like water, so a short question or answer stays whole while a long
prompt is cut in its middle. Every loss is written INTO the copy as a marker the panel
reads (a cut text, members left out, a masked or unreadable value), so nothing
disappears silently and a missing value is never confused with a real ``null``.

Only builtin containers and a closed set of standard scalars are read, through their
base-class methods: no ``repr``, ``str``, iterator or property an object defines runs.
"""

from __future__ import annotations

import json
import math
from collections.abc import Iterable
from dataclasses import dataclass, field
from datetime import date, datetime, time
from decimal import Decimal
from enum import Enum
from uuid import UUID

from pydantic import JsonValue

from src.core.constants import (
    DEBUG_OBSERVATION_EVENT_BYTES,
    DEBUG_OBSERVATION_PROJECTION_DEPTH,
    DEBUG_OBSERVATION_PROJECTION_NODES,
)
from src.core.credential_fields import is_credential_field

#: A text cut in its middle: ``{"__cut__": {"head": str, "tail": str, "omitted": int}}``.
CUT_MARKER = "__cut__"
#: Members not copied: a list's last item ``{"__omitted__": n}``, or a key of a mapping.
OMITTED_MARKER = "__omitted__"
#: A value withheld on purpose: ``"credential"`` always, ``"script"`` from a non-administrator.
REDACTED_MARKER = "__redacted__"
#: A value this copy cannot read: its type's name, ``"depth"`` or ``"cycle"``.
OPAQUE_MARKER = "__opaque__"
#: A value a producer summarised on purpose (``{"kind", "count" | "type"}``); not a loss.
SUMMARY_MARKER = "__summary__"
#: The markers that say something was lost; their presence makes a fact partial.
LOSS_MARKERS = frozenset({CUT_MARKER, OMITTED_MARKER, REDACTED_MARKER, OPAQUE_MARKER})

_SCRIPT_FIELDS = frozenset(
    {"code", "script", "sourcecode", "pythoncode", "command", "commands", "program"}
)
#: Room kept for the envelope around the data: identities, instants, phase and status.
_ENVELOPE_BYTES = 4_096
#: The bytes a cut marker adds around its two kept parts.
_CUT_OVERHEAD = 64
#: Below this room a container stops copying and counts the members it leaves.
_MIN_ROOM = 256
#: A text's bytes per character are estimated from this many of its first characters.
_SAMPLE_CHARS = 4_096
#: The measuring pass encodes texts exactly up to this many characters in all, then
#: estimates: beyond it every text is cut anyway, and the walk must stay cheap on the
#: event loop whatever the producer handed over.
_EXACT_MEASURE_CHARS = 1_048_576
_SAFE_INTEGER_BITS = 53
_KEY_CHARS = 128

JsonScalar = str | int | float | bool | None


class _NotScalar:
    """Marks a value that is not one of the standard scalars this copy reads."""


_NOT_SCALAR = _NotScalar()


def _encoded(value: JsonValue) -> int:
    """The bytes a JSON scalar or marker occupies on the wire."""
    return len(json.dumps(value, ensure_ascii=False).encode("utf-8"))


def _per_char(text: str) -> float:
    """Encoded bytes per character, from the text's first characters (quotes excluded)."""
    sample = text[:_SAMPLE_CHARS]
    return max(1.0, (_encoded(sample) - 2) / max(1, len(sample)))


def _estimated(text: str) -> int:
    """A text's encoded bytes, estimated from a sample: O(sample), whatever its length."""
    if len(text) <= _SAMPLE_CHARS:
        return _encoded(text)
    return math.ceil(_per_char(text) * len(text)) + 2


def _scalar(value: object) -> JsonScalar | _NotScalar:
    """A standard scalar read through its own base class, or ``_NOT_SCALAR``."""
    if value is None or isinstance(value, bool):
        return value
    if isinstance(value, int):
        number = int.__index__(value)
        # Beyond 2**53 a browser rounds the number: the exact digits travel as text.
        return number if number.bit_length() <= _SAFE_INTEGER_BITS else str(number)
    if isinstance(value, float):
        real = float.__float__(value)
        return real if math.isfinite(real) else repr(real)
    if isinstance(value, datetime):
        return datetime.isoformat(value)
    if isinstance(value, date):
        return date.isoformat(value)
    if isinstance(value, time):
        return time.isoformat(value)
    if isinstance(value, UUID):
        return UUID.__str__(value)
    if isinstance(value, Decimal):
        return Decimal.__str__(value)
    return _NOT_SCALAR


def _pairs(value: object) -> tuple[Iterable[tuple[object, object]], int] | None:
    """A mapping's entries, read by ``dict``'s own methods; a named tuple reads as its record."""
    if isinstance(value, dict):
        return dict.items(value), dict.__len__(value)
    if isinstance(value, tuple):
        names = getattr(type(value), "_fields", None)
        size = tuple.__len__(value)
        if isinstance(names, tuple) and len(names) == size:
            return zip(names, tuple.__iter__(value), strict=True), size
    return None


def _items(value: object) -> tuple[Iterable[object], int] | None:
    """A sequence's or a set's members, read by the builtin's own methods."""
    if isinstance(value, tuple):
        return tuple.__iter__(value), tuple.__len__(value)
    if isinstance(value, list):
        return list.__iter__(value), list.__len__(value)
    if isinstance(value, frozenset):
        return frozenset.__iter__(value), frozenset.__len__(value)
    if isinstance(value, set):
        return set.__iter__(value), set.__len__(value)
    return None


def _ends(text: str, keep: int) -> tuple[str, str]:
    """The kept ends of a cut text: two thirds of ``keep`` at its head, a third at its tail."""
    tail = keep // 3
    return text[: keep - tail], text[len(text) - tail :] if tail else ""


def _key(key: object) -> str | None:
    """A mapping key the wire can carry: a text or an integer, never an arbitrary object."""
    if isinstance(key, str):
        name = str.__str__(key)
    elif isinstance(key, int) and not isinstance(key, bool):
        name = str(int.__index__(key))
    else:
        return None
    return name if len(name) <= _KEY_CHARS else None


def _withheld(name: str, admin: bool) -> str | None:
    """Why a field's value is masked: a credential always, a script from a non-administrator."""
    if is_credential_field(name):
        return "credential"
    if not admin and name.casefold().replace("_", "").replace("-", "") in _SCRIPT_FIELDS:
        return "script"
    return None


@dataclass(slots=True)
class _Walk:
    """One traversal, with the same decisions in the measuring and the copying pass."""

    admin: bool
    measuring: bool
    cap: int = 0
    room: float = math.inf
    nodes: int = DEBUG_OBSERVATION_PROJECTION_NODES
    partial: bool = False
    fixed: int = 0
    exact_chars: int = 0
    exact_bytes: int = 0
    texts: list[tuple[int, int]] = field(default_factory=list)
    cursor: int = 0
    path: set[int] = field(default_factory=set)

    def spend(self, size: int) -> None:
        """Account for bytes that are not a text: keys, numbers, markers, punctuation."""
        self.fixed += size
        self.room -= size

    def exhausted(self) -> bool:
        """No member is copied once the node budget or the room has run out."""
        return self.nodes <= 0 or self.room < _MIN_ROOM

    def measured(self, value: str) -> int:
        """Exact up to a bound, then at the bytes-per-character already seen: O(1) a text."""
        if self.exact_chars + len(value) <= _EXACT_MEASURE_CHARS:
            size = _encoded(value)
            self.exact_chars += len(value)
            self.exact_bytes += size - 2
            return size
        if self.exact_chars == 0:
            return _estimated(value)
        return math.ceil(len(value) * max(1.0, self.exact_bytes / self.exact_chars)) + 2

    def per_char(self, value: str) -> float:
        """This text's bytes per character, as the measuring pass saw it in the same walk."""
        index, self.cursor = self.cursor, self.cursor + 1
        if index < len(self.texts):
            chars, size = self.texts[index]
            if chars == len(value):
                return max(1.0, (size - 2) / max(1, chars))
        return _per_char(value)

    def marker(self, name: str, value: JsonValue) -> dict[str, JsonValue]:
        """A loss, said where it happened."""
        self.partial = True
        mark: dict[str, JsonValue] = {name: value}
        self.spend(_encoded(mark))
        return mark

    def walk(self, value: object, depth: int = 0) -> JsonValue:
        """Copy one value: a scalar, a text, a builtin container, or a marker."""
        self.nodes -= 1
        if isinstance(value, Enum):
            # An enumeration's declared value, never its ``str``.
            value = value._value_
        scalar = _scalar(value)
        if isinstance(scalar, str):
            return self.text(scalar)
        if not isinstance(scalar, _NotScalar):
            self.spend(_encoded(scalar))
            return scalar
        if isinstance(value, str):
            return self.text(str.__str__(value))
        if depth >= DEBUG_OBSERVATION_PROJECTION_DEPTH:
            return self.marker(OPAQUE_MARKER, "depth")
        return self.container(value, depth)

    def text(self, value: str) -> JsonValue:
        """Measure a text, or copy it whole within its allowance, else cut it in its middle."""
        if self.measuring:
            self.texts.append((len(value), self.measured(value)))
            return value
        # Exact, and bounded: the texts kept whole fit the room by construction.
        size = _encoded(value) if len(value) <= self.cap else None
        if size is not None and size <= self.room:
            self.cursor += 1
            self.room -= size
            return value
        if size is None:
            per_char = self.per_char(value)
        else:
            # Encoded just now: its own ratio, never the measuring pass's estimate.
            self.cursor += 1
            per_char = max(1.0, (size - 2) / max(1, len(value)))
        return self.marker(CUT_MARKER, self.cut(value, per_char))

    def cut(self, value: str, per_char: float) -> dict[str, JsonValue]:
        """The text's two ends within the room, always fewer characters than it has.

        The ratio may be an estimate (past the exact-measure bound): the kept ends are
        measured, and cut again at their own ratio when they would overflow the room.
        """
        room = self.room - _CUT_OVERHEAD
        keep = max(0, min(self.cap, len(value) - 1, int(room / per_char)))
        head, tail = _ends(value, keep)
        spent = _encoded(head) + _encoded(tail) - 4
        if spent > room and spent > 0:
            head, tail = _ends(value, max(0, int(keep * room / spent)))
        return {"head": head, "tail": tail, "omitted": len(value) - len(head) - len(tail)}

    def container(self, value: object, depth: int) -> JsonValue:
        """A builtin container, once on any path: a value shared by two branches is no cycle."""
        identity = id(value)
        if identity in self.path:
            return self.marker(OPAQUE_MARKER, "cycle")
        pairs = _pairs(value)
        items = None if pairs is not None else _items(value)
        if pairs is None and items is None:
            return self.marker(OPAQUE_MARKER, type(value).__name__[:_KEY_CHARS])
        self.path.add(identity)
        try:
            if pairs is not None:
                return self.mapping(*pairs, depth)
            members, total = items if items is not None else ((), 0)
            return self.sequence(members, total, depth)
        finally:
            self.path.discard(identity)

    def mapping(
        self, entries: Iterable[tuple[object, object]], total: int, depth: int
    ) -> dict[str, JsonValue]:
        """Every readable field, a masked value under its own name, and the count of the rest."""
        result: dict[str, JsonValue] = {}
        self.spend(2)
        for key, item in entries:
            if self.exhausted():
                break
            self.nodes -= 1
            name = _key(key)
            if name is None:
                continue
            # A marker an upstream adapter wrote is a loss too.
            self.partial |= name in LOSS_MARKERS
            self.spend(_encoded(name) + 2)
            reason = _withheld(name, self.admin)
            result[name] = (
                self.marker(REDACTED_MARKER, reason) if reason else self.walk(item, depth + 1)
            )
        left = total - len(result)
        if left > 0:
            prior = result.get(OMITTED_MARKER)
            counted = prior if isinstance(prior, int) and not isinstance(prior, bool) else 0
            result[OMITTED_MARKER] = counted + left
            self.partial = True
            self.spend(_encoded(OMITTED_MARKER) + _encoded(counted + left) + 2)
        return result

    def sequence(self, items: Iterable[object], total: int, depth: int) -> list[JsonValue]:
        """The members the budget allows, in order, then the count of those left out."""
        result: list[JsonValue] = []
        self.spend(2)
        for item in items:
            if self.exhausted():
                break
            result.append(self.walk(item, depth + 1))
            self.spend(1)
        if len(result) < total:
            result.append(self.marker(OMITTED_MARKER, total - len(result)))
        return result


def _allowance(texts: list[tuple[int, int]], room: float) -> int:
    """The largest per-text character allowance whose copies fit in ``room`` bytes.

    Water-filling: a text shorter than the allowance is kept whole, a longer one is
    cut to it, so the shortest texts (a question, an answer) are never sacrificed
    to a long one (a prompt, a tool's raw result).
    """
    longest = max((chars for chars, _ in texts), default=0)
    if sum(size for _, size in texts) <= room:
        return longest

    def cost(cap: int) -> float:
        return sum(
            size if chars <= cap else cap * size / max(1, chars) + _CUT_OVERHEAD
            for chars, size in texts
        )

    low, high = 0, longest
    while low < high:
        middle = (low + high + 1) // 2
        if cost(middle) <= room:
            low = middle
        else:
            high = middle - 1
    return low


def project_observation(
    value: object, *, admin: bool = False, budget: int | None = None
) -> tuple[dict[str, JsonValue], bool]:
    """Detach a bounded dictionary; every cut or unreadable member is marked in place.

    Args:
        value: The producer's facts, built only after the observer admitted them.
        admin: Whether the viewer may read scripts (credentials are never copied).
        budget: Bytes for the data; defaults to the event's bound minus its envelope.

    Returns:
        The copy and whether anything was cut, left out, masked or unreadable.
    """
    room = DEBUG_OBSERVATION_EVENT_BYTES - _ENVELOPE_BYTES if budget is None else budget
    measure = _Walk(admin, measuring=True)
    measure.walk(value)
    # Both passes take the same decisions in the same order, so the copy reads each
    # text's measured size by position instead of encoding it again.
    copy = _Walk(admin, measuring=False, room=room, texts=measure.texts)
    # The copy stops a container below _MIN_ROOM, and a long text's size is an
    # estimate: leave both as slack, or the last members (the question) would fall.
    slack = _MIN_ROOM + room // 100
    copy.cap = _allowance(measure.texts, room - measure.fixed - slack)
    result = copy.walk(value)
    if not isinstance(result, dict):
        return {}, True
    return result, copy.partial
