"""A durable caller owns retries across every request shape, not just its SDK."""

from collections.abc import Iterator
from contextlib import contextmanager
from contextvars import ContextVar

_single_attempt: ContextVar[bool] = ContextVar("llm_single_attempt", default=False)


def relaunch_forbidden() -> bool:
    """Whether this caller must return before any second provider invocation."""
    return _single_attempt.get()


@contextmanager
def one_attempt_policy() -> Iterator[None]:
    """Scope a no-relaunch policy to this asynchronous task, restoring its caller's policy."""
    token = _single_attempt.set(True)
    try:
        yield
    finally:
        _single_attempt.reset(token)
