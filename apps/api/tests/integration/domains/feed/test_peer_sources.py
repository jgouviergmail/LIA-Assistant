"""The feed's peers on real PostgreSQL (ADR-422)."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from typing import Any
from uuid import UUID, uuid4

import pytest
from sqlalchemy import update

from src.core.config import settings
from src.domains.feed.sources.peers import PeerMessageSource, PeerShareSource
from src.domains.peers.capability_models import PeerCapabilityTransfer
from src.domains.peers.models import (
    PeerBlock,
    PeerConnection,
    PeerDomainShare,
    PeerImageShare,
    PeerMessage,
    canonical_pair,
)
from src.domains.users.models import User
from tests.helpers.committed_users import commit_owner
from tests.integration.domains.feed.conftest import SessionFactory, context_for

pytestmark = pytest.mark.integration

NOW = datetime.now(UTC)


async def _pair(sessions: SessionFactory, me: UUID, peer: UUID) -> UUID:
    low, high = canonical_pair(me, peer)
    async with sessions() as db:
        connection = PeerConnection(
            user_a_id=low,
            user_b_id=high,
            requested_by_id=peer,
            status="accepted",
            requested_at=NOW - timedelta(days=60),
        )
        db.add(connection)
        await db.flush()
        return connection.id


def _message(connection: UUID, sender: UUID, recipient: UUID, **values: Any) -> PeerMessage:
    return PeerMessage(
        connection_id=connection,
        sender_id=sender,
        recipient_id=recipient,
        status="delivered",
        content="Sender's own words",
        **{"delivered_at": NOW - timedelta(hours=1), **values},
    )


async def test_the_messages_and_shares_a_peer_sent_are_cards_a_blocked_peers_never(
    sessions: SessionFactory,
    async_engine: Any,
    committed_user_ids: list[UUID],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(settings, "peers_enabled", True)
    me = await commit_owner(async_engine, committed_user_ids, full_name="Reader")
    peer = await commit_owner(async_engine, committed_user_ids, full_name="Camille")
    blocked = await commit_owner(async_engine, committed_user_ids, full_name="Blocked")
    ctx = await context_for(sessions, me, NOW)
    assert not await PeerMessageSource().available(ctx)  # no peer yet

    connection = await _pair(sessions, me, peer)
    blocked_connection = await _pair(sessions, me, blocked)
    async with sessions() as db:
        said = _message(connection, peer, me, delivered_text="On dîne samedi ?")
        expired = _message(
            connection, peer, me, delivered_text=None, delivered_at=NOW - timedelta(hours=2)
        )
        db.add_all(
            [
                said,
                expired,
                _message(connection, me, peer, delivered_text="Mine, sent"),
                _message(blocked_connection, blocked, me, delivered_text="Never shown"),
                _message(connection, peer, me, delivered_at=NOW - timedelta(days=40)),
                PeerBlock(blocker_id=me, blocked_id=blocked),
            ]
        )
        image = PeerImageShare(connection_id=connection, sender_id=peer, recipient_id=me)
        installed = PeerCapabilityTransfer(
            sender_id=peer,
            recipient_id=me,
            connection_id=connection,
            source_id=uuid4(),
            idempotency_key=uuid4(),
            kind="skill",
            name="Résumé hebdomadaire",
            digest="a" * 64,
            status="installed",
            expires_at=NOW + timedelta(days=1),
            transferred_at=NOW - timedelta(hours=3),
        )
        preparing = PeerCapabilityTransfer(
            sender_id=peer,
            recipient_id=me,
            connection_id=connection,
            source_id=uuid4(),
            idempotency_key=uuid4(),
            kind="plugin",
            name="Not arrived",
            digest="b" * 64,
            status="preparing",
            expires_at=NOW + timedelta(days=1),
        )
        opened = PeerDomainShare(
            connection_id=connection, owner_user_id=peer, domain="calendar", level="details"
        )
        mine = PeerDomainShare(
            connection_id=connection, owner_user_id=me, domain="task", level="titles"
        )
        db.add_all([image, installed, preparing, opened, mine])
        await db.flush()
        ids = (said.id, expired.id, image.id, installed.id, opened.id)
    said_id, expired_id, image_id, installed_id, opened_id = ids

    assert await PeerMessageSource().available(ctx)
    messages = await PeerMessageSource().read(ctx, None)
    assert [(card.item_key, card.title, card.excerpt) for card in messages.cards] == [
        (f"msg:{said_id}", "Camille", "On dîne samedi ?"),
        (f"msg:{expired_id}", "Camille", None),
    ]
    assert messages.total == 2

    shares = await PeerShareSource().read(ctx, None)
    assert {card.item_key for card in shares.cards} == {
        f"img:{image_id}",
        f"cap:{installed_id}",
        f"acc:{opened_id}:details",
    }
    assert shares.total == 3
    capability = next(card for card in shares.cards if card.variant == "capability")
    assert capability.facts[0].values == {
        "kind": "skill",
        "name": "Résumé hebdomadaire",
        "partial": False,
    }
    image_card = next(card for card in shares.cards if card.variant == "image")
    assert image_card.illustration is None  # its copy is gone

    # A new level of the same share is new news.
    async with sessions() as db:
        await db.execute(
            update(PeerDomainShare)
            .where(PeerDomainShare.id == opened_id)
            .values(level="availability", updated_at=datetime.now(UTC))
        )
    again = await PeerShareSource().read(await context_for(sessions, me, datetime.now(UTC)), None)
    assert f"acc:{opened_id}:availability" in {card.item_key for card in again.cards}

    # A peer who loses their readable name leaves the feed.
    async with sessions() as db:
        await db.execute(update(User).where(User.id == peer).values(full_name="  "))
    assert (await PeerMessageSource().read(ctx, None)).total == 0
