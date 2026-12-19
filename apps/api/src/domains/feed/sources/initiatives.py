"""The feed's initiatives (ADR-422): what LIA said on its own — ticks, push wakes and moments.

Read through the activity timeline's own reader (``ActivityReadRepository``: the window, the
cap and the exact total in one statement). Offered while the instance runs the heartbeat and the
person keeps it on; the card opens nothing (owner decision 2026-12-14).
"""

from __future__ import annotations

from typing import ClassVar

from pydantic import JsonValue

from src.domains.activity.repository import ActivityReadRepository
from src.domains.feature_switches.registry import PlatformCapability, is_capability_enabled
from src.domains.feed.constants import FeedKind
from src.domains.feed.schemas import FeedCardDraft
from src.domains.feed.sources.base import LocalSource, SourceContext, SourceResult, capped
from src.domains.feed.sources.text import title_and_excerpt
from src.domains.heartbeat.models import HeartbeatNotification
from src.infrastructure.database.session import get_db_context


def initiative_card(row: HeartbeatNotification) -> FeedCardDraft:
    """One initiative's card: its first sentence as the title, the rest as the excerpt."""
    # The card opens nothing: it carries the whole message (owner, 2026-12-14).
    title, excerpt = title_and_excerpt(row.content, keep_whole=True)
    return FeedCardDraft(
        kind=FeedKind.INITIATIVE,
        item_key=f"hb:{row.id}",
        occurred_at=row.created_at,
        title=title,
        excerpt=excerpt,
    )


class InitiativeSource(LocalSource):
    """LIA's proactive notifications of the window."""

    kind: ClassVar[FeedKind] = FeedKind.INITIATIVE

    async def available(self, ctx: SourceContext) -> bool:
        """Offered while the person keeps the initiatives on and the instance runs them."""
        if not ctx.user.heartbeat_enabled:
            return False
        return await is_capability_enabled(PlatformCapability.HEARTBEAT)

    async def read(self, ctx: SourceContext, kept: JsonValue | None) -> SourceResult:
        """The window's initiatives, the newest first, with their exact total."""
        async with get_db_context() as db:
            rows, total = await ActivityReadRepository(db).heartbeat_notifications_since(
                ctx.user.id, ctx.since, ctx.cap
            )
        return capped(self.kind, [initiative_card(row) for row in rows], total, ctx.cap)
