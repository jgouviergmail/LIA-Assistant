"""Immutable source identity inherited by deferred work, without execution authority."""

from collections.abc import Iterator
from contextlib import contextmanager
from contextvars import ContextVar
from typing import NamedTuple

from src.core.conversation_target import ConversationOrigin, ConversationRef


class InvocationSource(NamedTuple):
    """Public origin of deferred work, without owner tokens or execution authority."""

    target: ConversationRef
    run_id: str
    stream_id: str


_source: ContextVar[ConversationRef | InvocationSource | None] = ContextVar(
    "conversation_source", default=None
)


def current_invocation_source() -> InvocationSource | None:
    """Return the turn coordinates only when the business scope supplied them."""
    source = _source.get()
    return source if isinstance(source, InvocationSource) else None


def current_conversation_source() -> ConversationRef | None:
    """Read the originating generation; None means explicitly unbound account work."""
    source = _source.get()
    return source.target if isinstance(source, InvocationSource) else source


def current_origin() -> ConversationOrigin | None:
    """The generation an act begun now belongs to; None for work outside any turn."""
    source = current_conversation_source()
    return ConversationOrigin.of(source) if source is not None else None


@contextmanager
def conversation_source_scope(source: ConversationRef | InvocationSource | None) -> Iterator[None]:
    """Bind a source through task inheritance, restoring the caller even on cancellation."""
    token = _source.set(source)
    try:
        yield
    finally:
        _source.reset(token)
