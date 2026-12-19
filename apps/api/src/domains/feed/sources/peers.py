"""The feed's peers (ADR-422): what the person's peers sent them during the window.

Two kinds, read through the peers' own statements (``peers/received_queries``: only what reached
the person, never from a peer they blocked): the relayed messages delivered to them, and what was
shared with them — an image (its copy in their gallery), a capability (a skill or a plugin,
received switched off), a domain opened to them (a calendar, tasks). Offered while the instance
offers peers and the person has one; a message opens the relayed messages, a share what it
brought.
"""

from __future__ import annotations

from datetime import datetime
from typing import ClassVar
from uuid import UUID

from pydantic import JsonValue
from sqlalchemy import func, select

from src.domains.feature_switches.registry import PlatformCapability, is_capability_enabled
from src.domains.feed.constants import FEED_EXCERPT_MAX_CHARS, FEED_TITLE_MAX_CHARS, FeedKind
from src.domains.feed.schemas import FeedCardDraft, FeedFact, FeedIllustration, FeedTarget
from src.domains.feed.sources.base import LocalSource, SourceContext, SourceResult, capped
from src.domains.feed.sources.text import clipped
from src.domains.peers.capability_contracts import TransferStatus
from src.domains.peers.received_queries import (
    has_accepted_connection_stmt,
    opened_shares_stmt,
    received_capabilities_stmt,
    received_images_stmt,
    received_messages_stmt,
)
from src.infrastructure.database.session import get_db_context


def _peer(name: str) -> str:
    return clipped(name, FEED_TITLE_MAX_CHARS) or ""


def message_card(message_id: UUID, peer: str, text: str | None, at: datetime) -> FeedCardDraft:
    """A relayed message's card: who sent it and what it said (nothing once it expired)."""
    return FeedCardDraft(
        kind=FeedKind.PEER_MESSAGE,
        item_key=f"msg:{message_id}",
        occurred_at=at,
        title=_peer(peer),
        excerpt=clipped(text, FEED_EXCERPT_MAX_CHARS),
        target=FeedTarget(type="peer_messages", params={"id": str(message_id)}),
    )


def image_card(share_id: UUID, peer: str, copy_id: UUID | None, at: datetime) -> FeedCardDraft:
    """An image a peer shared: their name and the copy in the person's gallery, while it lasts."""
    return FeedCardDraft(
        kind=FeedKind.PEER_SHARE,
        item_key=f"img:{share_id}",
        variant="image",
        occurred_at=at,
        title=_peer(peer),
        facts=(FeedFact(label_key="peer_image"),),
        illustration=(
            FeedIllustration(type="image", url=f"/api/v1/attachments/{copy_id}")
            if copy_id is not None
            else None
        ),
        target=FeedTarget(type="peer_share", params={"kind": "image"}),
    )


def capability_card(
    transfer_id: UUID, peer: str, kind: str, name: str, status: str, at: datetime
) -> FeedCardDraft:
    """A capability a peer passed: what it is, its name, whether it arrived whole."""
    return FeedCardDraft(
        kind=FeedKind.PEER_SHARE,
        item_key=f"cap:{transfer_id}",
        variant="capability",
        occurred_at=at,
        title=_peer(peer),
        facts=(
            FeedFact(
                label_key="peer_capability",
                values={
                    "kind": kind,
                    "name": clipped(name, FEED_TITLE_MAX_CHARS),
                    "partial": status == TransferStatus.PARTIAL.value,
                },
            ),
        ),
        target=FeedTarget(type="peer_share", params={"kind": "capability"}),
    )


def access_card(share_id: UUID, peer: str, domain: str, level: str, at: datetime) -> FeedCardDraft:
    """A domain a peer opened (a new level is new news): which one, how far."""
    return FeedCardDraft(
        kind=FeedKind.PEER_SHARE,
        item_key=f"acc:{share_id}:{level}",
        variant="access",
        occurred_at=at,
        title=_peer(peer),
        facts=(FeedFact(label_key="peer_access", values={"domain": domain, "level": level}),),
        target=FeedTarget(type="peer_share", params={"kind": "access", "domain": domain}),
    )


async def _has_a_peer(ctx: SourceContext) -> bool:
    if not await is_capability_enabled(PlatformCapability.PEERS):
        return False
    async with get_db_context() as db:
        return bool(await db.scalar(has_accepted_connection_stmt(ctx.user.id)))


class PeerMessageSource(LocalSource):
    """The relayed messages delivered to the person during the window."""

    kind: ClassVar[FeedKind] = FeedKind.PEER_MESSAGE

    async def available(self, ctx: SourceContext) -> bool:
        """Offered while the instance offers peers and the person has one."""
        return await _has_a_peer(ctx)

    async def read(self, ctx: SourceContext, kept: JsonValue | None) -> SourceResult:
        """The window's messages, the newest first, with their exact total."""
        statement = received_messages_stmt(ctx.user.id, ctx.since)
        async with get_db_context() as db:
            rows = (await db.execute(statement.limit(ctx.cap))).all()
            total = await db.scalar(select(func.count()).select_from(statement.subquery()))
        cards = [
            message_card(message_id, peer, text, at)
            for message_id, peer, text, at in rows
            if at is not None
        ]
        return capped(self.kind, cards, int(total or 0), ctx.cap)


class PeerShareSource(LocalSource):
    """What peers shared with the person during the window: images, capabilities, access."""

    kind: ClassVar[FeedKind] = FeedKind.PEER_SHARE

    async def available(self, ctx: SourceContext) -> bool:
        """Offered while the instance offers peers and the person has one."""
        return await _has_a_peer(ctx)

    async def read(self, ctx: SourceContext, kept: JsonValue | None) -> SourceResult:
        """The window's shares, the newest first, with their exact total."""
        user_id, since, cap = ctx.user.id, ctx.since, ctx.cap
        images = received_images_stmt(user_id, since)
        capabilities = received_capabilities_stmt(user_id, since)
        accesses = opened_shares_stmt(user_id, since)
        dated: list[tuple[datetime, FeedCardDraft]] = []
        total = 0
        async with get_db_context() as db:
            for share_id, peer, copy_id, at in (await db.execute(images.limit(cap))).all():
                dated.append((at, image_card(share_id, peer, copy_id, at)))
            for transfer_id, peer, kind, name, status, at in (
                await db.execute(capabilities.limit(cap))
            ).all():
                if at is not None:
                    dated.append((at, capability_card(transfer_id, peer, kind, name, status, at)))
            for share_id, peer, domain, level, at in (await db.execute(accesses.limit(cap))).all():
                dated.append((at, access_card(share_id, peer, domain, level, at)))
            for statement in (images, capabilities, accesses):
                total += int(
                    await db.scalar(select(func.count()).select_from(statement.subquery())) or 0
                )
        dated.sort(key=lambda pair: (-pair[0].timestamp(), pair[1].item_key))
        return capped(self.kind, [card for _, card in dated], total, cap)
