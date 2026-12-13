"""Which discussion a device's message goes to, on PostgreSQL."""

from __future__ import annotations

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from uuid import UUID, uuid4

import pytest
from fastapi import status
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from src.core.config import settings
from src.core.constants import CONVERSATION_TITLE_MAX_LENGTH
from src.core.conversation_target import ConversationKind
from src.core.exceptions import BaseAPIException
from src.domains.conversations.models import Conversation
from src.domains.external_access import discussions, errors
from src.domains.external_access.discussions import resolve_discussion
from src.domains.users.models import User

pytestmark = [pytest.mark.integration, pytest.mark.asyncio]


@pytest.fixture(autouse=True)
def _one_session(async_session: AsyncSession, monkeypatch: pytest.MonkeyPatch) -> None:
    @asynccontextmanager
    async def session() -> AsyncIterator[AsyncSession]:
        yield async_session

    monkeypatch.setattr(discussions, "get_db_context", session)
    monkeypatch.setattr(settings, "secondary_conversations_enabled", True)


async def _owner(db: AsyncSession) -> User:
    user = User(email=f"disc-{uuid4().hex[:8]}@example.test", hashed_password="x", is_active=True)
    db.add(user)
    await db.flush()
    return user


async def _annex(db: AsyncSession, owner: User, title: str, *, waiting: bool = False) -> UUID:
    identity = uuid4()
    db.add(
        Conversation(
            id=identity,
            runtime_id=identity,
            user_id=owner.id,
            kind=ConversationKind.SECONDARY,
            revision=0,
            title=title,
            title_auto=waiting,
            message_count=0,
            total_tokens=0,
        )
    )
    await db.flush()
    return identity


def _refusal(raised: pytest.ExceptionInfo[BaseAPIException]) -> tuple[int, str]:
    detail = raised.value.detail
    assert isinstance(detail, dict)
    return raised.value.status_code, str(detail["code"])


async def _annexes(db: AsyncSession, owner: User) -> int:
    return int(
        await db.scalar(
            select(func.count())
            .select_from(Conversation)
            .where(
                Conversation.user_id == owner.id,
                Conversation.kind == ConversationKind.SECONDARY,
            )
        )
        or 0
    )


async def test_no_name_is_main_and_main_is_one(async_session: AsyncSession) -> None:
    owner = await _owner(async_session)

    first = await resolve_discussion(owner.id, None, create_if_missing=False, request_id=uuid4())
    again = await resolve_discussion(owner.id, "   ", create_if_missing=False, request_id=uuid4())

    assert first.ref.kind == ConversationKind.MAIN and first.ref.id == again.ref.id
    assert first.view.title is None


async def test_a_name_finds_its_annex_however_it_is_typed(async_session: AsyncSession) -> None:
    owner = await _owner(async_session)
    annex = await _annex(async_session, owner, "  Maison   bleue ")

    found = await resolve_discussion(
        owner.id, "MAISON BLEUE", create_if_missing=False, request_id=uuid4()
    )

    assert (found.ref.id, found.view.kind, found.view.title) == (
        annex,
        ConversationKind.SECONDARY,
        "  Maison   bleue ",
    )


async def test_two_annexes_answering_to_one_name_are_never_guessed_between(
    async_session: AsyncSession,
) -> None:
    owner = await _owner(async_session)
    first = await _annex(async_session, owner, "Maison")
    second = await _annex(async_session, owner, "maison")

    with pytest.raises(BaseAPIException) as refused:
        await resolve_discussion(owner.id, "MAISON", create_if_missing=True, request_id=uuid4())

    assert _refusal(refused) == (status.HTTP_409_CONFLICT, errors.DISCUSSION_AMBIGUOUS)
    detail = refused.value.detail
    assert isinstance(detail, dict)
    assert {candidate["id"] for candidate in detail["candidates"]} == {str(first), str(second)}
    assert await _annexes(async_session, owner) == 2


async def test_an_annex_waiting_for_its_title_is_reachable_by_its_id_alone(
    async_session: AsyncSession,
) -> None:
    owner = await _owner(async_session)
    waiting = await _annex(async_session, owner, "Untitled", waiting=True)

    with pytest.raises(BaseAPIException) as refused:
        await resolve_discussion(owner.id, "Untitled", create_if_missing=False, request_id=uuid4())
    by_id = await resolve_discussion(
        owner.id, str(waiting), create_if_missing=False, request_id=uuid4()
    )

    assert _refusal(refused) == (status.HTTP_404_NOT_FOUND, errors.DISCUSSION_NOT_FOUND)
    assert (by_id.ref.id, by_id.view.title) == (waiting, None)


async def test_another_accounts_discussion_answers_like_one_that_never_was(
    async_session: AsyncSession,
) -> None:
    owner = await _owner(async_session)
    stranger = await _owner(async_session)
    theirs = await _annex(async_session, stranger, "Maison")

    for reference in (str(theirs), "Maison", str(uuid4())):
        with pytest.raises(BaseAPIException) as refused:
            await resolve_discussion(
                owner.id, reference, create_if_missing=False, request_id=uuid4()
            )
        assert _refusal(refused) == (status.HTTP_404_NOT_FOUND, errors.DISCUSSION_NOT_FOUND)


async def test_a_missing_name_is_made_once_whatever_the_retries(
    async_session: AsyncSession,
) -> None:
    owner = await _owner(async_session)
    request_id = uuid4()

    made = await resolve_discussion(
        owner.id, "Garage", create_if_missing=True, request_id=request_id
    )
    retried = await resolve_discussion(
        owner.id, "Garage", create_if_missing=True, request_id=request_id
    )
    named_again = await resolve_discussion(
        owner.id, "garage", create_if_missing=True, request_id=uuid4()
    )

    assert made.ref.id == retried.ref.id == named_again.ref.id
    assert made.view.title == "Garage" and await _annexes(async_session, owner) == 1


async def test_a_missing_name_is_not_made_unless_asked(async_session: AsyncSession) -> None:
    owner = await _owner(async_session)

    with pytest.raises(BaseAPIException) as refused:
        await resolve_discussion(owner.id, "Garage", create_if_missing=False, request_id=uuid4())

    assert _refusal(refused) == (status.HTTP_404_NOT_FOUND, errors.DISCUSSION_NOT_FOUND)
    assert await _annexes(async_session, owner) == 0


async def test_creation_withdrawn_is_said_with_its_code(
    async_session: AsyncSession, monkeypatch: pytest.MonkeyPatch
) -> None:
    owner = await _owner(async_session)
    monkeypatch.setattr(settings, "secondary_conversations_enabled", False)

    with pytest.raises(BaseAPIException) as refused:
        await resolve_discussion(owner.id, "Garage", create_if_missing=True, request_id=uuid4())

    assert _refusal(refused) == (status.HTTP_403_FORBIDDEN, errors.DISCUSSION_CREATION_CLOSED)


async def test_a_name_the_catalogue_refuses_is_an_invalid_request(
    async_session: AsyncSession,
) -> None:
    owner = await _owner(async_session)

    with pytest.raises(BaseAPIException) as refused:
        await resolve_discussion(
            owner.id,
            "x" * (CONVERSATION_TITLE_MAX_LENGTH + 1),
            create_if_missing=True,
            request_id=uuid4(),
        )

    assert _refusal(refused) == (
        status.HTTP_422_UNPROCESSABLE_CONTENT,
        errors.REQUEST_INVALID,
    )
