"""The feed's workboard (ADR-422): the tickets someone else updated — LIA, a peer, the other side.

A ticket that is the person's own (``board_queries.personal_predicate``: they own it or hold it
in their own name — never what another account filed in a built-in lane) is a
card when its event log holds an event of the window that the person did not make themselves:
what they did is no news to them. One card per ticket, its LATEST such event, keyed by that event
— a ticket updated again is a new card. A run starting and a follow switched are not news (a
run's END is). Offered while the instance offers the workboard; a card opens its ticket.
"""

from __future__ import annotations

from datetime import datetime
from typing import ClassVar, Final
from uuid import UUID

from pydantic import JsonValue
from sqlalchemy import ColumnElement, Select, func, or_, select

from src.domains.feature_switches.registry import PlatformCapability, is_capability_enabled
from src.domains.feed.constants import FEED_TITLE_MAX_CHARS, FeedKind
from src.domains.feed.schemas import FactValue, FeedCardDraft, FeedFact, FeedTarget
from src.domains.feed.sources.base import LocalSource, SourceContext, SourceResult, capped
from src.domains.feed.sources.text import clipped
from src.domains.users.models import User
from src.domains.workboard.board_queries import personal_predicate
from src.domains.workboard.constants import TicketEventKind
from src.domains.workboard.models import WorkboardTicket, WorkboardTicketEvent
from src.infrastructure.database.session import get_db_context

#: What is no news to the person: a run's start (its end is) and a follow they switched.
_NOT_NEWS: Final[frozenset[str]] = frozenset(
    {TicketEventKind.RUN_STARTED.value, TicketEventKind.FOLLOW_CHANGED.value}
)

#: The event's facts a card may word — statuses, priorities, dates, the KIND of a holder, a
#: reason, a run's outcome and its check. Never an identifier (a person's, a run's, a ticket's).
_FACT_KEYS: Final[frozenset[str]] = frozenset(
    {
        "from",
        "to",
        "reason",
        "status",
        "outcome",
        "contract",
        "closed",
        "from_kind",
        "to_kind",
        "from_start",
        "to_start",
        "from_due",
        "to_due",
    }
)


def _news_of_others(user_id: UUID, since: datetime) -> tuple[ColumnElement[bool], ...]:
    return (
        personal_predicate(user_id),
        WorkboardTicketEvent.created_at >= since,
        WorkboardTicketEvent.kind.not_in(_NOT_NEWS),
        or_(
            WorkboardTicketEvent.actor_user_id.is_(None),
            WorkboardTicketEvent.actor_user_id != user_id,
        ),
    )


def latest_news_stmt(
    user_id: UUID, since: datetime
) -> Select[tuple[WorkboardTicketEvent, str, str | None]]:
    """Each visible ticket's latest event of the window made by someone else, with its title and
    the name of the person who made it (none for LIA and for the system)."""
    return (
        select(
            WorkboardTicketEvent,
            WorkboardTicket.title,
            func.nullif(func.btrim(User.full_name), "").label("actor_name"),
        )
        .join(WorkboardTicket, WorkboardTicket.id == WorkboardTicketEvent.ticket_id)
        .outerjoin(User, User.id == WorkboardTicketEvent.actor_user_id)
        .where(*_news_of_others(user_id, since))
        .distinct(WorkboardTicketEvent.ticket_id)
        .order_by(
            WorkboardTicketEvent.ticket_id,
            WorkboardTicketEvent.created_at.desc(),
            WorkboardTicketEvent.id.desc(),
        )
    )


#: Who held the ticket before and after, as PRESENCE only: the history's wording tells a ticket
#: handed back to its owner from a hand-over by them (`lib/workboard/display.eventLabelKey`).
_PRESENCE_KEYS: Final[frozenset[str]] = frozenset({"from_user", "to_user"})


def _facts(payload: dict[str, object] | None) -> dict[str, FactValue]:
    """The event's facts a card may word (``_FACT_KEYS``, plain scalars) and, of who held the
    ticket, whether someone did (``_PRESENCE_KEYS``) — never their identifier."""
    facts: dict[str, FactValue] = {}
    for key, value in (payload or {}).items():
        if key in _PRESENCE_KEYS:
            facts[key] = value is not None and value != ""
        elif key in _FACT_KEYS and (isinstance(value, str | int | float | bool) or value is None):
            facts[key] = value
    return facts


def workboard_card(
    event: WorkboardTicketEvent, title: str, actor_name: str | None
) -> FeedCardDraft:
    """A ticket's card: its title, what changed and who changed it."""
    return FeedCardDraft(
        kind=FeedKind.WORKBOARD,
        item_key=f"{event.ticket_id}:{event.id}",
        variant=event.kind,
        occurred_at=event.created_at,
        title=clipped(title, FEED_TITLE_MAX_CHARS) or "",
        facts=(
            FeedFact(
                label_key="workboard_event",
                values={
                    **_facts(event.payload),
                    "event": event.kind,
                    "actor": event.actor_kind,
                    "actor_name": clipped(actor_name, FEED_TITLE_MAX_CHARS),
                },
            ),
        ),
        target=FeedTarget(type="workboard_ticket", params={"id": str(event.ticket_id)}),
    )


class WorkboardSource(LocalSource):
    """The tickets on the person's board someone else updated during the window."""

    kind: ClassVar[FeedKind] = FeedKind.WORKBOARD

    async def available(self, ctx: SourceContext) -> bool:
        """Offered while the instance offers the workboard."""
        return await is_capability_enabled(PlatformCapability.WORKBOARD)

    async def read(self, ctx: SourceContext, kept: JsonValue | None) -> SourceResult:
        """The tickets' latest news, the newest first, with the exact number of tickets."""
        latest = latest_news_stmt(ctx.user.id, ctx.since).subquery()
        async with get_db_context() as db:
            rows = (
                await db.execute(
                    select(WorkboardTicketEvent, latest.c.title, latest.c.actor_name)
                    .join(latest, latest.c.id == WorkboardTicketEvent.id)
                    .order_by(WorkboardTicketEvent.created_at.desc(), WorkboardTicketEvent.id.asc())
                    .limit(ctx.cap)
                )
            ).all()
            total = await db.scalar(select(func.count()).select_from(latest))
        cards = [workboard_card(event, title, actor_name) for event, title, actor_name in rows]
        return capped(self.kind, cards, int(total or 0), ctx.cap)
