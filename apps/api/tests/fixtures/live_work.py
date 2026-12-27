"""Detached admission doubles for provider unit tests; native tests exercise SQL ownership."""

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from unittest.mock import AsyncMock
from uuid import UUID, uuid4

import pytest

from src.core.conversation_execution import LiveAdmission, ReservedWork
from src.core.conversation_selection import ConversationSelection
from src.core.conversation_target import ConversationKind, ConversationRef
from src.core.reservation_work import reservation_work_scope
from src.domains.live.service import LiveService
from src.domains.users.models import User


def _work(user_id: UUID, target_id: UUID, revision: int, session_id: str) -> ReservedWork:
    """Provide a complete server-owned identity, never a loose dictionary or cast."""
    target = ConversationRef(user_id, target_id, ConversationKind.MAIN, revision, uuid4())
    admission = LiveAdmission(
        uuid4(),
        target,
        f"live_session_{session_id}",
        session_id,
        uuid4(),
        uuid4(),
        1,
    )
    return ReservedWork(admission, uuid4(), uuid4(), uuid4(), "request")


@pytest.fixture
def detached_live_work(monkeypatch: pytest.MonkeyPatch) -> None:
    """Isolate provider policy tests from SQL; test_bound_archive uses the real service and DB."""
    primary_id = uuid4()

    async def prepare_owner(owner: UUID) -> None:
        """Provider unit tests contain no legacy SQL reservation."""

    monkeypatch.setattr("src.domains.live.session_start.prepare_live_retirement", prepare_owner)

    async def not_closing(owner: UUID) -> bool:
        """No session is closing its books; the exclusivity tests say otherwise."""
        return False

    monkeypatch.setattr("src.domains.live.session_start.live_session_closing", not_closing)

    async def no_phone_call(owner: UUID) -> bool:
        """No call is in flight; the exclusivity tests say otherwise, native tests read SQL."""
        return False

    for door in (
        "src.domains.live.session_start",
        "src.domains.live.standby",
        "src.domains.training.live_runtime",
    ):
        monkeypatch.setattr(f"{door}.phone_call_in_progress", no_phone_call)

    async def provider_ready() -> None:
        """Native tests cover the SQL fence; this suite exercises provider decisions."""

    monkeypatch.setattr("src.domains.live.service.require_live_work", provider_ready)
    monkeypatch.setattr("src.domains.live.offer_exchange.require_live_work", provider_ready)
    monkeypatch.setattr(
        "src.domains.live.standby.release_live_capacity_when_joined", provider_ready
    )

    async def capacity_ready(*, language: str) -> None:
        """Provider unit tests receive capacity; native tests race the real SQL claim."""

    monkeypatch.setattr("src.infrastructure.streaming.live_capacity._claim", capacity_ready)
    monkeypatch.setattr(
        "src.infrastructure.streaming.live_capacity.release_live_capacity_when_joined",
        provider_ready,
    )

    @asynccontextmanager
    async def session_scope(
        service: LiveService, user: User, session_id: str, *, language: str, closing: bool = False
    ) -> AsyncIterator[ReservedWork]:
        record = await service._owned_record(user, session_id, language=language)
        target_id = record.lia_conversation_id or primary_id
        work = _work(user.id, target_id, record.lia_conversation_revision or 0, session_id)
        with reservation_work_scope(work):
            yield work

    @asynccontextmanager
    async def opening_scope(
        service: LiveService,
        user: User,
        selection: ConversationSelection,
        *,
        session_id: str,
        run_id: str,
        language: str,
    ) -> AsyncIterator[ReservedWork]:
        target_id = selection.conversation_id or primary_id
        work = _work(user.id, target_id, selection.conversation_revision or 0, session_id)
        with reservation_work_scope(work):
            yield work

    monkeypatch.setattr("src.domains.live.service.session_work", session_scope)
    monkeypatch.setattr("src.domains.live.session_start.opening_work", opening_scope)
    monkeypatch.setattr(
        "src.domains.conversations.reservation_repository.ConversationReservationRepository.take_standby_recaps",
        AsyncMock(return_value=[]),
    )
