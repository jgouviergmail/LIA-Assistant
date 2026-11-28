"""What a mail brings to its reader's calendar and lists, whatever its category.

A mail sits in ONE place of the table (its nature and its priority,
``rules.displayed_category``), but it may bring several things at once: an invitation to dinner
on a day it gives AND something to buy for it, a meeting AND a question to answer — « un email
peut contenir une information, un rdv, une information importante, une tâche » (owner,
2026-11-24, after an invitation read as information lost its appointment because it gave no
time). The sort lists each thing a mail brings — an appointment, with or without a time;
something to do, by the day it is due; something to remember — in the words a calendar or a
list would hold, and each becomes ONE creation the person makes in a click, prefilled
(``proposals.proposals_of_sort``).

What no model enforces is settled here (:func:`settle_items`): a kind off the vocabulary, or a
thing with nothing to name it, is no item; a day in the past is refused, never repaired (one
answer in three wrote last year's date, ``rules.possible_moments``); a time stands on a day
only; every word is bounded; each item once, the first ones up to the published bound.
"""

from __future__ import annotations

import re
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import date, time
from typing import Final

from pydantic import Field, field_validator

from src.core.constants import (
    MAIL_ANALYSIS_ITEM_FIELD_MAX_CHARS,
    MAIL_ANALYSIS_ITEM_TITLE_MAX_CHARS,
    MAIL_ANALYSIS_ITEMS_MAX,
)
from src.domains.mail_analysis.rules import read_deadline, trim_words
from src.domains.mail_analysis.vocabulary import MailNeed
from src.domains.shared.text_normalization import fold_name
from src.infrastructure.llm.output_schema import OutputSchema

#: What a mail can bring to a calendar or a list; an answer it expects is no item (``reply``).
ITEM_KINDS: Final = (MailNeed.EVENT, MailNeed.TASK, MailNeed.REMINDER)
#: A time as a model may write it: hours, a colon, minutes.
_CLOCK: Final = re.compile(r"^(\d{1,2}):(\d{2})$")


class MailSortItem(OutputSchema):
    """One thing the sort says a mail brings: words CLOSED or BOUNDED, never refused."""

    kind: str = Field(default="", description=" | ".join(kind.value for kind in ITEM_KINDS))
    title: str = Field(default="", description="A few words a calendar or a list would hold.")
    day: str = Field(default="", description="YYYY-MM-DD, or empty.")
    time: str = Field(default="", description="HH:MM, or empty.")
    place: str = Field(default="", description="Where, as the e-mail writes it, or empty.")
    person: str = Field(default="", description="Who it is with, as written, or empty.")

    @field_validator("kind", mode="after")
    @classmethod
    def _closed_kind(cls, value: str) -> str:
        normalised = value.strip().lower()
        return normalised if normalised in {kind.value for kind in ITEM_KINDS} else ""

    @field_validator("title", mode="after")
    @classmethod
    def _bounded_title(cls, value: str) -> str:
        return trim_words(value, MAIL_ANALYSIS_ITEM_TITLE_MAX_CHARS)

    @field_validator("place", "person", mode="after")
    @classmethod
    def _bounded_field(cls, value: str) -> str:
        return trim_words(value, MAIL_ANALYSIS_ITEM_FIELD_MAX_CHARS)


@dataclass(frozen=True, slots=True)
class MailItem:
    """One thing a mail brings, settled.

    Attributes:
        kind: An appointment, something to do, or something to remember.
        title: Its name, in the reader's language.
        day: Its day (an appointment's, the day a task is due, a reminder's), or None.
        at: Its time on the reader's wall, on its day only, or None.
        place: Where, as the mail writes it.
        person: Who it is with or at, as the mail names them.
    """

    kind: MailNeed
    title: str
    day: date | None
    at: time | None
    place: str
    person: str


def _read_clock(value: str) -> time | None:
    """A time a model wrote, to the minute, or None: a time it could not write is no time."""
    match = _CLOCK.match(value.strip())
    if match is None:
        return None
    hour, minute = int(match.group(1)), int(match.group(2))
    return time(hour, minute) if hour <= 23 and minute <= 59 else None


def settle_items(answers: Sequence[MailSortItem], today: date) -> tuple[tuple[MailItem, ...], bool]:
    """What is kept of the things a sort says a mail brings (see the module).

    Args:
        answers: The items the model answered, read leniently.
        today: The day the mail arrives, on the reader's wall.

    Returns:
        ``(items, refused)``: the items kept, once each, the first ones up to
        ``MAIL_ANALYSIS_ITEMS_MAX``; whether a day that cannot be was refused.
    """
    kept: list[MailItem] = []
    seen: set[tuple[str, str]] = set()
    refused = False
    for answer in answers:
        if len(kept) == MAIL_ANALYSIS_ITEMS_MAX:
            break  # what is past the bound is not shown, and refuses nothing
        key = (answer.kind, fold_name(answer.title))
        if not answer.kind or not answer.title or key in seen:
            continue
        seen.add(key)
        day = read_deadline(answer.day) if answer.day.strip() else None
        if day is not None and day < today:
            day, refused = None, True
        kept.append(
            MailItem(
                kind=MailNeed(answer.kind),
                title=answer.title,
                day=day,
                at=_read_clock(answer.time) if day is not None else None,
                place=answer.place,
                person=answer.person,
            )
        )
    return tuple(kept), refused


def appointment(items: Sequence[MailItem]) -> MailItem | None:
    """The appointment a mail sets or moves: the first event it brings on a day it gives."""
    return next(
        (item for item in items if item.kind is MailNeed.EVENT and item.day is not None), None
    )


__all__ = ["ITEM_KINDS", "MailItem", "MailSortItem", "appointment", "settle_items"]
