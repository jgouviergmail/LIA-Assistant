"""Where a pending draft could go instead, and what a correction that names a place does.

A new event's card names its calendar, and the person may answer « put it in my own ». The
model that rewrites the draft only NAMES a calendar: the ids are the server's, read once when
the card was prepared (ADR-132, amendment 2026-12-25), and an event goes to one of them or
stays where it was — said, never guessed.

Those places travel BESIDE the draft, never in its content: the content is what an approval
is the approval of (``effects/digest``), and a calendar renamed meanwhile changes nothing of
what the person approved.
"""

from __future__ import annotations

from collections.abc import Callable, Iterable, Mapping, Sequence
from dataclasses import dataclass
from typing import Any, Final

from pydantic import BaseModel, ConfigDict, Field

from src.core.i18n_hitl import HitlMessages
from src.core.text_clip import clip_spelled, one_line
from src.domains.agents.draft_source import SOURCE_TARGET_FIELD, redirected_destination
from src.domains.connectors.preferences.resolver import preference_key
from src.domains.shared.markdown_literal import markdown_data_literal

#: Where a tool output and a pending draft hold the places the draft could go in.
DESTINATIONS_FIELD: Final = "destinations"
#: What the model answers when a correction names a calendar. Never a field of a draft: one
#: nobody settled can neither move an event nor name a calendar it does not go in.
CALENDAR_ASKED_FIELD: Final = "calendar"
#: The calendars a sentence names; the others are counted.
CALENDARS_SAID_MAX: Final = 10
#: Longest a name is written inside a sentence: whoever shares a calendar chose it.
_NAME_SAID_MAX_CHARS: Final = 80

#: The drafts of an event that exists: it stays in its calendar.
_EXISTING_EVENT_TYPES: Final = frozenset({"event_update", "event_delete"})
#: The draft of an event that does not exist yet: it goes where the person says.
_NEW_EVENT_TYPE: Final = "event"


class DraftDestination(BaseModel):
    """A place of the person's account a pending draft could go in."""

    model_config = ConfigDict(frozen=True)

    id: str = Field(min_length=1, description="Its address at the provider")
    name: str = Field(min_length=1, description="The name the person reads it under")
    main: bool = Field(default=False, description="Whether it is the account's own main one")


@dataclass(frozen=True)
class SettledCalendar:
    """What a correction made of a draft's calendar.

    Attributes:
        content: The draft's content, the calendar asked for applied or left out.
        said: What the person is told; None when the card says it all.
    """

    content: dict[str, Any]
    said: str | None = None


def designated[T](
    entries: Iterable[T], asked: str, spelled: Callable[[T], Sequence[str]]
) -> list[T]:
    """The entries an id or a name designates, by the strictest reading that finds one.

    Args:
        entries: The entries to choose among.
        asked: The id or the name given.
        spelled: An entry's id, then every name it answers to.

    Returns:
        Those whose id it is; else those of exactly that name; else those of that name
        whatever its case. Several are several: the caller never picks.
    """
    spellings = [(entry, spelled(entry)) for entry in entries]
    key = preference_key(asked)
    by_id = [entry for entry, (identity, *_) in spellings if identity == asked]
    exact = [entry for entry, (_, *names) in spellings if asked in names]
    loose = [entry for entry, (_, *names) in spellings if key in map(preference_key, names)]
    return by_id or exact or loose


def published_entries(entries: Iterable[Mapping[str, Any]]) -> list[dict[str, Any]]:
    """Pending drafts as a question carries them: where each could go stays on the server.

    Args:
        entries: The pending drafts, as the state holds them.

    Returns:
        Shallow copies, without the calendars of the person's account.
    """
    return [
        {field: value for field, value in entry.items() if field != DESTINATIONS_FIELD}
        for entry in entries
    ]


def settle_calendar(
    draft_type: str,
    edited: Mapping[str, Any],
    destinations: Sequence[DraftDestination],
    language: str,
) -> SettledCalendar:
    """Apply the calendar a correction names, or say why the event stays where it was.

    Args:
        draft_type: The draft's type.
        edited: Its content once rewritten, the calendar asked for among its fields.
        destinations: The calendars it could go in; none for a card that does not hold them.
        language: The person's language.

    Returns:
        The content to show again, and the sentence that goes with it.
    """
    if draft_type != _NEW_EVENT_TYPE and draft_type not in _EXISTING_EVENT_TYPES:
        return SettledCalendar(dict(edited))
    content = {field: value for field, value in edited.items() if field != CALENDAR_ASKED_FIELD}
    asked = edited.get(CALENDAR_ASKED_FIELD)
    if not isinstance(asked, str) or not asked.strip():
        return SettledCalendar(content)
    if draft_type in _EXISTING_EVENT_TYPES:
        return SettledCalendar(content, HitlMessages.get_draft_calendar_stays(language))
    return _new_event_settled(content, asked, destinations, language)


def _new_event_settled(
    content: dict[str, Any], asked: str, destinations: Sequence[DraftDestination], language: str
) -> SettledCalendar:
    """The same event in the calendar named, when it is one of those it could go in."""
    fixed = SettledCalendar(content, HitlMessages.get_draft_calendar_fixed(language))
    kept = content.get("calendar_name")
    if not destinations or not kept:
        return fixed
    found = designated(destinations, asked, lambda place: (place.id, place.name))
    if len(found) != 1:
        return SettledCalendar(content, _unmatched(asked, str(kept), destinations, language))
    (place,) = found
    if place.id == content.get("calendar_id"):
        return SettledCalendar(content)
    proof = redirected_destination(content, place.id)
    if proof is None:
        return fixed
    moved = {"calendar_id": place.id, "calendar_name": place.name, SOURCE_TARGET_FIELD: proof}
    return SettledCalendar({**content, **moved})


def _unmatched(
    asked: str, kept: str, destinations: Sequence[DraftDestination], language: str
) -> str:
    """No calendar, or several, answer to that name: which ones the event can go in."""
    names = ", ".join(_said(place.name) for place in destinations[:CALENDARS_SAID_MAX])
    left = len(destinations) - CALENDARS_SAID_MAX
    return HitlMessages.get_draft_calendar_unmatched(
        language,
        asked=_said(asked),
        kept=_said(kept),
        names=f"{names} (+{left})" if left > 0 else names,
    )


def _said(name: str) -> str:
    """A name inside a sentence: on one line, bounded, and drawn as it is written."""
    return markdown_data_literal(clip_spelled(one_line(name), _NAME_SAID_MAX_CHARS))


__all__ = [
    "CALENDARS_SAID_MAX",
    "CALENDAR_ASKED_FIELD",
    "DESTINATIONS_FIELD",
    "DraftDestination",
    "SettledCalendar",
    "designated",
    "published_entries",
    "settle_calendar",
]
