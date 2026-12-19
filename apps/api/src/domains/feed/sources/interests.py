"""The feed's interest notifications (ADR-422): what LIA told the person about their interests.

Read through the activity timeline's own reader. A notification written before 2026-08-03 has no
words: its card keeps an empty title, which the page fills with the kind's name. Offered while
the instance extracts interests and the person keeps them on; the card opens nothing.
"""

from __future__ import annotations

from typing import ClassVar

from pydantic import JsonValue

from src.domains.activity.repository import ActivityReadRepository
from src.domains.feature_switches.registry import PlatformCapability, is_capability_enabled
from src.domains.feed.constants import FeedKind
from src.domains.feed.schemas import FeedCardDraft, FeedLink
from src.domains.feed.sources.base import LocalSource, SourceContext, SourceResult, capped
from src.domains.feed.sources.text import title_and_excerpt
from src.domains.interests.models import InterestNotification
from src.domains.interests.sources import sources_block_links, without_sources_block
from src.infrastructure.database.session import get_db_context


def interest_card(row: InterestNotification) -> FeedCardDraft:
    """One interest notification's card: its whole message (the card opens nothing, owner
    2026-12-14), its sources as links named by their site, as the chat shows them."""
    content = row.content or ""
    title, excerpt = title_and_excerpt(without_sources_block(content), keep_whole=True)
    return FeedCardDraft(
        kind=FeedKind.INTEREST,
        item_key=f"in:{row.id}",
        occurred_at=row.created_at,
        title=title,
        excerpt=excerpt,
        links=tuple(FeedLink(label=label, url=url) for label, url in sources_block_links(content)),
    )


class InterestSource(LocalSource):
    """The interest notifications of the window."""

    kind: ClassVar[FeedKind] = FeedKind.INTEREST

    async def available(self, ctx: SourceContext) -> bool:
        """Offered while the person keeps their interests on and the instance extracts them."""
        if not ctx.user.interests_enabled:
            return False
        return await is_capability_enabled(PlatformCapability.INTERESTS)

    async def read(self, ctx: SourceContext, kept: JsonValue | None) -> SourceResult:
        """The window's interest notifications, the newest first, with their exact total."""
        async with get_db_context() as db:
            rows, total = await ActivityReadRepository(db).interest_notifications_since(
                ctx.user.id, ctx.since, ctx.cap
            )
        return capped(self.kind, [interest_card(row) for row in rows], total, ctx.cap)
