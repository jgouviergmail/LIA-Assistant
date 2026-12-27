"""What a connection is told of an account a model lives in (spec 2026-12-22).

Two places the account's own signature cannot reach. The directory and the connections show a
NAME, beside no words of the account. And the recipient's own LIA writes a relayed message, in
her voice: « this account » would name nobody there, so the relay adds a sentence that names
the sender. Real rows, and real commits for the relay: it opens sessions of its own.
"""

from __future__ import annotations

from datetime import UTC, datetime
from unittest.mock import AsyncMock
from uuid import UUID, uuid4

import pytest
from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession

from src.core.i18n_proactive import ProactiveMessages
from src.domains.conversations.models import ConversationMessage
from src.domains.peers.delivery_repository import PeerDeliveryRepository
from src.domains.peers.models import PeerConnectionStatus, PeerMessage
from src.domains.peers.service import PeersService
from src.domains.resident.models import Resident
from src.domains.users.models import User
from src.infrastructure.scheduler import peer_delivery_runner as runner
from tests.integration.domains.peers.test_image_share_db import _connection, _user
from tests.integration.test_peer_message_command import Peers, _claimed_delivery
from tests.integration.test_peer_message_command import peers as peers

pytestmark = pytest.mark.integration

_RELAYED = "Nova te souhaite une bonne fête."


def _lived_in(account: UUID, *, enabled: bool = True) -> Resident:
    return Resident(user_id=account, enabled=enabled, last_read_at=datetime.now(UTC))


class TestARelayedMessage:
    @pytest.fixture(autouse=True)
    async def _in_french(
        self, async_engine: AsyncEngine, peers: Peers, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.setattr(runner, "notify_result", AsyncMock())
        async with AsyncSession(async_engine) as db:
            await db.execute(update(User).where(User.id == peers.recipient).values(language="fr"))
            await db.execute(
                update(User).where(User.id == peers.sender).values(full_name="Nova [Lune]")
            )
            await db.commit()

    @pytest.mark.parametrize(
        ("enabled", "told"),
        [(True, True), (False, False), (None, False)],
        ids=["lived-in", "switched-off", "a-person"],
    )
    async def test_names_the_sender_a_model_lives_in(
        self, async_engine: AsyncEngine, peers: Peers, enabled: bool | None, told: bool
    ) -> None:
        if enabled is not None:
            await self._declare(async_engine, peers.sender, enabled=enabled)
        row = await _claimed_delivery(async_engine, peers)

        outcome = await runner.run_delivery(row, AsyncMock(return_value=_RELAYED))

        assert outcome == "delivered"
        assert await self._read(async_engine, row.id) == (
            f"{_RELAYED}\n\nLe compte de Nova &#91;Lune&#93; est tenu par une intelligence "
            "artificielle, pas par une personne."
            if told
            else _RELAYED
        )

    async def test_the_recipient_s_own_account_changes_nothing(
        self, async_engine: AsyncEngine, peers: Peers
    ) -> None:
        """A model reads it: who WROTE is what the sentence is about."""
        await self._declare(async_engine, peers.recipient)
        row = await _claimed_delivery(async_engine, peers)

        await runner.run_delivery(row, AsyncMock(return_value=_RELAYED))

        assert await self._read(async_engine, row.id) == _RELAYED

    async def test_a_message_kept_for_a_second_try_says_it_once(
        self, async_engine: AsyncEngine, peers: Peers, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        await self._declare(async_engine, peers.sender)
        row = await _claimed_delivery(async_engine, peers)
        generate = AsyncMock(return_value=_RELAYED)
        with monkeypatch.context() as broken:
            broken.setattr(runner, "commit_delivery", AsyncMock(side_effect=RuntimeError("down")))
            assert await runner.run_delivery(row, generate) == "pending"
        async with AsyncSession(async_engine, expire_on_commit=False) as db:
            (again,) = await PeerDeliveryRepository(db).claim_pending_messages()
            await db.commit()

        assert await runner.run_delivery(again, generate) == "delivered"

        said = await self._read(async_engine, row.id)
        assert said is not None and said.count("intelligence artificielle") == 1
        generate.assert_awaited_once()

    async def test_nothing_is_written_for_an_account_nobody_could_tell_the_holder_of(
        self, async_engine: AsyncEngine, peers: Peers, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        row = await _claimed_delivery(async_engine, peers)
        generate = AsyncMock(return_value=_RELAYED)
        monkeypatch.setattr(runner, "lived_in", AsyncMock(side_effect=ConnectionError("down")))

        assert await runner.run_delivery(row, generate) == "failed"

        generate.assert_not_awaited()
        assert await self._read(async_engine, row.id) is None

    async def _declare(self, engine: AsyncEngine, account: UUID, *, enabled: bool = True) -> None:
        async with AsyncSession(engine) as db:
            db.add(_lived_in(account, enabled=enabled))
            await db.commit()

    async def _read(self, engine: AsyncEngine, message: UUID) -> str | None:
        """What the recipient's chat holds, once the row says the same."""
        async with AsyncSession(engine) as db:
            row = await db.get(PeerMessage, message)
            said = await db.scalar(
                select(ConversationMessage.content).where(
                    ConversationMessage.message_metadata["target_id"].astext == str(message)
                )
            )
            assert row is not None and row.delivered_text == said
            return said


class TestTheDirectory:
    async def test_the_names_a_search_and_the_connections_show(
        self, async_session: AsyncSession, test_user: User
    ) -> None:
        lived_in, left, person = [
            await _user(async_session, f"{uuid4().hex}@example.com", name)
            for name in ("Nova Lune", "Orion Nord", "Alice Martin")
        ]
        for account in (lived_in, left, person):
            account.discovery_enabled = True
        async_session.add_all([_lived_in(lived_in.id), _lived_in(left.id, enabled=False)])
        await async_session.flush()
        expected = {"Nova Lune": True, "Orion Nord": False, "Alice Martin": False}
        service = PeersService(async_session)

        found = [
            match
            for name in expected
            for match in await service.search_discoverable(test_user.id, name)
        ]
        assert {match.display_name: match.lived_in_by_a_model for match in found} == expected

        for account in (lived_in, left, person):
            await _connection(async_session, account.id, test_user.id, PeerConnectionStatus.PENDING)
        pending = await service.get_pending(test_user.id)
        assert {view.peer_display_name: view.lived_in_by_a_model for view in pending} == expected

        for view in pending:
            await service.respond_request(test_user.id, view.id, accept=True)
        accepted = await service.get_connections(test_user.id)
        assert {view.peer_display_name: view.lived_in_by_a_model for view in accepted} == expected


def test_the_sentence_names_the_sender_in_every_language() -> None:
    said = {
        language: ProactiveMessages.peer_message_written_by_a_model("Nova", language)
        for language in ("fr", "en", "es", "de", "it", "zh-CN")
    }

    assert all("Nova" in sentence for sentence in said.values())
    assert len(set(said.values())) == len(said)
