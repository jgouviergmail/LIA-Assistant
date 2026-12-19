"""The feed's appointments (ADR-422): the events of the person's calendars in the coming hours.

An update reads every calendar the person owns over ``[now, now + feed_upcoming_hours]``
(``read_owned_events``: one request per calendar, the window drained, a cut said) and keeps the
events it found until the next update; a display draws them, an event already over left out. An
event is keyed by its OCCURRENCE (its id and its start): an occurrence of a series is its own card,
and an appointment moved is new news. No model is asked anything. Offered while the person has a
calendar connected; a card opens the event in the Tools.
"""

from __future__ import annotations

from collections.abc import Mapping
from typing import ClassVar

from pydantic import AwareDatetime, BaseModel, ConfigDict, Field, JsonValue, ValidationError

from src.core.constants import CALENDAR_WINDOW_READ_MAX
from src.domains.briefing.formatters import event_instant
from src.domains.connectors.calendar_access import CalendarAccess, open_active_calendar
from src.domains.connectors.clients.calendar_lists import event_key, read_owned_events
from src.domains.connectors.clients.event_order import soonest_first
from src.domains.feed.constants import FEED_EXCERPT_MAX_CHARS, FEED_TITLE_MAX_CHARS, FeedKind
from src.domains.feed.schemas import FeedCardDraft, FeedFact, FeedTarget
from src.domains.feed.sources.base import RemoteSource, SourceContext, SourceResult, capped
from src.domains.feed.sources.connected import connected
from src.domains.feed.sources.text import clipped

#: The fields an update asks the provider for: what a card says, nothing else.
_FIELDS = ["id", "summary", "start", "end", "location"]


class CalendarUnreadable(Exception):
    """The calendar's door did not open (none connected, a grant revoked)."""


class KeptEvent(BaseModel):
    """What an update keeps of one event until the next."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    id: str = Field(min_length=1, description="The provider's id of the event (occurrence).")
    calendar_id: str = Field(description="The calendar it was read in, where the Tools open it.")
    summary: str = Field(description="Its title, empty when it has none.")
    location: str | None = Field(description="Where, when it says.")
    start: AwareDatetime = Field(description="When it starts.")
    end: AwareDatetime | None = Field(description="When it ends, when it says.")
    all_day: bool = Field(description="A whole day, no hour.")


class KeptEvents(BaseModel):
    """An update's events, and whether the provider's read was cut."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    events: list[KeptEvent] = Field(description="The window's events, the soonest first.")
    cut: bool = Field(description="Something was left unread: no exact total exists.")


def kept_event(
    event: Mapping[str, object], calendar_id: str, ctx: SourceContext
) -> KeptEvent | None:
    """What an update keeps of a provider's event; None without an id or a readable start."""
    start = event_instant(event.get("start"), ctx.zone)
    identifier = event_key(event)
    if start is None or not identifier:
        return None
    raw_start, summary, location = event.get("start"), event.get("summary"), event.get("location")
    return KeptEvent(
        id=identifier,
        calendar_id=calendar_id,
        summary=summary if isinstance(summary, str) else "",
        location=location if isinstance(location, str) and location.strip() else None,
        start=start,
        end=event_instant(event.get("end"), ctx.zone),
        all_day=isinstance(raw_start, Mapping) and not raw_start.get("dateTime"),
    )


def event_card(event: KeptEvent) -> FeedCardDraft:
    """An appointment's card: its title, when and where."""
    start = event.start.isoformat()
    return FeedCardDraft(
        kind=FeedKind.EVENT,
        item_key=f"{event.id}:{start}",
        occurred_at=event.start,
        title=clipped(event.summary, FEED_TITLE_MAX_CHARS) or "",
        excerpt=clipped(event.location, FEED_EXCERPT_MAX_CHARS),
        facts=(
            FeedFact(
                label_key="event",
                values={
                    "start": start,
                    "end": event.end.isoformat() if event.end else None,
                    "all_day": event.all_day,
                },
            ),
        ),
        target=FeedTarget(
            type="calendar_event",
            params={"id": event.id, "calendar_id": event.calendar_id, "start_at": start},
        ),
    )


class EventSource(RemoteSource):
    """The appointments of the coming hours, across every calendar the person owns."""

    kind: ClassVar[FeedKind] = FeedKind.EVENT

    async def available(self, ctx: SourceContext) -> bool:
        """Offered while the person has a calendar connected."""
        return await connected(ctx.user.id, "calendar")

    async def prepare(self, ctx: SourceContext) -> JsonValue:
        """The window's events, read from the provider: kept until the next update.

        Raises:
            CalendarUnreadable: The calendar could not be opened.
        """
        async with open_active_calendar(ctx.user.id) as access:
            if not isinstance(access, CalendarAccess):
                raise CalendarUnreadable
            default_id = access.calendar_id
            owned = await read_owned_events(
                access.client,
                default_id,
                [(ctx.now.isoformat(), ctx.upcoming_until.isoformat())],
                bound=CALENDAR_WINDOW_READ_MAX,
                fields=_FIELDS,
            )
        events = (
            kept_event(raw, owned.calendar_of.get(event_key(raw), default_id), ctx)
            for raw in soonest_first(owned.events)
        )
        kept = KeptEvents(events=[event for event in events if event is not None], cut=owned.cut)
        return kept.model_dump(mode="json")

    async def read(self, ctx: SourceContext, kept: JsonValue | None) -> SourceResult:
        """The kept events not over yet, the soonest first; a cut read has no exact total."""
        try:
            answer = KeptEvents.model_validate(kept)
        except ValidationError:
            return SourceResult.unavailable(self.kind)
        events = [event for event in answer.events if event.end is None or event.end > ctx.now]
        result = capped(self.kind, [event_card(event) for event in events], len(events), ctx.cap)
        if answer.cut:
            return SourceResult(
                kind=self.kind, status=result.status, cards=result.cards, total=None, truncated=True
            )
        return result
