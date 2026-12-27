"""What LIA learns from the exchanges a voice held alone (ADR-299 R4, ADR-301).

A delegated turn ran the six post-response extractions inside the graph. A voice-only
exchange ran in no graph, so its words would reach no memory and no interest: the end of
the session (``voice_session_closing``) hands them here, to the same two extractors the
response node schedules, each thing the person said as a typed turn would be.
"""

from __future__ import annotations

import uuid
from collections.abc import Awaitable, Callable, Iterator

import structlog
from langchain_core.messages import AIMessage, BaseMessage, HumanMessage

from src.domains.agents.services.memory_extractor import extract_memories_background
from src.domains.chat.service import TrackingContext
from src.domains.interests.services import extract_interests_background
from src.infrastructure.async_utils import safe_fire_and_forget
from src.infrastructure.llm.user_message_embedding import is_trivial_message

logger = structlog.get_logger(__name__)


def voice_turn_messages(rows: list[tuple[str, str]]) -> list[BaseMessage]:
    """The archived voice-only rows as the extractors read them."""
    messages: list[BaseMessage] = []
    for role, text in rows:
        if not text.strip():
            continue
        messages.append(HumanMessage(content=text) if role == "user" else AIMessage(content=text))
    return messages


def _heard_at_each_turn(messages: list[BaseMessage]) -> Iterator[list[BaseMessage]]:
    """The session as it stood at each thing the person said, the empty words left out.

    An extractor reads the LAST message of the person (``domains/shared/extraction_targets``):
    a session handed whole would teach its last words alone. A spoken « ok » costs no
    provider call, as a typed one costs none.
    """
    for index, message in enumerate(messages):
        if isinstance(message, HumanMessage) and not is_trivial_message(str(message.content)):
            yield messages[: index + 1]


async def _learn(
    *,
    user_id: uuid.UUID,
    memory_enabled: bool,
    conversation_id: uuid.UUID,
    run_id: str,
    messages: list[BaseMessage],
    language: str,
    timezone: str,
) -> None:
    """Run both extractors on each thing the person said, on one accounting."""
    session_id = f"live_{run_id}"
    async with TrackingContext(run_id, user_id, session_id, conversation_id):
        for heard in _heard_at_each_turn(messages):
            if memory_enabled:
                await extract_memories_background(
                    str(user_id),
                    heard,
                    session_id,
                    personality_instruction=None,
                    conversation_id=str(conversation_id),
                    parent_run_id=run_id,
                    user_timezone=timezone,
                )
            await extract_interests_background(
                str(user_id),
                heard,
                session_id,
                conversation_id=str(conversation_id),
                user_language=language,
                parent_run_id=run_id,
                user_timezone=timezone,
            )


async def _learn_then(
    learning: Awaitable[None], after: Callable[[], Awaitable[None]] | None
) -> None:
    """The learning, then what follows it — whatever the learning raised."""
    try:
        await learning
    finally:
        if after is not None:
            await after()


async def schedule_voice_learning(
    *,
    user_id: uuid.UUID,
    memory_enabled: bool,
    conversation_id: uuid.UUID,
    run_id: str,
    rows: list[tuple[str, str]],
    language: str,
    timezone: str,
    run_inline: bool = False,
    after: Callable[[], Awaitable[None]] | None = None,
) -> None:
    """Hand the voice-only exchanges to the extractors, never raising.

    They run under the person's own switch (memory) and the operator's capabilities
    (both extractors read them at the act), and under the session's run id: a
    ``TrackingContext`` published here, since these extractors spend on the ambient
    tracker (the TURN road).

    Args:
        user_id: The account.
        memory_enabled: The person's own memory switch (the interests have none).
        conversation_id: The conversation the rows belong to.
        run_id: The session's run id — what the spend is filed under.
        rows: ``(role, text)`` of every voice-only row, in order.
        language: The person's backend-canonical language.
        timezone: The person's display zone (IANA name), the exchanges are stamped in.
        run_inline: Tests only — await instead of scheduling.
        after: Run once the learning's spend is persisted — even when the
            learning failed, since the tracker persists what it spent then
            too; never when there was nothing to learn.
    """
    messages = voice_turn_messages(rows)
    if not messages:
        return
    # Only PRIMITIVES cross into the background task: an ORM row belongs to
    # the request's session, which is gone by the time the task runs.
    coroutine = _learn_then(
        _learn(
            user_id=user_id,
            memory_enabled=memory_enabled,
            conversation_id=conversation_id,
            run_id=run_id,
            messages=messages,
            language=language,
            timezone=timezone,
        ),
        after,
    )
    if run_inline:
        try:
            await coroutine
        except Exception as exc:  # noqa: BLE001 - learning must never break the end of a session
            logger.warning("voice_learning_failed", run_id=run_id, error_type=type(exc).__name__)
        return
    safe_fire_and_forget(coroutine, name=f"voice_learning_{run_id}", run_id=run_id)


__all__ = ["schedule_voice_learning", "voice_turn_messages"]
