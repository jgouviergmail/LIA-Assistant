"""The feed's reminders (ADR-422): the reminders that ring within the coming hours.

Read through the reminders' own door (``ReminderService.list_pending_for_user`` with a window:
every pending reminder due before its end, page by page, kept when its schedule fires in it). A
reminder that rang is deleted or re-armed: it leaves the feed, and a re-armed one comes back as a
NEW card, keyed by its next instant (the row is the same, the occurrence is not). Always offered:
reminders are always wired. A card opens the reminders' page.
"""

from __future__ import annotations

from typing import ClassVar

from pydantic import JsonValue

from src.domains.feed.constants import FEED_TITLE_MAX_CHARS, FeedKind
from src.domains.feed.schemas import FeedCardDraft, FeedFact, FeedTarget
from src.domains.feed.sources.base import LocalSource, SourceContext, SourceResult, capped
from src.domains.feed.sources.text import clipped
from src.domains.reminders.models import Reminder
from src.domains.reminders.service import ReminderService
from src.infrastructure.database.session import get_db_context


def reminder_card(reminder: Reminder) -> FeedCardDraft:
    """A reminder's card: its words, and when it rings."""
    return FeedCardDraft(
        kind=FeedKind.REMINDER,
        item_key=f"{reminder.id}:{reminder.trigger_at.isoformat()}",
        occurred_at=reminder.trigger_at,
        title=clipped(reminder.content, FEED_TITLE_MAX_CHARS) or "",
        facts=(FeedFact(label_key="rings_at", values={"at": reminder.trigger_at.isoformat()}),),
        target=FeedTarget(type="reminders"),
    )


class ReminderSource(LocalSource):
    """The reminders ringing between now and the end of the coming window."""

    kind: ClassVar[FeedKind] = FeedKind.REMINDER

    async def available(self, ctx: SourceContext) -> bool:
        """Reminders are always wired: always offered."""
        return True

    async def read(self, ctx: SourceContext, kept: JsonValue | None) -> SourceResult:
        """Every reminder ringing in the window, the soonest first, with their exact total."""
        async with get_db_context() as db:
            pending = await ReminderService(db).list_pending_for_user(
                ctx.user.id, fires_between=(ctx.now, ctx.upcoming_until)
            )
        ordered = sorted(pending, key=lambda reminder: (reminder.trigger_at, str(reminder.id)))
        return capped(
            self.kind, [reminder_card(reminder) for reminder in ordered], len(ordered), ctx.cap
        )
