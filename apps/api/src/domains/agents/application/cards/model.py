"""What the card of an application operation is DECLARED with (ADR-410).

An application operation is approved on a canonical envelope — what stands
before, what stands after (``ApplicationActionDraftContent``). Its card used to
dump that envelope as JSON. A card is now a declaration, in data: which facts
of the envelope a person reads, under which words, which effects deserve a
sentence, and which paths are not for them, each with its reason. One engine
(:mod:`.engine`) reads every declaration; nothing here formats, compares or
localizes.
"""

from __future__ import annotations

from collections.abc import Callable, Mapping
from dataclasses import dataclass, field
from enum import StrEnum
from typing import TYPE_CHECKING

from src.domains.agents.display.icons import Icons
from src.domains.agents.drafts.card_spec import PreviewLine

if TYPE_CHECKING:
    from src.domains.agents.application.draft_models import ApplicationActionDraftContent

#: Formats an ISO instant in the reader's zone and language, ``""`` for nothing.
FormatInstant = Callable[[str | None], str]

#: Decides whether a consequence is said, from the value that carries it:
#: ``(whether the envelope holds the path, the value found there)``.
Condition = Callable[[bool, object], bool]


class Nature(StrEnum):
    """What an operation does to the thing its card names.

    The nature decides which side of the envelope a fact is read on, what a
    refusal is called (« Création annulée ») and what the card owes the person.
    """

    CREATE = "create"  # a thing that did not exist: the card shows it
    UPDATE = "update"  # a thing or a setting changes: the card shows old then new
    DELETE = "delete"  # a thing goes away: the card names what goes
    RUN = "run"  # an act is launched on a thing: the card names its target


class Kind(StrEnum):
    """How ONE value is put into words."""

    AUTO = "auto"  # a scalar or a list of scalars, read by its JSON type
    BLOCK = "block"  # a text: a row on one line, a block when it carries paragraphs
    PROSE = "prose"  # a text written in Markdown (an answer): its words, its marks removed
    MOMENT = "moment"  # an ISO instant, said in the reader's zone
    RECURRENCE = "recurrence"  # a recurrence, said by the one recurrence engine
    CHOICE = "choice"  # a closed value, said by the vocabulary ``Fact.choices`` names
    COUNT = "count"  # a number whose zero is not worth a row (a count, a weight)
    OPTION = "option"  # a switch whose « off » is not worth a row (« ask me first »)
    TALLY = "tally"  # a table of counts by kind (« Personnel (12), Relations (3) »)
    OWN = "own"  # a value its own domain already puts into words (``Fact.words``)


class Show(StrEnum):
    """When a fact is said."""

    ALWAYS = "always"  # whenever it holds a value
    CHANGED = "changed"  # only when the operation changes it


class Source(StrEnum):
    """Where a fact is read."""

    CHANGE = "change"  # on what stands before and after the operation
    COMMAND = "command"  # in the command itself: the words a launched act was asked with


@dataclass(frozen=True, slots=True)
class CardContext:
    """Whom a card is read by: their words, clock, language, zone, and who they are."""

    labels: Mapping[str, str]
    format_dt: FormatInstant
    language: str
    timezone: str
    #: The account reading it — the one the act runs for — as an envelope spells
    #: an id: what a domain naming people from the reader's side (« Moi »)
    #: compares with; None when nobody in particular reads (words tested alone).
    reader: str | None = None


#: A domain's own door putting one value into words for a reader.
OwnWords = Callable[[object, CardContext], str]


@dataclass(frozen=True, slots=True)
class Fact:
    """One fact a person reads on a card.

    Attributes:
        path: Where the value lives in the envelope, dotted from its root;
            ``items[*].title`` reads one value per item of a list.
        label: Key of the row's label in the card vocabulary.
        kind: How the value is put into words.
        show: When the fact is said.
        choices: For a choice or a tally, the name of the vocabulary: one the
            interface already names (``cards.vocabularies``), or the card's own.
        icon: The row's icon when the kind's own does not say it.
        zone: Path of the IANA zone the value's WALL times are kept in (a
            recurrence « at 19:00 »); that zone is named beside the words
            whenever it is not the reader's own (ADR-380).
        words: For ``Kind.OWN``, the domain's own door that puts the value
            into words; it raises ``ValueError`` on a value it cannot read.
        reads: For a value worded from SEVERAL of its leaves (a rule's measure,
            comparison and threshold), those leaves, relative to ``path``: the
            fact accounts for them alone. Empty, it accounts for its subtree.
        source: Where the fact is read (see :class:`Source`). A fact read in
            the command accounts for no change.
        asked: Path, in the command, of what the person asked this fact to
            become. A fact said only on a change is then said whenever the
            command names it: asked « high » and kept « medium » by the
            service, silence would read as agreement.
        nothing: The spelling an absent value stands for, read as any other
            value by the fact's kind: a setting never chosen follows another
            (« as my strategy »), a template never picked is the automatic
            choice. Unset, an absent value says nothing.
    """

    path: str
    label: str
    kind: Kind = Kind.AUTO
    show: Show = Show.ALWAYS
    choices: str | None = None
    icon: str | None = None
    zone: str | None = None
    words: OwnWords | None = None
    reads: tuple[str, ...] = ()
    source: Source = Source.CHANGE
    asked: str | None = None
    nothing: str | None = None


def said_when_true(held: bool, value: object) -> bool:
    """A switch that is, or will be, on."""
    return value is True


def said_when_false(held: bool, value: object) -> bool:
    """A switch the operation leaves off — never one the envelope does not name."""
    return held and value is False


def said_when_named(held: bool, value: object) -> bool:
    """A setting the operation names, whatever it sets it to."""
    return held


def said_for_a_series(held: bool, value: object) -> bool:
    """A recurrence that repeats: a single occurrence has no series to speak of."""
    return isinstance(value, Mapping) and value.get("freq") not in (None, "once")


def said_when_any(held: bool, value: object) -> bool:
    """A collection that holds something: a list with an item, a count above zero."""
    if isinstance(value, list):
        return bool(value)
    return said_when_positive(held, value)


def said_when_set(held: bool, value: object) -> bool:
    """A value the envelope holds, whatever it is (an existing copy, a name)."""
    return held and value is not None


def said_when_empty(held: bool, value: object) -> bool:
    """A list the envelope holds with nothing in it: a scope that selects no section."""
    return held and value == []


def said_when_one_is(*expected: object) -> Condition:
    """An effect tied to ONE thing of a list holding one of these values.

    Read field by field (``items[*].source_type``): a file that is missing
    (``False``), a document a source imported (``"drive"``). Equal values of
    another type never match: ``0`` is not ``False``.

    Args:
        expected: The values that have the effect, as the envelope spells them.

    Returns:
        The condition a :class:`Consequence` is declared with.
    """

    def condition(held: bool, value: object) -> bool:
        return isinstance(value, list) and any(
            type(item) is type(wanted) and item == wanted for item in value for wanted in expected
        )

    return condition


def said_when_nothing(held: bool, value: object) -> bool:
    """A thing the envelope names to say there is none: a scope with no single target."""
    return held and value is None


def said_when_positive(held: bool, value: object) -> bool:
    """A count with something to count — a switch is no count."""
    return isinstance(value, int | float) and not isinstance(value, bool) and value > 0


def said_when_it_is(expected: str | int) -> Condition:
    """An effect tied to ONE value of a closed set (a status, a way) or one count.

    Equal values of another type never match: ``0`` is not ``False``.

    Args:
        expected: The value that has the effect, as the envelope spells it.

    Returns:
        The condition a :class:`Consequence` is declared with.
    """

    def condition(held: bool, value: object) -> bool:
        return held and type(value) is type(expected) and value == expected

    return condition


@dataclass(frozen=True, slots=True)
class Consequence:
    """One short sentence saying an effect of the operation that no row shows.

    Attributes:
        label: Key of the sentence in the card vocabulary.
        path: Where the value that decides it lives; ``None`` for an effect
            the operation always has. The value itself is still owed: a
            consequence says an effect, it shows nothing.
        when: What that value must be for the sentence to be said.
        icon: The icon the sentence wears.
        changed_only: The effect follows a CHANGE of that value (a service that
            acts on what moved): never said of a value asked as it stands.
    """

    label: str
    path: str | None = None
    when: Condition = said_when_true
    icon: str = Icons.INFO
    changed_only: bool = False


@dataclass(frozen=True)
class View:
    """The declared card of ONE operation.

    Attributes:
        nature: What the operation does (see :class:`Nature`).
        family: Key of the family that gives the card its icon and emoji.
        facts: The facts read, in reading order.
        hidden: Paths that are not for the person, each with its reason — a
            path prefix covers its whole subtree.
        consequences: The effects no row shows, each said once, under the rows.
        flat: A settings patch: one row per setting, under the setting's own
            label; ``facts`` then declares only the settings read a way of
            their own (a time of day kept as minutes), the others by kind.
        interface_choices: For a flat view, whether a setting's values read as
            the settings interface names them. Opt-in: equal field names do not
            imply equal domains (an account's language is not a transcript's).
        consistent: A check the envelope must pass for the card to be drawn at
            all; a card whose sides disagree says it is unavailable.
        returned: What the act RETURNS that its result card reads, in the
            execution's values (a summary written, a test's verdict): said on a
            success alone, under the facts. Only what is declared is ever said —
            a returned secret never is (``drafts/result_channel``: ``CARD``).
    """

    nature: Nature
    family: str
    facts: tuple[Fact, ...] = ()
    hidden: Mapping[str, str] = field(default_factory=dict)
    consequences: tuple[Consequence, ...] = ()
    flat: bool = False
    interface_choices: bool = False
    consistent: Callable[[ApplicationActionDraftContent], bool] | None = None
    returned: tuple[Fact, ...] = ()


@dataclass(frozen=True, slots=True)
class CardReading:
    """What the engine read from one approved change.

    Attributes:
        lines: The facts, in words: what the card of the approval AND the card
            of its outcome both say.
        unaccounted: Every changed path that is neither a declared fact nor
            declared hidden: the caller shows it raw and counts it, never
            drops it.
        consequences: The effects the approval warns of. They belong to the
            confirmation card alone: said of an act that was refused or failed,
            a consequence would claim what did not happen.
    """

    lines: tuple[PreviewLine, ...]
    unaccounted: tuple[str, ...]
    consequences: tuple[PreviewLine, ...] = ()
