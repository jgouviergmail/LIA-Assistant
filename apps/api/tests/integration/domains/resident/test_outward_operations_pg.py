"""What an operation of the application sends to somebody says a model wrote it (spec 2026-12-22).

Six operations carry words to another person: a ticket given to a peer, its changes, its
comments, a connection asked for, an image shared, a file sent by mail. Each signs them in its
own preparation, so the card shows what the approval binds and the other person reads. Here
the REAL preparation then the REAL execution run on PostgreSQL, on real commits (a file copy
opens connections of its own); a person's account plays the same scenario beside, and its
words arrive as typed.
"""

from __future__ import annotations

from collections.abc import Iterator
from pathlib import Path
from typing import Any
from unittest.mock import AsyncMock
from uuid import uuid4

import pytest
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from src.core.config import settings
from src.core.constants import PEERS_CONTEXT_MESSAGE_MAX_CHARS
from src.core.i18n import language_scope
from src.domains.agents.api.resident_scope import lived_in_turn_ctx
from src.domains.agents.application.email_share_send import execute_email_share, prepare_email_share
from src.domains.agents.application.email_share_send_schemas import EmailShareSendInput
from src.domains.agents.application.outward_words import OutwardWordsTooLong
from src.domains.agents.application.peer_image import execute_peer_image, prepare_peer_image
from src.domains.agents.application.peer_image_schemas import PeerImageInput
from src.domains.agents.application.peer_request import execute_peer_request, prepare_peer_request
from src.domains.agents.application.peer_request_schemas import PeerRequestInput
from src.domains.agents.application.workboard_comment import (
    execute_workboard_comment,
    prepare_workboard_comment,
)
from src.domains.agents.application.workboard_comment_schemas import WorkboardCommentInput
from src.domains.agents.application.workboard_create import (
    execute_workboard_creation,
    prepare_workboard_creation,
)
from src.domains.agents.application.workboard_create_schemas import WorkboardCreateInput
from src.domains.agents.application.workboard_update import (
    execute_workboard_update,
    prepare_workboard_update,
)
from src.domains.agents.application.workboard_update_schemas import WorkboardUpdateInput
from src.domains.agents.authority.disclosure import disclosure_sentence, room_for_words
from src.domains.email_share.schemas import EmailShareResult
from src.domains.email_share.service import ShareRoute
from src.domains.peers.models import PeerConnection, PeerConnectionStatus
from src.domains.users.models import User
from src.domains.users.preference_cas import PreferenceWriteReceipt
from src.domains.workboard.models import WorkboardComment, WorkboardTicket
from src.domains.workboard.schemas import TicketCreate
from src.domains.workboard.service import WorkboardService
from tests.helpers.committed_account_session import async_session as async_session
from tests.integration.domains.bookmarks.test_bookmarks_db import _bookmark
from tests.integration.domains.peers.test_image_share_db import _connection, _image, _user

pytestmark = pytest.mark.integration

_FR = disclosure_sentence("fr")


@pytest.fixture(params=[True, False], ids=["a-model", "a-person"])
def a_model(request: pytest.FixtureRequest) -> Iterator[bool]:
    """Who holds the account whose turn runs, in French."""
    held = lived_in_turn_ctx.set(request.param)
    with language_scope("fr"):
        yield request.param
    lived_in_turn_ctx.reset(held)


@pytest.fixture(autouse=True)
def _open(monkeypatch: pytest.MonkeyPatch) -> None:
    """Every capability these operations need is on, and no notice leaves."""
    for switch in (
        "application_tools_enabled",
        "workboard_enabled",
        "peers_enabled",
        "email_share_enabled",
    ):
        monkeypatch.setattr(settings, switch, True)
    monkeypatch.setattr(
        "src.domains.shared.proactive_sink.send_proactive_notification",
        AsyncMock(return_value=True),
    )


async def _peer(db: AsyncSession, owner: User) -> User:
    peer = await _user(db, f"peer-{uuid4().hex}@example.com", "Alice")
    await _connection(db, owner.id, peer.id, PeerConnectionStatus.ACCEPTED)
    return peer


async def _ticket(
    db: AsyncSession, owner: User, holder: User | None = None, **words: str
) -> WorkboardTicket:
    """A ticket that is there already, written before anybody signed anything."""
    ticket = await WorkboardService(db).create(
        owner,
        TicketCreate(
            title="Préparer la réunion",
            assignee_user_id=None if holder is None else holder.id,
            **words,
        ),
    )
    await db.commit()
    return ticket


async def _described(db: AsyncSession, ticket: WorkboardTicket) -> str | None:
    return await db.scalar(
        select(WorkboardTicket.description).where(WorkboardTicket.id == ticket.id)
    )


def _as(words: str | None, *, signed: bool) -> str | None:
    if not signed:
        return words
    return f"{words}\n\n{_FR}" if words else _FR


class TestATicket:
    @pytest.mark.parametrize("words", ["Réserver la salle.", None])
    @pytest.mark.parametrize("given", [True, False], ids=["to-a-peer", "kept"])
    async def test_created(
        self,
        async_session: AsyncSession,
        test_user: User,
        a_model: bool,
        given: bool,
        words: str | None,
    ) -> None:
        peer = await _peer(async_session, test_user)
        await async_session.commit()
        draft = await prepare_workboard_creation(
            async_session,
            test_user.id,
            WorkboardCreateInput(
                title="Préparer la réunion",
                description=words,
                assignee_user_id=peer.id if given else None,
            ),
        )

        await execute_workboard_creation(
            async_session, test_user.id, draft, PreferenceWriteReceipt()
        )

        row = await async_session.get(WorkboardTicket, draft.command_id)
        assert row is not None
        assert row.description == _as(words, signed=a_model and given)
        shown: Any = draft.after["workboard_create"]
        assert (_FR in str(shown)) == (a_model and given), "the card shows what will be read"

    async def test_given_to_a_peer_with_the_words_it_already_had(
        self, async_session: AsyncSession, test_user: User, a_model: bool
    ) -> None:
        peer = await _peer(async_session, test_user)
        ticket = await _ticket(async_session, test_user, description="Réserver la salle.")

        await self._update(async_session, test_user, ticket, assignee_user_id=str(peer.id))

        assert await _described(async_session, ticket) == _as("Réserver la salle.", signed=a_model)

    @pytest.mark.parametrize(
        ("changes", "words"),
        [
            ({"description": "Réserver la petite salle."}, "Réserver la petite salle."),
            ({"title": "Préparer le comité"}, "Réserver la salle."),
        ],
        ids=["its-description", "its-title"],
    )
    async def test_rewritten_while_a_peer_holds_it(
        self,
        async_session: AsyncSession,
        test_user: User,
        a_model: bool,
        changes: dict[str, str],
        words: str,
    ) -> None:
        peer = await _peer(async_session, test_user)
        ticket = await _ticket(async_session, test_user, peer, description="Réserver la salle.")

        await self._update(async_session, test_user, ticket, **changes)

        assert await _described(async_session, ticket) == _as(words, signed=a_model)

    @pytest.mark.parametrize(
        "changes", [{"priority": "high"}, {"assignee": "me", "description": "Réserver la salle."}]
    )
    async def test_a_change_that_brings_a_peer_no_word_adds_none(
        self, async_session: AsyncSession, test_user: User, a_model: bool, changes: dict[str, str]
    ) -> None:
        """A priority, or a ticket taken back: nobody else reads what it says from now on."""
        peer = await _peer(async_session, test_user)
        ticket = await _ticket(async_session, test_user, peer, description="Réserver la salle.")

        await self._update(async_session, test_user, ticket, **changes)

        assert await _described(async_session, ticket) == "Réserver la salle."

    async def test_handed_back_by_its_holder_who_may_write_nothing_in_it(
        self, async_session: AsyncSession, test_user: User, a_model: bool
    ) -> None:
        owner = await _peer(async_session, test_user)
        ticket = await _ticket(async_session, owner, test_user, description="Réserver la salle.")

        await self._update(async_session, test_user, ticket, assignee_user_id=str(owner.id))

        assert await _described(async_session, ticket) == "Réserver la salle."
        kept = await async_session.get(WorkboardTicket, ticket.id)
        assert kept is not None and kept.assignee_user_id is None

    async def _update(
        self, db: AsyncSession, actor: User, ticket: WorkboardTicket, **changes: str
    ) -> None:
        request = WorkboardUpdateInput.model_validate({"ticket_id": str(ticket.id), **changes})
        draft = await prepare_workboard_update(db, actor.id, request)
        await db.commit()
        receipt = PreferenceWriteReceipt()
        await execute_workboard_update(db, actor.id, draft, receipt)
        assert receipt.committed


class TestAComment:
    @pytest.mark.parametrize("mine", [True, False], ids=["my-ticket", "their-ticket"])
    async def test_a_peer_reads_it(
        self, async_session: AsyncSession, test_user: User, a_model: bool, mine: bool
    ) -> None:
        peer = await _peer(async_session, test_user)
        owner, holder = (test_user, peer) if mine else (peer, test_user)
        ticket = await _ticket(async_session, owner, holder)

        assert await self._comment(async_session, test_user, ticket, "La salle est prise.") == _as(
            "La salle est prise.", signed=a_model
        )

    async def test_nobody_else_reads_it(
        self, async_session: AsyncSession, test_user: User, a_model: bool
    ) -> None:
        ticket = await _ticket(async_session, test_user)

        assert (
            await self._comment(async_session, test_user, ticket, "La salle est prise.")
            == "La salle est prise."
        )

    @pytest.mark.parametrize(
        ("answer", "held_by_a_peer"), [("Oui", False), ("Non", True)], ids=["yes", "no-to-a-peer-s"]
    )
    async def test_an_answer_to_lia_stays_the_word_it_is(
        self,
        async_session: AsyncSession,
        test_user: User,
        a_model: bool,
        answer: str,
        held_by_a_peer: bool,
    ) -> None:
        """« Oui » approves; « Oui » and a sentence would amend, and approve nothing. A ticket
        a peer took over meanwhile can still be refused, in a word they read as it is."""
        holder = await _peer(async_session, test_user) if held_by_a_peer else None
        ticket = await _ticket(async_session, test_user, holder)
        ticket.status = "confirming"
        ticket.pending_action = {
            "draft_type": "email",
            "tool_name": "send_email_tool",
            "draft_content": {"to": "bob@example.com", "subject": "Salle", "body": "Bonjour."},
        }
        await async_session.commit()

        assert await self._comment(async_session, test_user, ticket, answer) == answer
        await async_session.refresh(ticket)
        approved = (ticket.pending_action or {}).get("approved", False)
        assert (ticket.status, approved) == ("done", False) if held_by_a_peer else ("todo", True)

    async def _comment(
        self, db: AsyncSession, actor: User, ticket: WorkboardTicket, body: str
    ) -> str:
        draft = await prepare_workboard_comment(
            db, actor.id, WorkboardCommentInput(ticket_id=ticket.id, body=body)
        )
        await execute_workboard_comment(db, actor.id, draft, PreferenceWriteReceipt())
        row = await db.get(WorkboardComment, draft.command_id)
        assert row is not None
        return row.body


class TestAConnection:
    @pytest.mark.parametrize("note", ["On se connaît du club.", None])
    async def test_the_note_of_a_request(
        self,
        async_session: AsyncSession,
        test_user: User,
        monkeypatch: pytest.MonkeyPatch,
        a_model: bool,
        note: str | None,
    ) -> None:
        monkeypatch.setattr(
            "src.domains.agents.application.peer_request.dispatch_peer_events", AsyncMock()
        )
        stranger = await _user(async_session, f"{uuid4().hex}@example.com", "Alice")
        stranger.discovery_enabled = True
        await async_session.commit()

        draft = await prepare_peer_request(
            async_session,
            test_user.id,
            PeerRequestInput(peer_id=stranger.id, context_message=note),
        )
        await execute_peer_request(async_session, test_user.id, draft, PreferenceWriteReceipt())

        row = await async_session.scalar(select(PeerConnection))
        assert row is not None and row.context_message == _as(note, signed=a_model)

    @pytest.mark.parametrize("comment", ["Le phare au crépuscule.", None])
    async def test_the_comment_of_an_image(
        self,
        async_session: AsyncSession,
        test_user: User,
        monkeypatch: pytest.MonkeyPatch,
        tmp_path: Path,
        a_model: bool,
        comment: str | None,
    ) -> None:
        deliver = AsyncMock(return_value=False)
        monkeypatch.setattr(
            "src.domains.agents.application.peer_image.deliver_shared_image", deliver
        )
        monkeypatch.setattr(settings, "attachments_storage_path", str(tmp_path))
        peer = await _user(async_session, f"{uuid4().hex}@example.com", "Alice")
        pair = await _connection(
            async_session, test_user.id, peer.id, PeerConnectionStatus.ACCEPTED
        )
        image = await _image(async_session, tmp_path, test_user.id)
        await async_session.commit()

        draft = await prepare_peer_image(
            async_session,
            test_user.id,
            PeerImageInput(connection_id=pair.id, attachment_id=image.id, comment=comment),
        )
        await execute_peer_image(async_session, test_user.id, draft, PreferenceWriteReceipt())

        assert deliver.await_args is not None
        assert deliver.await_args.args[0].comment == _as(comment, signed=a_model)

    async def test_a_note_with_no_room_for_the_sentence_is_refused(
        self, async_session: AsyncSession, test_user: User, a_model: bool
    ) -> None:
        stranger = await _user(async_session, f"{uuid4().hex}@example.com", "Alice")
        stranger.discovery_enabled = True
        await async_session.commit()
        request = PeerRequestInput(
            peer_id=stranger.id, context_message="x" * PEERS_CONTEXT_MESSAGE_MAX_CHARS
        )

        if not a_model:
            assert await prepare_peer_request(async_session, test_user.id, request)
            return
        with pytest.raises(OutwardWordsTooLong) as refused:
            await prepare_peer_request(async_session, test_user.id, request)
        room = room_for_words(PEERS_CONTEXT_MESSAGE_MAX_CHARS, "fr")
        assert str(room) in refused.value.model_message


async def test_a_file_sent_by_mail(
    async_session: AsyncSession, test_user: User, monkeypatch: pytest.MonkeyPatch, a_model: bool
) -> None:
    sending = "src.domains.agents.application.email_share_send"
    sent = AsyncMock(return_value=EmailShareResult(route="relay", recipients=1))
    route = ShareRoute.relay(test_user.email, max_file_bytes=100_000)
    monkeypatch.setattr(f"{sending}.resolve_route", AsyncMock(return_value=route))
    monkeypatch.setattr(f"{sending}.rate_limit_email_share", AsyncMock())
    monkeypatch.setattr(f"{sending}.deliver_share", sent)
    saved = await _bookmark(async_session, test_user, None, content="La réponse gardée")
    await async_session.commit()

    draft = await prepare_email_share(
        async_session,
        test_user.id,
        EmailShareSendInput(
            subject="La réponse",
            message="Voici ce que tu demandais.",
            attachment={"kind": "saved_answer", "bookmark_id": saved.id},
        ),
    )
    await async_session.commit()
    await execute_email_share(async_session, test_user.id, draft, PreferenceWriteReceipt())

    assert sent.await_args is not None
    assert sent.await_args.args[1].message == _as("Voici ce que tu demandais.", signed=a_model)
