"""The declarations an answer appends, read and removed whatever envelope they arrive in.

The answering model appends machine declarations after its answer: the psyche
self-report ``<psyche_eval …/>``, the tone register ``<lia_tone …/>`` (ADR-253) and,
in a routine told to notify only of something new, ``<lia_nothing_new/>``. Nothing
a person reads or hears may carry them: neither the token stream
(``streaming/machine_tags.py``) nor the stored answer (the response node).

Measured 2026-12-11 and 2026-12-13 (dev, exchange history and Loki): the model
sometimes garbles the ENVELOPE, not the attributes — ``psyche_eval valence="…" …/>``
with its « < » lost, twice, then a JSON object ``{"valence":0.0,"arousal":0.3,…}``.
Recognised by its exact opening alone, the self-report reached the screen, the
stored message and the exchange history, and the turn's appraisal was lost.
ADR-253 already said a malformed marker is cleaned anyway; this module holds it
whatever part of the marker was garbled, for every declaration, from ONE registry.

Two readings, the same for the stream and the stored answer:

- **a canonical tag**, wherever it stands, from its opening to its first « > » — or
  to the end when none comes: exactly the span the token stream removes;
- **a garbled declaration**: a line at the END of the answer — followed only by
  blank lines and other declarations — that is NOTHING but one declaration: an
  optional envelope (``<``, ``{``, ``[``), optionally its name, its attributes as
  key/value pairs in any common syntax, and nothing else. A line carrying other
  words, a line in the middle of the answer, a code block, a JSON with a key no
  declaration knows: prose, never touched — a sweep that eats prose is worse than
  one that misses a tag.

Whoever reads a declaration reads its attributes (:func:`declared_attributes`: the
LAST closed reading decides, an earlier one is a quotation). What the model left
that merely LOOKS like a declaration is said (:func:`suspected_declarations`),
never removed. Every reading is linear in the text it reads (ADR-326).
"""

from __future__ import annotations

import bisect
import json
import re
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from enum import Enum
from types import MappingProxyType
from typing import Final, Literal

from src.core.constants import (
    ANSWER_DECLARATION_LINE_MAX_CHARS,
    ANSWER_DECLARATION_PROBE_MAX_CHARS,
    ANSWER_DECLARATION_SUSPECT_TAIL_CHARS,
)
from src.domains.agents.expressivity.annotation import TONE_ATTRIBUTES, TONE_TAG_NAME
from src.domains.agents.services.nothing_new import NOTHING_NEW_TAG_NAME
from src.domains.psyche.constants import PSYCHE_EVAL_ATTRIBUTES, PSYCHE_EVAL_TAG_NAME

#: How a declaration reached the answer: its canonical tag, or an envelope repaired
#: — a tag spelled otherwise (``tag``), a JSON-like object (``object``), a bracketed
#: list (``list``) or no envelope at all (``bare``).
DeclarationForm = Literal["canonical", "tag", "object", "list", "bare"]

_FORM_BY_OPENER: Final[dict[str, DeclarationForm]] = {
    "<": "tag",
    "{": "object",
    "[": "list",
    "": "bare",
}


@dataclass(frozen=True, slots=True)
class AnswerDeclaration:
    """One declaration the answering model may append after its answer.

    Attributes:
        name: The tag's name, as its canonical opening writes it.
        vocabulary: Every attribute it may carry; empty for a bare declaration.
        shape: Its skeleton, as the placement instruction lists it.
    """

    name: str
    vocabulary: frozenset[str]
    shape: str

    @property
    def marker(self) -> str:
        """The canonical tag's opening, as the token stream recognises it."""
        return f"<{self.name}"


#: Every declaration an answer may append, in the order the prompt asks for them.
#: A declaration the model is taught to write is registered here, or its reader
#: sees it typed out.
ANSWER_DECLARATIONS: Final[tuple[AnswerDeclaration, ...]] = (
    AnswerDeclaration(
        PSYCHE_EVAL_TAG_NAME, PSYCHE_EVAL_ATTRIBUTES, f"<{PSYCHE_EVAL_TAG_NAME} .../>"
    ),
    AnswerDeclaration(TONE_TAG_NAME, TONE_ATTRIBUTES, f"<{TONE_TAG_NAME} .../>"),
    AnswerDeclaration(NOTHING_NEW_TAG_NAME, frozenset(), f"<{NOTHING_NEW_TAG_NAME}/>"),
)


@dataclass(frozen=True, slots=True)
class DeclarationReading:
    """One declaration found in an answer.

    Attributes:
        name: The registered declaration it is.
        attributes: Its attributes, keys in lower case, values as written.
        raw: The text removed for it.
        closed: Whether it was complete — a canonical tag that reached its « > »;
            a garbled line is always whole. Only a closed reading is read.
        form: Its canonical tag, or the envelope repaired.
    """

    name: str
    attributes: Mapping[str, str]
    raw: str
    closed: bool
    form: DeclarationForm


def _fold(name: str) -> str:
    """A name as its garbled spellings share it: lower case, no « _ » nor « - »."""
    return name.lower().replace("_", "").replace("-", "")


_BY_NAME: Final[dict[str, AnswerDeclaration]] = {d.name: d for d in ANSWER_DECLARATIONS}
_BY_FOLDED_NAME: Final[dict[str, AnswerDeclaration]] = {
    _fold(d.name): d for d in ANSWER_DECLARATIONS
}
_KEYS: Final[frozenset[str]] = frozenset().union(*(d.vocabulary for d in ANSWER_DECLARATIONS))

#: A canonical tag: its opening, wherever it stands, then up to its first « > » —
#: or to the end when none comes. The token stream removes this very span.
_CANONICAL: Final[re.Pattern[str]] = re.compile(
    "<(" + "|".join(re.escape(d.name) for d in ANSWER_DECLARATIONS) + ")[^>]*>?",
    re.IGNORECASE,
)

_IDENTIFIER: Final = r"[A-Za-z_][A-Za-z0-9_]*+"
_PAIR_BODY: Final = (
    rf"""(?:"(?P<dkey>{_IDENTIFIER})"|'(?P<skey>{_IDENTIFIER})'|(?P<key>{_IDENTIFIER}))"""
    r"""\s*+[:=]\s*+"""
    r"""(?:"(?P<dvalue>[^"\n]*+)"|'(?P<svalue>[^'\n]*+)'|(?P<bare>[^\s,"'{}\[\]<>/]++))"""
)
#: One attribute anywhere in a canonical tag (its junk is ignored, as it always was).
_PAIR: Final[re.Pattern[str]] = re.compile(_PAIR_BODY)
#: One attribute at a position of a garbled line, its separator included: nothing
#: may stand between two attributes but spaces and one comma.
_PAIR_AT: Final[re.Pattern[str]] = re.compile(r"\s*+,?\s*+" + _PAIR_BODY)
_NAME_AT: Final[re.Pattern[str]] = re.compile(r"[A-Za-z_][A-Za-z0-9_-]*+")
_CLOSING_NAME_AT: Final[re.Pattern[str]] = re.compile(r"</\s*+([A-Za-z][A-Za-z0-9_-]*+)\s*+>")
_TRAILING_CLOSING_NAME: Final[re.Pattern[str]] = re.compile(
    r"</\s*+([A-Za-z][A-Za-z0-9_-]*+)\s*+>\s*+\Z"
)
_CLOSERS: Final[tuple[str, ...]] = ("/>", ">", "/", "}", "]")


def _pair_key(pair: re.Match[str]) -> str:
    return (pair.group("dkey") or pair.group("skey") or pair.group("key")).lower()


def _pair_value(pair: re.Match[str]) -> str:
    for group in ("dvalue", "svalue", "bare"):
        value = pair.group(group)
        if value is not None:
            return value
    return ""


# =============================================================================
# The start of a line: what the stream can decide before the line ends
# =============================================================================


class LineVerdict(Enum):
    """What the start of a line says about it."""

    UNDECIDED = "undecided"
    CANDIDATE = "candidate"
    PROSE = "prose"


_SPACES: Final = frozenset(" \t\r")
_ASCII_LETTERS: Final = frozenset("abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ")
_TOKEN_STARTS: Final = _ASCII_LETTERS | {"_"}
_TOKEN_CHARS: Final = _TOKEN_STARTS | frozenset("0123456789-")
_CLOSING_NAME_CHARS: Final = _ASCII_LETTERS | frozenset("0123456789-")
#: No registered name or attribute is longer, whatever « _ » and « - » it is written with.
_TOKEN_MAX_CHARS: Final = 32


def _may_become(token: str, *, names_only: bool) -> bool:
    """Whether ``token``, read so far, may still become a declaration's name or attribute."""
    folded = _fold(token)
    if any(name.startswith(folded) for name in _BY_FOLDED_NAME):
        return True
    return not names_only and any(key.startswith(token.lower()) for key in _KEYS)


class LineProbe:
    """Reads the START of one line until it can say whether the line may be a declaration.

    After spaces and closing tags, the line's first token decides: an envelope
    (``<`` then a declaration's name; ``{`` or ``[`` then a name or an attribute,
    quoted or not), a declaration's name, or an attribute followed by « : » or « = ».
    The verdict depends on that token alone and is final once given, so the token
    stream holds a line no longer than it takes to read its first token, and the
    stored answer reads a whole line through this same probe: a line it removes was
    never released by the stream. At most ``ANSWER_DECLARATION_PROBE_MAX_CHARS``
    characters are read; a line undecided by then is prose.
    """

    def __init__(self) -> None:
        self._verdict = LineVerdict.UNDECIDED
        self._state = "lead"
        self._read = 0
        self._kept_end = 0
        self._opener = ""
        self._quote = ""
        self._token: list[str] = []
        self._handlers: dict[str, Callable[[str], None]] = {
            "lead": self._lead,
            "lt": self._lt,
            "closing": self._closing,
            "closing_name": self._closing_name,
            "closing_space": self._closing_space,
            "opened": self._opened,
            "quoted": self._quoted,
            "token": self._in_token,
            "after_key": self._after_key,
        }

    @property
    def verdict(self) -> LineVerdict:
        """The verdict so far."""
        return self._verdict

    @property
    def kept_end(self) -> int:
        """Where the line's first significant token starts: what precedes it — spaces
        and closing tags — stays in the answer whatever the line turns out to be."""
        return self._kept_end

    def feed(self, text: str) -> LineVerdict:
        """Read more of the line.

        Args:
            text: The next characters of the line, without its line break.

        Returns:
            The verdict so far; once decided, it never changes.
        """
        for character in text:
            if self._verdict is not LineVerdict.UNDECIDED:
                break
            if self._read >= ANSWER_DECLARATION_PROBE_MAX_CHARS:
                self._verdict = LineVerdict.PROSE
                break
            self._handlers[self._state](character)
            self._read += 1
        return self._verdict

    def finish(self) -> LineVerdict:
        """The line ended: a name read whole is a declaration's, anything undecided is prose.

        Returns:
            The final verdict, never ``UNDECIDED``.
        """
        if self._verdict is LineVerdict.UNDECIDED:
            ended_on_a_name = self._state == "token" and self._token_is_name()
            self._verdict = LineVerdict.CANDIDATE if ended_on_a_name else LineVerdict.PROSE
        return self._verdict

    def _prose(self) -> None:
        self._verdict = LineVerdict.PROSE

    def _lead(self, character: str) -> None:
        if character in _SPACES:
            return
        self._kept_end = self._read
        if character == "<":
            self._state = "lt"
        elif character in "{[":
            self._opener, self._state = character, "opened"
        elif character in _TOKEN_STARTS:
            self._start_token(character)
        else:
            self._prose()

    def _lt(self, character: str) -> None:
        if character == "/":
            self._state = "closing"
            return
        self._opener, self._state = "<", "opened"
        self._opened(character)

    def _closing(self, character: str) -> None:
        if character in _ASCII_LETTERS:
            self._state = "closing_name"
        else:
            self._prose()

    def _closing_name(self, character: str) -> None:
        if character in _CLOSING_NAME_CHARS:
            return
        if character in _SPACES:
            self._state = "closing_space"
        elif character == ">":
            self._state = "lead"
        else:
            self._prose()

    def _closing_space(self, character: str) -> None:
        if character == ">":
            self._state = "lead"
        elif character not in _SPACES:
            self._prose()

    def _opened(self, character: str) -> None:
        if character in _SPACES:
            return
        if character in "\"'" and self._opener != "<":
            self._quote, self._state, self._token = character, "quoted", []
        elif character in _TOKEN_STARTS:
            self._start_token(character)
        else:
            self._prose()

    def _quoted(self, character: str) -> None:
        if character == self._quote and self._token:
            token = "".join(self._token)
            known = _fold(token) in _BY_FOLDED_NAME or token.lower() in _KEYS
            self._verdict = LineVerdict.CANDIDATE if known else LineVerdict.PROSE
        elif character in (_TOKEN_CHARS if self._token else _TOKEN_STARTS):
            self._grow_token(character)
        else:
            self._prose()

    def _start_token(self, character: str) -> None:
        self._state, self._token = "token", []
        self._grow_token(character)

    def _grow_token(self, character: str) -> None:
        self._token.append(character)
        token = "".join(self._token)
        if len(token) > _TOKEN_MAX_CHARS or not _may_become(token, names_only=self._opener == "<"):
            self._prose()

    def _token_is_name(self) -> bool:
        return _fold("".join(self._token)) in _BY_FOLDED_NAME

    def _in_token(self, character: str) -> None:
        if character in _TOKEN_CHARS:
            self._grow_token(character)
        elif self._token_is_name():
            self._verdict = LineVerdict.CANDIDATE
        elif self._opener != "<" and "".join(self._token).lower() in _KEYS:
            self._state = "after_key"
            self._after_key(character)
        else:
            self._prose()

    def _after_key(self, character: str) -> None:
        if character in _SPACES:
            return
        self._verdict = LineVerdict.CANDIDATE if character in ":=" else LineVerdict.PROSE


# =============================================================================
# A whole line
# =============================================================================


@dataclass(frozen=True, slots=True)
class DeclarationLine:
    """A line read as a declaration whose envelope was garbled.

    Attributes:
        kept: What precedes the declaration on its line (spaces, closing tags): it
            stays in the answer.
        reading: The declaration.
    """

    kept: str
    reading: DeclarationReading


def read_declaration_line(line: str) -> DeclarationLine | None:
    """Read one line as a declaration whose envelope the model garbled.

    Args:
        line: One line of an answer, without its line break.

    Returns:
        The declaration, or None when the line is anything else — prose, a code
        line, a JSON with a key no declaration knows, a line over the bound.
    """
    if len(line) > ANSWER_DECLARATION_LINE_MAX_CHARS:
        return None
    probe = LineProbe()
    probe.feed(line)
    if probe.finish() is not LineVerdict.CANDIDATE:
        return None
    reading = _read_body(line[probe.kept_end :].rstrip())
    return None if reading is None else DeclarationLine(line[: probe.kept_end], reading)


def _skip_spaces(text: str, position: int) -> int:
    while position < len(text) and text[position].isspace():
        position += 1
    return position


def _read_body(body: str) -> DeclarationReading | None:
    """Read a line's declaration from its first significant token to its end."""
    opener = body[0] if body[:1] in ("<", "{", "[") else ""
    form = _FORM_BY_OPENER[opener]
    if opener == "{":
        read_as_json = _read_json(body)
        if read_as_json is not None:
            return _accept(*read_as_json, raw=body, form=form)
    position = _skip_spaces(body, len(opener))
    name: str | None = None
    token = _NAME_AT.match(body, position)
    if token is not None and _fold(token.group()) in _BY_FOLDED_NAME:
        name = _BY_FOLDED_NAME[_fold(token.group())].name
        position = _skip_spaces(body, token.end())
        if body.startswith(":", position):
            position = _skip_spaces(body, position + 1)
    elif opener == "<":
        return None
    attributes: dict[str, str] = {}
    while (pair := _PAIR_AT.match(body, position)) is not None:
        attributes[_pair_key(pair)] = _pair_value(pair)
        position = pair.end()
    position = _read_closers(body, _skip_spaces(body, position))
    closing = _CLOSING_NAME_AT.match(body, position)
    if closing is not None:
        closing_declaration = _BY_FOLDED_NAME.get(_fold(closing.group(1)))
        if closing_declaration is None or name not in (None, closing_declaration.name):
            return None
        name = closing_declaration.name
        position = _skip_spaces(body, closing.end())
    if position != len(body):
        return None
    return _accept(name, attributes, raw=body, form=form)


def _read_closers(body: str, position: int) -> int:
    """Skip a trailing comma and the envelope's closer, if any."""
    if body.startswith(",", position):
        position = _skip_spaces(body, position + 1)
    for closer in _CLOSERS:
        if body.startswith(closer, position):
            return _skip_spaces(body, position + len(closer))
    return position


def _read_json(body: str) -> tuple[str | None, dict[str, str]] | None:
    """Read a JSON object, wrapped under a declaration's name or closed by its closing tag."""
    hint: str | None = None
    closing = _TRAILING_CLOSING_NAME.search(body)
    if closing is not None:
        declaration = _BY_FOLDED_NAME.get(_fold(closing.group(1)))
        if declaration is None:
            return None
        hint, body = declaration.name, body[: closing.start()]
    try:
        value = json.loads(body)
    except ValueError, RecursionError:
        # Not JSON — or nested deeper than any declaration: read as pairs, or refused.
        return None
    if not isinstance(value, dict):
        return None
    if len(value) == 1:
        ((key, inner),) = value.items()
        wrapper = _BY_FOLDED_NAME.get(_fold(str(key)))
        if wrapper is not None and isinstance(inner, dict):
            if hint not in (None, wrapper.name):
                return None
            return wrapper.name, _attributes_of(inner)
    return hint, _attributes_of(value)


def _attributes_of(value: dict[object, object]) -> dict[str, str]:
    return {str(key).lower(): _attribute_text(item) for key, item in value.items()}


def _attribute_text(value: object) -> str:
    """An attribute's value as a tag would have written it (``a:0.3,b:0.2`` for a list)."""
    if isinstance(value, bool):
        return "true" if value else "false"
    if value is None:
        return ""
    if isinstance(value, dict):
        return ",".join(f"{key}:{_attribute_text(item)}" for key, item in value.items())
    if isinstance(value, list):
        return ",".join(
            (
                ":".join(_attribute_text(part) for part in item)
                if isinstance(item, list)
                else _attribute_text(item)
            )
            for item in value
        )
    return str(value)


def _accept(
    name: str | None, attributes: dict[str, str], *, raw: str, form: DeclarationForm
) -> DeclarationReading | None:
    """The declaration a garbled line is, or None when it is none of them alone.

    Named, every attribute must be the name's. Unnamed, at least two attributes,
    all of them ONE declaration's: a single attribute, or a mix of two
    vocabularies, is too little to tell a declaration from a person's data.
    """
    if name is not None:
        declaration = _BY_NAME[name]
        if not attributes.keys() <= declaration.vocabulary:
            return None
    else:
        owners = [
            candidate
            for candidate in ANSWER_DECLARATIONS
            if candidate.vocabulary and attributes.keys() <= candidate.vocabulary
        ]
        if len(attributes) < 2 or len(owners) != 1:
            return None
        declaration = owners[0]
    return DeclarationReading(
        name=declaration.name,
        attributes=MappingProxyType(dict(attributes)),
        raw=raw,
        closed=True,
        form=form,
    )


# =============================================================================
# A whole answer
# =============================================================================


def split_declarations(content: str) -> tuple[str, tuple[DeclarationReading, ...]]:
    """Remove every declaration from an answer, and say what each declared.

    Args:
        content: The model's answer, declarations included.

    Returns:
        ``(answer, readings)``: the answer without any declaration — stripped when
        one was removed, returned as written otherwise — and the declarations in
        the order they stood.
    """
    if not content:
        return content, ()
    found: list[tuple[int, DeclarationReading]] = []
    pieces: list[str] = []
    removed_at: list[int] = []
    removed_before: list[int] = [0]
    cursor = visible = 0
    for match in _CANONICAL.finditer(content):
        pieces.append(content[cursor : match.start()])
        visible += match.start() - cursor
        removed_at.append(visible)
        removed_before.append(removed_before[-1] + match.end() - match.start())
        found.append((match.start(), _canonical_reading(match)))
        cursor = match.end()
    pieces.append(content[cursor:])
    text, garbled = _take_trailing_lines("".join(pieces))
    for offset, reading in garbled:
        # Back to the answer as written: a canonical tag removed at the same place
        # stood before the line.
        found.append((offset + removed_before[bisect.bisect_right(removed_at, offset)], reading))
    if not found:
        return content, ()
    found.sort(key=lambda item: item[0])
    return text.strip(), tuple(reading for _, reading in found)


def _canonical_reading(match: re.Match[str]) -> DeclarationReading:
    raw = match.group()
    name = _BY_NAME[match.group(1).lower()].name
    closed = raw.endswith(">")
    attribute_text = raw[1 + len(name) : ANSWER_DECLARATION_LINE_MAX_CHARS] if closed else ""
    attributes = {_pair_key(pair): _pair_value(pair) for pair in _PAIR.finditer(attribute_text)}
    return DeclarationReading(
        name=name,
        attributes=MappingProxyType(attributes),
        raw=raw,
        closed=closed,
        form="canonical",
    )


def _take_trailing_lines(text: str) -> tuple[str, list[tuple[int, DeclarationReading]]]:
    """Remove the garbled declarations that end the answer.

    Walks up from the last line: blank lines and declaration lines trail the
    answer; the first other line is the answer's end. A declaration preceded on its
    line by closing tags ends the walk too — those tags are the answer's.
    """
    lines = text.split("\n")
    starts = [0]
    for line in lines[:-1]:
        starts.append(starts[-1] + len(line) + 1)
    found: list[tuple[int, DeclarationReading]] = []
    for index in range(len(lines) - 1, -1, -1):
        line = lines[index]
        if not line.strip():
            continue
        declaration = read_declaration_line(line)
        if declaration is None:
            break
        found.append((starts[index] + len(declaration.kept), declaration.reading))
        lines[index] = declaration.kept.rstrip()
        if declaration.kept.strip():
            break
    if not found:
        return text, []
    return "\n".join(lines), found


def declared_attributes(
    readings: tuple[DeclarationReading, ...], name: str
) -> Mapping[str, str] | None:
    """The attributes a declaration declared: its LAST closed reading's.

    The instructions place every declaration after the answer, so an earlier
    reading is a quotation — a self-documenting assistant writes one the moment a
    person asks about the tag.

    Args:
        readings: What :func:`split_declarations` found.
        name: The declaration's name.

    Returns:
        Its attributes, possibly empty; None when it was not declared.
    """
    for reading in reversed(readings):
        if reading.name == name and reading.closed:
            return reading.attributes
    return None


_SUSPECT_PATTERNS: Final[tuple[tuple[AnswerDeclaration, re.Pattern[str]], ...]] = tuple(
    (
        declaration,
        re.compile(
            r"(?<![A-Za-z0-9_])[\"']?("
            + "|".join(sorted(declaration.vocabulary, key=len, reverse=True))
            + r")[\"']?\s*[:=]",
            re.IGNORECASE,
        ),
    )
    for declaration in ANSWER_DECLARATIONS
    if declaration.vocabulary
)


def suspected_declarations(content: str) -> tuple[str, ...]:
    """The declarations a cleaned answer still seems to carry near its end.

    Read to be SAID, never to remove: a declaration inside the answer's container
    or followed by prose is left in place (removing it would risk a person's own
    text), and this is how it stays visible to whoever watches the logs.

    Args:
        content: An answer after :func:`split_declarations`.

    Returns:
        The names of the declarations whose name, or two of whose attributes,
        appear in the answer's last ``ANSWER_DECLARATION_SUSPECT_TAIL_CHARS``.
    """
    tail = content[-ANSWER_DECLARATION_SUSPECT_TAIL_CHARS:]
    folded_tail = _fold(tail)
    suspected = [
        declaration.name
        for declaration in ANSWER_DECLARATIONS
        if _fold(declaration.name) in folded_tail
    ]
    for declaration, pattern in _SUSPECT_PATTERNS:
        keys = {match.group(1).lower() for match in pattern.finditer(tail)}
        if len(keys) >= 2 and declaration.name not in suspected:
            suspected.append(declaration.name)
    return tuple(name for name in _BY_NAME if name in suspected)
