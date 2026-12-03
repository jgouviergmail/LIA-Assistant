"""One admitted operation's immutable configuration and private execution facts."""

import asyncio
from collections.abc import Awaitable, Iterator
from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import dataclass
from datetime import datetime
from uuid import UUID

from src.core.config import settings
from src.core.constants import (
    LLM_RUN_BOUND_MARGIN_SECONDS,
    MEDIA_AI_SOURCE_READ_SECONDS,
    MEDIA_CURATOR_LLM_TYPE,
    MEDIA_TRANSLATION_LLM_TYPE,
)
from src.core.llm_agent_config import LLMAgentConfig
from src.core.llm_config_helper import (
    llm_call_timeout_seconds,
    resolve_context_window_for_slot,
    short_answer_config,
)
from src.core.llm_usage import LLMUsage
from src.domains.media.ai.request_schemas import MediaAIMetadata, MediaOperation


@dataclass(frozen=True, slots=True)
class RequestConfig:
    """The model, its window and transport wait captured before admission."""

    slot: str
    llm: LLMAgentConfig
    window: int
    timeout_seconds: float


@dataclass(frozen=True, slots=True)
class RequestOwner:
    """Only an insertion committed by this invocation confers execution authority."""

    user_id: UUID
    request_id: UUID
    token: UUID
    run_id: str
    config: RequestConfig
    deadline: datetime


@dataclass(slots=True)
class Execution:
    """Per-request facts, never stored on a singleton or shared with another account."""

    owner: RequestOwner
    sent: bool = False
    usage: LLMUsage | None = None


_CURRENT: ContextVar[Execution | None] = ContextVar("media_ai_request", default=None)


def current_request() -> Execution | None:
    """The active receipt's execution, when this door was reached from the page."""
    return _CURRENT.get()


@contextmanager
def request_scope(owner: RequestOwner) -> Iterator[Execution]:
    """Hold no database session while source and model work run."""
    execution = Execution(owner)
    token = _CURRENT.set(execution)
    try:
        yield execution
    finally:
        _CURRENT.reset(token)


def request_config(operation: MediaOperation) -> RequestConfig:
    """Freeze the slot once; metadata and admission use the same calculation."""
    slot = MEDIA_TRANSLATION_LLM_TYPE if operation == "translate" else MEDIA_CURATOR_LLM_TYPE
    config = short_answer_config(slot).model_copy(deep=True)
    wait = llm_call_timeout_seconds(slot, snapshot=config)
    return RequestConfig(
        slot,
        config,
        resolve_context_window_for_slot(slot, snapshot=config).tokens,
        MEDIA_AI_SOURCE_READ_SECONDS + wait + LLM_RUN_BOUND_MARGIN_SECONDS,
    )


def request_metadata() -> MediaAIMetadata:
    """A new gesture rereads settings; a replay keeps its original deadline."""
    operations: tuple[MediaOperation, ...] = ("tonight", "search", "why", "translate")
    return MediaAIMetadata(
        timeout_seconds={
            operation: request_config(operation).timeout_seconds for operation in operations
        },
        poll_budget_seconds=settings.media_stream_poll_max_seconds,
    )


async def read_source[T](work: Awaitable[T]) -> T:
    """Bound the source phase separately so it cannot consume a model's configured time."""
    async with asyncio.timeout(MEDIA_AI_SOURCE_READ_SECONDS):
        return await work
