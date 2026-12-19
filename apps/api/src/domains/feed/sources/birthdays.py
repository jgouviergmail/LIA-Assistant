"""The feed's birthdays (ADR-422): the person's contacts whose birthday is today or tomorrow.

An update reads the contacts book through the connectors' own door (``fetch_upcoming_birthdays``,
shared by the dashboard and the heartbeat) and keeps the birthdays of today and tomorrow; a
display shows those still today or tomorrow on the person's wall. A birthday is keyed by its
contact and its date — next year's is new news — and never by a name: a contact without an id is
known by a digest. Offered while the person has a contacts provider connected; a card opens the
contact.
"""

from __future__ import annotations

import hashlib
from datetime import date, timedelta
from typing import ClassVar

from pydantic import BaseModel, ConfigDict, Field, JsonValue, ValidationError

from src.core.local_day import local_today
from src.domains.connectors.birthdays import fetch_upcoming_birthdays
from src.domains.feed.constants import FEED_TITLE_MAX_CHARS, FeedKind
from src.domains.feed.schemas import FeedCardDraft, FeedFact, FeedTarget
from src.domains.feed.sources.base import RemoteSource, SourceContext, SourceResult, capped
from src.domains.feed.sources.connected import connected
from src.domains.feed.sources.text import clipped

#: Today and tomorrow.
_DAYS_AHEAD = 1


class ContactsUnreadable(Exception):
    """No contacts provider answered for the account."""


class KeptBirthday(BaseModel):
    """What an update keeps of one birthday until the next."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    contact_id: str | None = Field(description="The contact, where the Tools open it.")
    name: str = Field(description="The contact's display name.")
    on: date = Field(description="The day of the birthday.")
    age: int | None = Field(description="The age reached that day, when the year is known.")


class KeptBirthdays(BaseModel):
    """An update's birthdays."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    birthdays: list[KeptBirthday] = Field(description="Today's and tomorrow's birthdays.")


def _soon(on: date, today: date) -> bool:
    return today <= on <= today + timedelta(days=_DAYS_AHEAD)


def _who(birthday: KeptBirthday) -> str:
    """The contact's id, else a digest of the name: never a name in a stored key."""
    return birthday.contact_id or hashlib.sha256(birthday.name.encode()).hexdigest()[:32]


def birthday_card(birthday: KeptBirthday) -> FeedCardDraft:
    """A birthday's card: who, the day, the age reached."""
    return FeedCardDraft(
        kind=FeedKind.BIRTHDAY,
        item_key=f"{_who(birthday)}:{birthday.on.isoformat()}",
        title=clipped(birthday.name, FEED_TITLE_MAX_CHARS) or "",
        facts=(
            FeedFact(
                label_key="birthday",
                values={"on": birthday.on.isoformat(), "age": birthday.age},
            ),
        ),
        target=(
            FeedTarget(type="contact", params={"id": birthday.contact_id})
            if birthday.contact_id
            else None
        ),
    )


class BirthdaySource(RemoteSource):
    """Today's and tomorrow's birthdays of the person's contacts."""

    kind: ClassVar[FeedKind] = FeedKind.BIRTHDAY

    async def available(self, ctx: SourceContext) -> bool:
        """Offered while the person has a contacts provider connected."""
        return await connected(ctx.user.id, "contacts")

    async def prepare(self, ctx: SourceContext) -> JsonValue:
        """Today's and tomorrow's birthdays, read from the contacts: kept until the next update.

        Raises:
            ContactsUnreadable: No contacts provider answered.
            BirthdayFetchError: The contacts could not be read.
        """
        items = await fetch_upcoming_birthdays(
            ctx.user.id, ctx.zone, horizon_days=_DAYS_AHEAD, max_items=ctx.cap
        )
        if items is None:
            raise ContactsUnreadable
        # ``date_iso`` is the BIRTH date (``--MM-DD`` without a year): the day it falls on is
        # the door's own count from the person's today.
        today = local_today(ctx.now, ctx.zone)
        return KeptBirthdays(
            birthdays=[
                KeptBirthday(
                    contact_id=item.contact_id,
                    name=item.contact_name,
                    on=today + timedelta(days=item.days_until),
                    age=item.age_at_next,
                )
                for item in items
            ]
        ).model_dump(mode="json")

    async def read(self, ctx: SourceContext, kept: JsonValue | None) -> SourceResult:
        """The kept birthdays still today or tomorrow, the soonest first."""
        try:
            answer = KeptBirthdays.model_validate(kept)
        except ValidationError:
            return SourceResult.unavailable(self.kind)
        today = local_today(ctx.now, ctx.zone)
        soon = sorted(
            (birthday for birthday in answer.birthdays if _soon(birthday.on, today)),
            key=lambda birthday: (birthday.on, birthday.name),
        )
        return capped(self.kind, [birthday_card(item) for item in soon], len(soon), ctx.cap)
