"""Peer-message archive contract — the delivery WRITER vs the CRM READER.

The Relations CRM reads delivered peer messages back from the recipient's
conversation archive. That read is only sound if the metadata the delivery
engine writes is exactly what the reader looks for, and nothing else can
imitate it. Writer and reader sit in different layers
(``infrastructure/scheduler`` vs ``domains/relations``) with no type system
between them — this module is the contract.

What must hold:

- a delivered relayed message archives ``message_metadata["type"] ==
  PROACTIVE_PEER_MESSAGE_TYPE``, obtained through the REAL dispatcher
  composition (``f"proactive_{task_type}"``), never a re-implementation of it;
- the sender's id and display name travel under the contract keys, so the CRM
  can attribute the message without a name match;
- NO other peers dispatch can produce that type: lifecycle events (request,
  accepted, declined, removed) and the sender's own delivery notice must stay
  distinguishable, or an "X accepted your request" notice would surface in the
  CRM as a message received from X.
"""

from __future__ import annotations

from types import SimpleNamespace
from typing import Any
from unittest.mock import AsyncMock, patch
from uuid import uuid4

import pytest
from sqlalchemy.ext.asyncio import AsyncSession

from src.domains.peers.constants import (
    PEER_MESSAGE_TASK_TYPE,
    PEER_META_SENDER_ID,
    PEER_META_SENDER_NAME,
    PEER_UNKNOWN_DISPLAY_NAME,
    PROACTIVE_PEER_MESSAGE_TYPE,
)
from src.infrastructure.proactive.notification import NotificationDispatcher
from src.infrastructure.scheduler import peer_delivery_runner as delivery

pytestmark = pytest.mark.unit


async def _capture_archived_metadata(*, task_type: str, metadata: dict[str, Any]) -> dict[str, Any]:
    """Run the REAL dispatcher archive path; return what it persisted.

    Only the archive channel is enabled: FCM/SSE/channels are irrelevant to the
    contract and would need infrastructure the unit tier does not have.

    Args:
        task_type: Proactive task type, as the caller passes it.
        metadata: Caller-supplied metadata (merged by the dispatcher).

    Returns:
        The metadata dict handed to ``ConversationService.archive_message``.
    """
    captured: dict[str, Any] = {}

    class _ConversationServiceStub:
        async def get_or_create_conversation(
            self, user_id: Any, db: Any, language: str | None = None
        ) -> SimpleNamespace:
            return SimpleNamespace(id=uuid4())

        async def archive_message(
            self,
            conversation_id: Any,
            role: str,
            content: str,
            metadata: dict[str, Any],
            db: Any,
            *,
            administration_notice: bool = False,
        ) -> SimpleNamespace:
            captured.update(metadata)
            return SimpleNamespace(id=uuid4())

    with patch("src.domains.conversations.service.ConversationService", _ConversationServiceStub):
        dispatcher = NotificationDispatcher(
            fcm_enabled=False, sse_enabled=False, channel_enabled=False
        )
        await dispatcher.dispatch(
            user=SimpleNamespace(id=uuid4(), language="fr"),
            content="Jérôme vous fait dire qu'il sera en retard.",
            task_type=task_type,
            target_id=str(uuid4()),
            metadata=metadata,
            db=AsyncMock(spec=AsyncSession),
        )
    return captured


class TestDeliveredMessageContract:
    """What the CRM reader is allowed to rely on."""

    async def test_archived_type_is_the_reader_constant(self) -> None:
        archived = await _capture_archived_metadata(task_type=PEER_MESSAGE_TASK_TYPE, metadata={})
        # The dispatcher composes f"proactive_{task_type}" internally — this
        # proves the constant matches that composition, not a copy of it.
        assert archived["type"] == PROACTIVE_PEER_MESSAGE_TYPE

    async def test_sender_identity_travels_under_the_contract_keys(self) -> None:
        sender_id = uuid4()
        archived = await _capture_archived_metadata(
            task_type=PEER_MESSAGE_TASK_TYPE,
            metadata={
                PEER_META_SENDER_ID: str(sender_id),
                PEER_META_SENDER_NAME: "Jérôme Lefèvre",
            },
        )
        assert archived[PEER_META_SENDER_ID] == str(sender_id)
        assert archived[PEER_META_SENDER_NAME] == "Jérôme Lefèvre"


class TestNoOtherPeersDispatchCanImitateIt:
    """Every other peers notification must stay distinguishable."""

    @pytest.mark.parametrize(
        "kind",
        ["request_created", "request_accepted", "request_declined", "connection_removed"],
    )
    def test_lifecycle_event_task_types_differ(self, kind: str) -> None:
        from src.domains.peers.notifications import _body_for

        task_type, _body = _body_for(
            kind,
            SimpleNamespace(id=uuid4(), full_name="Marie Leroy"),
            SimpleNamespace(context_message=None),
            "fr",
        )
        assert f"proactive_{task_type}" != PROACTIVE_PEER_MESSAGE_TYPE

    async def test_sender_delivery_notice_differs(self) -> None:
        from collections.abc import AsyncIterator
        from contextlib import asynccontextmanager
        from unittest.mock import MagicMock

        from sqlalchemy.ext.asyncio import AsyncSession

        from src.domains.peers.models import PeerMessage
        from src.domains.users.models import User

        sender = User(id=uuid4(), language="fr", full_name="Sender", is_active=True)
        recipient = User(id=uuid4(), language="en", full_name="Recipient", is_active=True)
        message = PeerMessage(
            id=uuid4(), sender_id=sender.id, recipient_id=recipient.id, delivered_text="Received"
        )
        db = MagicMock(spec=AsyncSession)
        db.get = AsyncMock(side_effect=[sender, recipient, message])
        db.commit = AsyncMock()

        @asynccontextmanager
        async def context() -> AsyncIterator[AsyncSession]:
            yield db

        with (
            patch.object(delivery, "get_db_context", context),
            patch.object(delivery, "NotificationDispatcher") as dispatcher,
        ):
            dispatcher.return_value.dispatch = AsyncMock()
            await delivery.notify_result(message, "delivered")
        first, second = dispatcher.return_value.dispatch.await_args_list
        assert f"proactive_{first.kwargs['task_type']}" == PROACTIVE_PEER_MESSAGE_TYPE
        assert f"proactive_{second.kwargs['task_type']}" != PROACTIVE_PEER_MESSAGE_TYPE


class TestUnknownSenderPlaceholder:
    """The '?' fallback is shared, so the CRM can reject it in one place."""

    def test_notifications_display_name_uses_the_constant(self) -> None:
        from src.domains.peers.notifications import _display_name

        assert _display_name(None) == PEER_UNKNOWN_DISPLAY_NAME
        assert _display_name(SimpleNamespace(full_name=None)) == PEER_UNKNOWN_DISPLAY_NAME
        assert _display_name(SimpleNamespace(full_name="Marie")) == "Marie"


class TestTheSenderNoticeReturnsWhereTheMessageWasSent:
    """ADR-378 amendment 2026-11-14: a message sent from an annex is told about there."""

    async def test_the_delivery_notice_carries_the_message_origin(self) -> None:
        from collections.abc import AsyncIterator
        from contextlib import asynccontextmanager
        from unittest.mock import MagicMock

        from sqlalchemy.ext.asyncio import AsyncSession

        from src.core.conversation_target import ConversationOrigin
        from src.domains.peers.models import PeerMessage
        from src.domains.users.models import User

        sender = User(id=uuid4(), language="fr", full_name="Sender", is_active=True)
        recipient = User(id=uuid4(), language="en", full_name="Recipient", is_active=True)
        origin = ConversationOrigin(uuid4(), 4)
        message = PeerMessage(
            id=uuid4(), sender_id=sender.id, recipient_id=recipient.id, delivered_text="Received"
        )
        message.keep_origin(origin)
        db = MagicMock(spec=AsyncSession)
        db.get = AsyncMock(side_effect=[sender, recipient, message])
        db.commit = AsyncMock()

        @asynccontextmanager
        async def context() -> AsyncIterator[AsyncSession]:
            yield db

        with (
            patch.object(delivery, "get_db_context", context),
            patch.object(delivery, "NotificationDispatcher") as dispatcher,
        ):
            dispatcher.return_value.dispatch = AsyncMock()
            await delivery.notify_result(message, "delivered")
        to_recipient, to_sender = dispatcher.return_value.dispatch.await_args_list
        # The recipient's copy is theirs: no origin of the sender's ever reaches it.
        assert to_recipient.kwargs.get("origin") is None
        assert to_sender.kwargs["origin"] == origin

    async def test_a_message_queued_in_a_turn_keeps_its_discussion(self) -> None:
        from unittest.mock import MagicMock

        from src.core.conversation_source import conversation_source_scope
        from src.core.conversation_target import ConversationKind, ConversationRef
        from src.domains.peers.repository import PeersRepository

        annex = ConversationRef(uuid4(), uuid4(), ConversationKind.SECONDARY, 9, uuid4())
        db = MagicMock()
        db.flush = AsyncMock()
        with conversation_source_scope(annex):
            from src.core.conversation_source import current_origin

            row = await PeersRepository(db).enqueue_message(
                uuid4(), uuid4(), uuid4(), "Hello", origin=current_origin()
            )
        assert (row.origin_conversation_id, row.origin_conversation_revision) == (annex.id, 9)
