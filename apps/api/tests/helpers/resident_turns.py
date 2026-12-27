"""The real turn door of a lived-in account, over a graph a test plays.

Only the graph's body is a test's own (``AgentService._stream_with_new_services``): the
admission, the execution and its close, the discussions, the question store and the door are
production code, on the test's PostgreSQL and Redis.
"""

from __future__ import annotations

import time
from collections.abc import AsyncGenerator, Callable
from typing import Any
from uuid import UUID, uuid4

import pytest
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession, async_sessionmaker

from src.core.config import settings
from src.core.conversation_target import ConversationRef
from src.domains.agents.api import resident_gateway, stream_gates
from src.domains.agents.api.schemas import ChatStreamChunk
from src.domains.agents.api.service import AgentService
from src.domains.agents.utils import HITLStore
from src.domains.conversations.models import ConversationMessage
from src.domains.usage_limits.schemas import UsageLimitStatus
from src.domains.usage_limits.service import UsageLimitCheckResult, UsageLimitService
from src.domains.users.models import User
from src.infrastructure.cache.redis import get_redis_cache
from src.infrastructure.database import session as database
from src.infrastructure.resident.assistant_gateway import ResidentAssistantGateway

#: A graph's body, called as the turn calls it.
GraphBody = Callable[..., AsyncGenerator[ChatStreamChunk]]


def door_over(
    body: GraphBody, *, engine: AsyncEngine, monkeypatch: pytest.MonkeyPatch
) -> ResidentAssistantGateway:
    """The real door, every session of the application opened on the test's server.

    Args:
        body: What stands for the graph.
        engine: The test's engine.
        monkeypatch: The test's own.

    Returns:
        The door, as the startup composes it.
    """

    async def no_refusal(_: object) -> None:
        return None

    async def allowed(_: object) -> UsageLimitCheckResult:
        return UsageLimitCheckResult(True, UsageLimitStatus.OK, None, None)

    monkeypatch.setattr(
        database, "AsyncSessionLocal", async_sessionmaker(engine, expire_on_commit=False)
    )
    monkeypatch.setattr(stream_gates, "usage_limit_error_chunk", no_refusal)
    monkeypatch.setattr(stream_gates, "capture_location_fire_and_forget", lambda *_: None)
    monkeypatch.setattr(AgentService, "_stream_with_new_services", body)
    monkeypatch.setattr(UsageLimitService, "check_user_allowed", staticmethod(allowed))
    monkeypatch.setattr(settings, "background_runs_cancel_poll_seconds", 0.05)
    return resident_gateway.build_resident_gateway()


async def commit_holder(engine: AsyncEngine, identities: list[UUID]) -> UUID:
    """Commit an account a turn can run for, registered for removal.

    Its address is one the run context accepts: it refuses a reserved domain (``.test``).

    Args:
        engine: The test's engine.
        identities: The scope's registry (``committed_user_ids``).

    Returns:
        The account's id.
    """
    owner = uuid4()
    async with AsyncSession(engine) as db:
        db.add(
            User(
                id=owner,
                email=f"resident-{owner.hex[:12]}@example.com",
                full_name="Fictional lived-in account",
                is_active=True,
                is_verified=True,
                timezone="Pacific/Auckland",
                language="fr",
            )
        )
        await db.flush()
        identities.append(owner)
        await db.commit()
    return owner


async def question_store() -> HITLStore:
    """The store a waiting question is kept in."""
    return HITLStore(redis_client=await get_redis_cache(), ttl_seconds=120)


async def card_asked(
    target: ConversationRef,
    run_id: str,
    request: dict[str, Any],
    *,
    question_id: str,
    question: str,
) -> tuple[ChatStreamChunk, ...]:
    """What a turn that stops on a card leaves behind: the question, kept then streamed.

    Args:
        target: The discussion.
        run_id: The turn's run.
        request: The action it asks to confirm, as the critique node writes it.
        question_id: The question's id.
        question: Its words, as the card shows them.

    Returns:
        The chunks the turn ends with.
    """
    await (await question_store()).save_interrupt(
        str(target.runtime_id),
        {
            "action_requests": [request],
            "count": 1,
            "run_id": run_id,
            "interrupt_ts": str(time.time()),
            "message_id": question_id,
            "generated_question": question,
        },
    )
    return (
        ChatStreamChunk(
            type="hitl_interrupt_metadata",
            content="",
            metadata={"message_id": question_id, "action_requests": [request]},
        ),
        ChatStreamChunk(
            type="hitl_interrupt_complete",
            content="",
            metadata={"message_id": question_id, "generated_question": question},
        ),
    )


async def answer_given(
    engine: AsyncEngine, target: ConversationRef, run_id: str, text: str
) -> tuple[ChatStreamChunk, ...]:
    """What a turn that ends on an answer leaves behind: the row, then its last chunks.

    Args:
        engine: The test's engine.
        target: The discussion.
        run_id: The turn's run.
        text: The answer.

    Returns:
        The chunks the turn ends with.
    """
    async with AsyncSession(engine) as db:
        db.add(
            ConversationMessage(
                conversation_id=target.id,
                role="assistant",
                content=text,
                message_metadata={"run_id": run_id},
            )
        )
        await db.commit()
    return (
        ChatStreamChunk(type="content_replacement", content=text),
        ChatStreamChunk(type="done", content=""),
    )


__all__ = [
    "GraphBody",
    "answer_given",
    "card_asked",
    "commit_holder",
    "door_over",
    "question_store",
]
