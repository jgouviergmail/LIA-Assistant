"""The one engine that reads a declared view against an approved change (ADR-410).

``read_card`` takes what stands before, what stands after and the operation's
declared :class:`~.model.View`, and returns three things:

- the facts a person reads — one line per declared fact that holds a value,
  the changed ones as « old → new », every value in the reader's words;
- what is OWED to them and nobody declared: every path the operation changes
  that is neither a fact nor declared hidden. The JSON card this replaces
  showed everything by construction; a declared card keeps that guarantee by
  accounting, never by trust — the caller shows such a path raw and counts it;
- the consequences the approval warns of, which the confirmation card alone
  states: an outcome says facts, never an effect that may not have happened.

A value nobody said how to read is refused (``ValueError``): the card is then
unavailable, never a dump.
"""

from __future__ import annotations

import json
import re
from collections.abc import Callable, Iterable, Mapping
from typing import Final, NamedTuple

from pydantic import ValidationError

from src.core.i18n_recurrence import get_recurrence_part
from src.core.recurrence import RecurrenceSpec, describe
from src.domains.agents.application.cards.model import (
    CardContext,
    CardReading,
    Consequence,
    Fact,
    Kind,
    Nature,
    Show,
    Source,
    View,
)
from src.domains.agents.application.setting_choices import setting_choices
from src.domains.agents.display.icons import Icons
from src.domains.agents.display.plain_text import markdown_to_plain_text
from src.domains.agents.drafts.card_spec import Block, Note, PreviewLine, Row

__all__ = [
    "ARROW",
    "KIND_ICONS",
    "OTHER_CHANGE",
    "SETTING_LABEL_PREFIX",
    "SWITCH_VOCABULARY",
    "WORD_NOTHING",
    "choice_words",
    "owed_row",
    "read_card",
    "read_returned",
]

#: Between the value an operation replaces and the one it sets: no language's own word.
ARROW: Final = " → "

#: What a cleared value reads as, in the card vocabulary.
WORD_NOTHING: Final = "card.word.nothing"
#: Under which label an undeclared change is shown, raw.
OTHER_CHANGE: Final = "card.other_change"
#: Where a declared vocabulary names one closed value: ``card.choice.<vocabulary>.<value>``.
CHOICE_PREFIX: Final = "card.choice."
#: Where a setting is labelled, by its own name (``core/i18n_application``).
SETTING_LABEL_PREFIX: Final = "application_field_"
#: The settings interface's own words for a switch (``setting_choices.json``).
SWITCH_VOCABULARY: Final = "__boolean__"

#: What NO card owes a person, by the leaf's own name, each with its reason.
#: Declared once and kept narrow: a reference that MOVES (``space_id``) is a
#: change like any other — only a thing's own ``id`` names nothing.
_NEVER_OWED: Final[tuple[tuple[re.Pattern[str], str], ...]] = (
    (re.compile(r"^id$"), "a thing's own identifier names nothing a person reads"),
    (re.compile(r"digest$"), "a proof the server compares, with nothing to read"),
    (re.compile(r"^(created|updated)_at$"), "bookkeeping, nobody's change"),
    (re.compile(r"(^|_)requested$"), "the act itself, which the card's title names"),
)

#: The icon a row wears when its fact declares none, by how its value is read.
KIND_ICONS: Final[Mapping[Kind, str]] = {
    Kind.AUTO: Icons.LABEL,
    Kind.BLOCK: Icons.TEXT,
    Kind.PROSE: Icons.TEXT,
    Kind.MOMENT: Icons.CALENDAR,
    Kind.RECURRENCE: Icons.SCHEDULE,
    Kind.CHOICE: Icons.LABEL,
    Kind.COUNT: Icons.LABEL,
    Kind.OPTION: Icons.CHECKBOX,
    Kind.TALLY: Icons.CHECKLIST,
    Kind.OWN: Icons.LABEL,
}

#: The kinds whose words may carry their own lines — a text, or what a domain
#: puts into words line by line (a template's sections): a block when they do.
_BLOCK_KINDS: Final = frozenset({Kind.BLOCK, Kind.PROSE, Kind.OWN})
_LIST_MARK: Final = "[*]"
_ZERO: Final = "0"
#: Past this many characters, old and new together, a changed text is no longer
#: read on one row: the card shows the new text whole.
_ONE_ROW_MAX: Final = 160


def read_card(
    view: View,
    before: Mapping[str, object],
    after: Mapping[str, object],
    context: CardContext,
    *,
    command: Mapping[str, object] | None = None,
) -> CardReading:
    """Read one operation's declared card against its approved change.

    Args:
        view: The operation's declaration.
        before: What stands before the operation.
        after: What stands after it.
        context: The reader's words, clock and language.
        command: The command the person approves, for the facts read in it.

    Returns:
        The facts, every changed path nobody declared, and the consequences
        the approval warns of.

    Raises:
        ValueError: A value has no declared reading, or does not hold what its
            declared kind reads.
        KeyError: A label the declaration names is not in the vocabulary.
    """
    facts = _setting_facts(view, after) if view.flat else view.facts
    sides = _Sides(before, after, command or {})
    lines = _lines(facts, view.nature, sides, context, say_unchanged=False)
    if not lines:
        # A card is never empty: with nothing changed, the values are still said.
        lines = _lines(facts, view.nature, sides, context, say_unchanged=True)
    # A flat view shows every key of the patch: nothing is left to account for.
    owed = () if view.flat else _unaccounted(view, before, after)
    return CardReading(
        lines=tuple(lines),
        unaccounted=owed,
        consequences=tuple(_consequences(view, before, after, context)),
    )


def read_returned(
    view: View, values: Mapping[str, object], context: CardContext
) -> tuple[PreviewLine, ...]:
    """What an act returned, in words: the view's declared reading of its values.

    Args:
        view: The operation's declared card.
        values: What the execution returned (``ApplicationExecutionOutcome.values``).
        context: The reader's words, clock and language.

    Returns:
        One line per declared returned fact that holds a value, in declared order;
        nothing at all for a view that declares none — an undeclared value, a
        token included, is never read.

    Raises:
        ValueError: A declared value does not hold what its kind reads.
        KeyError: A label the declaration names is not in the vocabulary.
    """
    sides = _Sides(values, values, {})
    return tuple(_lines(view.returned, Nature.CREATE, sides, context, say_unchanged=True))


def _setting_facts(view: View, after: Mapping[str, object]) -> tuple[Fact, ...]:
    """A settings patch: one fact per setting it names, under the setting's own label.

    A setting whose value needs a reading of its own (a time of day kept as
    minutes, a strategy nobody set) is the view's declared fact; every other
    one reads by its kind.
    """
    named = setting_choices() if view.interface_choices else {}
    declared = {fact.path: fact for fact in view.facts}
    return tuple(
        declared.get(name)
        or Fact(
            path=name,
            label=f"{SETTING_LABEL_PREFIX}{name}",
            kind=Kind.CHOICE if name in named else Kind.AUTO,
            choices=name if name in named else None,
        )
        for name in after
    )


class _Sides(NamedTuple):
    """The three trees a fact can be read in."""

    before: Mapping[str, object]
    after: Mapping[str, object]
    command: Mapping[str, object]


def _lines(
    facts: Iterable[Fact],
    nature: Nature,
    sides: _Sides,
    context: CardContext,
    *,
    say_unchanged: bool,
) -> list[PreviewLine]:
    lines: list[PreviewLine] = []
    for fact in facts:
        # What a launched act was asked with stands as the command says it: the
        # same on both sides, never a change.
        commanded = fact.source is Source.COMMAND
        before, after = (sides.command, sides.command) if commanded else (sides.before, sides.after)
        # What the person asked for is said even when it does not move.
        named = fact.asked is not None and _value_at(sides.command, fact.asked)[0]
        line = _line(fact, nature, before, after, context, say_unchanged=say_unchanged or named)
        if line is not None:
            lines.append(line)
    return lines


def _line(
    fact: Fact,
    nature: Nature,
    before: Mapping[str, object],
    after: Mapping[str, object],
    context: CardContext,
    *,
    say_unchanged: bool,
) -> PreviewLine | None:
    """One fact as a line, or nothing when it has nothing to say."""
    label = context.labels[fact.label]
    icon = fact.icon or KIND_ICONS[fact.kind]
    had, old_words = _side_words(fact, before, context)
    has, new_words = _side_words(fact, after, context)
    # A change needs BOTH sides to speak: an envelope may list, after, only what
    # moves, and a fact it leaves out still stands.
    if nature is Nature.UPDATE and had and has and old_words != new_words:
        return _changed_line(fact, label, icon, old_words, new_words, context)
    if nature is Nature.UPDATE and fact.show is Show.CHANGED and not say_unchanged:
        return None
    words = _standing_words(nature, old_words, new_words)
    if not words:
        return None
    # Only a text carrying its own paragraphs leaves the rows (the classic cards' rule).
    if fact.kind in _BLOCK_KINDS and "\n" in words:
        return Block(label, words, icon=icon)
    return Row(label, words, icon=icon)


def _changed_line(
    fact: Fact, label: str, icon: str, old_words: str, new_words: str, context: CardContext
) -> PreviewLine:
    """A changed fact: old then new on one row — a long text, whole as it will stand."""
    long_text = "\n" in old_words + new_words or len(old_words) + len(new_words) > _ONE_ROW_MAX
    if fact.kind in _BLOCK_KINDS and new_words and long_text:
        return Block(label, new_words, icon=icon)
    # A count that reaches zero, an option switched off: a change like any other,
    # whose « nothing » is spelled as what it is.
    if fact.kind is Kind.COUNT:
        nothing = _ZERO
    elif fact.kind is Kind.OPTION:
        nothing = choice_words(SWITCH_VOCABULARY, False, context)
    else:
        nothing = context.labels[WORD_NOTHING]
    return Row(label, f"{old_words or nothing}{ARROW}{new_words or nothing}", icon=icon)


def _side_words(fact: Fact, side: Mapping[str, object], context: CardContext) -> tuple[bool, str]:
    """Whether one side of the envelope speaks of a fact, and what it holds, in words."""
    held, value = _value_at(side, fact.path)
    if not held:
        return False, ""
    return True, _zoned(fact, _words(fact, value, context), side, context)


def _standing_words(nature: Nature, old_words: str, new_words: str) -> str:
    """What a fact that does not change reads as.

    A deletion names what goes; every other act names what is, or will be.
    """
    return (old_words or new_words) if nature is Nature.DELETE else (new_words or old_words)


def _zoned(fact: Fact, words: str, side: Mapping[str, object], context: CardContext) -> str:
    """Wall-time words, with the zone they are kept in when it is not the reader's own."""
    if not words or fact.zone is None:
        return words
    _held, zone = _value_at(side, fact.zone)
    if not isinstance(zone, str) or not zone or zone == context.timezone:
        return words
    return f"{words} ({zone})"


def _consequences(
    view: View,
    before: Mapping[str, object],
    after: Mapping[str, object],
    context: CardContext,
) -> list[PreviewLine]:
    """The effects no row shows, each said once, in declared order."""
    said: dict[str, PreviewLine] = {}
    for consequence in view.consequences:
        if consequence.label in said:
            continue
        if _is_said(consequence, view.nature, before, after):
            said[consequence.label] = Note(context.labels[consequence.label], icon=consequence.icon)
    return list(said.values())


def _is_said(
    consequence: Consequence,
    nature: Nature,
    before: Mapping[str, object],
    after: Mapping[str, object],
) -> bool:
    if consequence.path is None:
        return True
    if consequence.changed_only and _value_at(before, consequence.path) == _value_at(
        after, consequence.path
    ):
        return False
    # What a removal takes away stood before it; any other act is judged on what
    # will stand, or on what stood when the envelope does not restate it.
    held, value = _value_at(before if nature is Nature.DELETE else after, consequence.path)
    if not held:
        held, value = _value_at(before, consequence.path)
    return consequence.when(held, value)


def _words(fact: Fact, value: object, context: CardContext) -> str:
    """One value in the reader's words; ``""`` when it holds nothing and stands for nothing."""
    if _holds_nothing(value):
        if fact.nothing is None:
            return ""
        value = fact.nothing
    reader = _KIND_READERS.get(fact.kind)
    if reader is not None:
        return reader(fact, value, context)
    if isinstance(value, list):
        return enumerated((_scalar_words(fact, item, context) for item in value), context)
    return _scalar_words(fact, value, context)


def _own_words(fact: Fact, value: object, context: CardContext) -> str:
    """A value its own domain puts into words (``Fact.words``)."""
    if fact.words is None:
        raise ValueError(f"The value at {fact.path!r} names no door to word it")
    return fact.words(value, context)


def _option_words(fact: Fact, value: object, context: CardContext) -> str:
    """An option: the interface's « yes » when on; nothing when off, unworthy of a row."""
    if not isinstance(value, bool):
        raise ValueError(f"The option at {fact.path!r} is not a switch")
    return choice_words(SWITCH_VOCABULARY, True, context) if value else ""


def _moment_words(fact: Fact, value: object, context: CardContext) -> str:
    """An instant, through the reader's own formatter (their zone, their language)."""
    if not isinstance(value, str):
        raise ValueError(f"The instant at {fact.path!r} is not written as text")
    return context.format_dt(value)


def _scalar_words(fact: Fact, value: object, context: CardContext) -> str:
    if _holds_nothing(value):
        return ""
    if fact.kind is Kind.CHOICE:
        return choice_words(fact.choices or "", value, context)
    if isinstance(value, bool):
        return choice_words(SWITCH_VOCABULARY, value, context)
    if isinstance(value, float):
        return f"{value:g}"
    if isinstance(value, str | int):
        return str(value)
    raise ValueError(f"The value at {fact.path!r} is a structure with no declared reading")


def _spelling(value: object) -> str:
    """How a vocabulary spells a closed value: a switch is ``true`` or ``false``."""
    return str(value).lower() if isinstance(value, bool) else str(value)


def choice_words(vocabulary: str, value: object, context: CardContext) -> str:
    """A closed value in the reader's words; one nobody named keeps its spelling.

    A vocabulary lives in ONE store: the interface's own words where the
    interface names the value (never re-translated), the card's words otherwise.
    The one door a view composing several values into a sentence reads them by.

    Args:
        vocabulary: The vocabulary's name (``Fact.choices``).
        value: The closed value, as the envelope spells it.
        context: The reader.

    Returns:
        The value's words.
    """
    spelling = _spelling(value)
    interface = setting_choices().get(vocabulary)
    if interface is not None:
        return interface.get(context.language, {}).get(spelling, spelling)
    return context.labels.get(f"{CHOICE_PREFIX}{vocabulary}.{spelling}", spelling)


def _count_words(fact: Fact, value: object, context: CardContext) -> str:
    """A count or a weight; ``""`` for zero, which is not worth a row on its own."""
    if isinstance(value, bool) or not isinstance(value, int | float):
        raise ValueError(f"The count at {fact.path!r} is not a number")
    return f"{value:g}" if value else ""


def enumerated(words: Iterable[str], context: CardContext) -> str:
    """Several values as the reader's language enumerates them (« a, b »; « 甲、乙 »).

    The one declared separator; the door a view composing a list reads by.
    Empty words are left out.

    Args:
        words: The values, in words, in reading order.
        context: The reader.

    Returns:
        One enumeration.
    """
    return get_recurrence_part("list_separator", context.language).join(filter(None, words))


def _tally_words(fact: Fact, value: object, context: CardContext) -> str:
    """A table of counts by kind, each kind in its vocabulary's words; an empty kind is left out."""
    if not isinstance(value, Mapping) or not all(type(count) is int for count in value.values()):
        raise ValueError(f"The tally at {fact.path!r} is not a table of counts")
    return enumerated(
        (
            f"{choice_words(fact.choices or '', kind, context)} ({count})"
            for kind, count in value.items()
            if count
        ),
        context,
    )


def _recurrence_words(fact: Fact, value: object, context: CardContext) -> str:
    """A recurrence in words; a single occurrence adds nothing to its own date."""
    try:
        spec = RecurrenceSpec.model_validate(value)
    except ValidationError as error:
        raise ValueError(f"The recurrence at {fact.path!r} is one the card cannot read") from error
    return "" if spec.freq == "once" else describe(spec, context.language)


def _prose_words(fact: Fact, value: object, context: CardContext) -> str:
    """A text written in Markdown, as its words: the one flattening door, lines kept."""
    if not isinstance(value, str):
        raise ValueError(f"The prose at {fact.path!r} is not a text")
    return markdown_to_plain_text(value)


#: How a value of each kind that is not a plain scalar is put into words.
_KIND_READERS: Final[Mapping[Kind, Callable[[Fact, object, CardContext], str]]] = {
    Kind.PROSE: _prose_words,
    Kind.OWN: _own_words,
    Kind.RECURRENCE: _recurrence_words,
    Kind.TALLY: _tally_words,
    Kind.COUNT: _count_words,
    Kind.OPTION: _option_words,
    Kind.MOMENT: _moment_words,
}


def _holds_nothing(value: object) -> bool:
    if isinstance(value, list):
        return all(_holds_nothing(item) for item in value)
    return value is None or value == "" or value == {}


def _value_at(tree: object, path: str) -> tuple[bool, object]:
    """The value a path names, and whether the tree holds that path at all."""
    node = tree
    for part in path.split("."):
        name = part.removesuffix(_LIST_MARK)
        if isinstance(node, list):
            node = _of_each(node, name)
            continue
        if node is None:
            # The side says the thing itself is not there (not created yet, or
            # gone): it speaks of the path, and holds nothing at it.
            return True, None
        if not isinstance(node, Mapping) or name not in node:
            return False, None
        node = node[name]
    return True, node


def _of_each(things: list[object], name: str) -> list[object]:
    """One value per thing of a list, through any list nested in it."""
    values: list[object] = []
    for thing in things:
        if isinstance(thing, list):
            values.extend(_of_each(thing, name))
        elif isinstance(thing, Mapping):
            values.append(thing.get(name))
    return values


def _leaves(value: object, path: str = "") -> dict[str, object]:
    """Every leaf of a tree by its path; a list of things is read field by field."""
    if isinstance(value, Mapping):
        found: dict[str, object] = {}
        for key, item in value.items():
            found.update(_leaves(item, f"{path}.{key}" if path else str(key)))
        return found
    if isinstance(value, list) and value and all(isinstance(item, Mapping) for item in value):
        fields: dict[str, list[object]] = {}
        for item in value:
            for sub, leaf in _leaves(item, f"{path}{_LIST_MARK}").items():
                fields.setdefault(sub, []).append(leaf)
        return dict(fields)
    return {path: value}


def _unaccounted(
    view: View, before: Mapping[str, object], after: Mapping[str, object]
) -> tuple[str, ...]:
    """Every path the operation changes that is neither a fact nor declared hidden."""
    if view.nature is Nature.DELETE:
        # A deletion owes the name of what goes, which its facts give.
        return ()
    old, new = _leaves(before), _leaves(after)
    prefixes = _declared_prefixes(view)
    return tuple(
        path
        for path in sorted(set(old) | set(new))
        if _changes(path, old, new, after) and not _is_declared(path, prefixes)
    )


def _declared_prefixes(view: View) -> list[str]:
    """Every path a view answers for: its facts' own, and the ones it declares hidden."""
    declared = [path for fact in view.facts for path in _accounted_by(fact)] + list(view.hidden)
    # The zone a fact's wall times are kept in is accounted for by that fact: it
    # is said beside the words whenever it is not the reader's own, and adds
    # nothing otherwise (``_zoned``).
    declared += [fact.zone for fact in view.facts if fact.zone is not None]
    return [path.replace(_LIST_MARK, "") for path in declared]


def _changes(
    path: str, old: Mapping[str, object], new: Mapping[str, object], after: Mapping[str, object]
) -> bool:
    """Whether the operation changes one leaf."""
    was, now = old.get(path), new.get(path)
    if was == now or (_holds_nothing(was) and _holds_nothing(now)):
        return False
    # The after side lists what the operation sets: what it does not restate
    # stands. Clearing is said by an explicit nothing.
    return path in new or _value_at(after, path)[0]


def _accounted_by(fact: Fact) -> list[str]:
    """The changed paths one fact answers for."""
    if fact.source is Source.COMMAND:
        return []  # read in the command: it accounts for no change
    if fact.reads:
        return [f"{fact.path}.{leaf}" for leaf in fact.reads]
    return [fact.path]


def owed_row(
    path: str,
    before: Mapping[str, object],
    after: Mapping[str, object],
    context: CardContext,
) -> Row:
    """An undeclared change, shown raw rather than dropped.

    The safety net of an incomplete declaration: the tests hold every known
    envelope declared, this keeps an unknown one whole — in the former card's
    own form, for that one value.

    Args:
        path: The changed path nobody declared.
        before: What stands before the operation.
        after: What stands after it.
        context: The reader's words.

    Returns:
        A row naming the field as the envelope spells it, then its two values.
    """
    _had, old = _value_at(before, path)
    _has, new = _value_at(after, path)
    nothing = context.labels[WORD_NOTHING]
    leaf = path.replace(_LIST_MARK, "").rsplit(".", 1)[-1]
    return Row(
        context.labels[OTHER_CHANGE],
        f"{leaf} = {_raw(old) or nothing}{ARROW}{_raw(new) or nothing}",
        icon=Icons.INFO,
    )


def _raw(value: object) -> str:
    if _holds_nothing(value):
        return ""
    return value if isinstance(value, str) else json.dumps(value, ensure_ascii=False)


def _is_declared(path: str, prefixes: list[str]) -> bool:
    plain = path.replace(_LIST_MARK, "")
    leaf = plain.rsplit(".", 1)[-1]
    if any(pattern.search(leaf) for pattern, _reason in _NEVER_OWED):
        return True
    return any(plain == prefix or plain.startswith(f"{prefix}.") for prefix in prefixes)
