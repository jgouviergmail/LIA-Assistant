"""The feed's proactive discussions (ADR-422): the openings LIA published in the conversation.

Read through the discussions' own visibility filter (``openings.list_openings_since``): an opening
the person can no longer see in their conversation is not in the feed either. Offered while the
instance runs proactive discussions and the person let LIA start them; the card opens nothing.
"""

from __future__ import annotations

from typing import ClassVar

from pydantic import JsonValue

from src.domains.feature_switches.registry import PlatformCapability, is_capability_enabled
from src.domains.feed.constants import FeedKind
from src.domains.feed.schemas import FeedCardDraft
from src.domains.feed.sources.base import LocalSource, SourceContext, SourceResult, capped
from src.domains.feed.sources.text import title_and_excerpt
from src.domains.proactive_discussions.openings import OpeningView, list_openings_since
from src.domains.proactive_discussions.policy_repository import DiscussionPolicyRepository
from src.infrastructure.database.session import get_db_context


def discussion_card(opening: OpeningView) -> FeedCardDraft:
    """One opening's card: its first sentence as the title, the rest as the excerpt."""
    # The card opens nothing: it carries the whole opening (owner, 2026-12-14).
    title, excerpt = title_and_excerpt(opening.content, keep_whole=True)
    return FeedCardDraft(
        kind=FeedKind.DISCUSSION,
        item_key=f"di:{opening.id}",
        occurred_at=opening.created_at,
        title=title,
        excerpt=excerpt,
    )


class DiscussionSource(LocalSource):
    """The discussions LIA opened during the window."""

    kind: ClassVar[FeedKind] = FeedKind.DISCUSSION

    async def available(self, ctx: SourceContext) -> bool:
        """Offered while the instance runs discussions and the person let LIA start them."""
        if not await is_capability_enabled(PlatformCapability.PROACTIVE_DISCUSSIONS):
            return False
        async with get_db_context() as db:
            return await DiscussionPolicyRepository(db).is_enabled(ctx.user.id)

    async def read(self, ctx: SourceContext, kept: JsonValue | None) -> SourceResult:
        """The window's visible openings, the newest first, with their exact total."""
        async with get_db_context() as db:
            openings, total = await list_openings_since(
                db, ctx.user.id, since=ctx.since, cap=ctx.cap
            )
        return capped(self.kind, [discussion_card(opening) for opening in openings], total, ctx.cap)
