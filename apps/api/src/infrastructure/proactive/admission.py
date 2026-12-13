"""What alone may pass the activity cooldown, and what the pass it admits then knows.

The activity cooldown is the LAST gate of :class:`EligibilityChecker`: a refusal
for it means every other gate passed (pinned by test). Something a task holds may
not be able to wait for the person to stop writing to LIA — the heartbeat's
departure advice is told before a time to leave, and a long conversation used to
swallow it (2026-12-08 simulation: 27 to 29 % lost at four messages an hour).

Three rules:

- **a task declares it, by inheritance.** The runner asks only an instance of
  :class:`ExemptsActivityCooldown`; a method that merely exists is never asked —
  a test double has every method.
- **the question is asked inside the pass's accounting.** Answering it may read
  the person's data and call a paid API, so the runner asks it under the pass's
  consultation register and spend tracker, never before them.
- **the pass it admits knows it, and only that pass.** :func:`admitted_past_activity`
  answers True for the account and the pass admitted that way, so the task holds
  itself to what admitted it; the scope is reset when the pass ends.
"""

from __future__ import annotations

from abc import ABC, abstractmethod
from collections.abc import Iterator
from contextlib import contextmanager
from contextvars import ContextVar
from typing import Any

from src.infrastructure.proactive.eligibility import EligibilityReason, EligibilityResult

_ADMITTED_PAST_ACTIVITY: ContextVar[bool] = ContextVar(
    "proactive_admitted_past_activity", default=False
)


class ExemptsActivityCooldown(ABC):
    """A proactive task that something it holds may pass the activity cooldown."""

    @abstractmethod
    async def exempts_from_activity_cooldown(self, user: Any) -> bool:
        """Whether this pass may go on although the person is writing to LIA.

        Asked only when the activity cooldown is the refusal, so every other gate
        has already passed.

        Args:
            user: The account row the pass is for.

        Returns:
            True to admit the pass; the task is then told so through
            :func:`admitted_past_activity`.
        """


def exemption_for(task: object, eligibility: EligibilityResult) -> ExemptsActivityCooldown | None:
    """The task that may still lift a refusal, or None when nothing may.

    Args:
        task: The task of the runner.
        eligibility: What the common gates answered.

    Returns:
        The task itself for a refusal by the activity cooldown, when it declares
        an exemption; None for any other refusal or task.
    """
    if eligibility.reason is EligibilityReason.ACTIVITY_COOLDOWN and isinstance(
        task, ExemptsActivityCooldown
    ):
        return task
    return None


def admitted_past_activity() -> bool:
    """Whether the pass in progress was admitted past the activity cooldown."""
    return _ADMITTED_PAST_ACTIVITY.get()


@contextmanager
def admission_scope(*, past_activity: bool) -> Iterator[None]:
    """Say, for the duration of one pass, how it was admitted.

    Args:
        past_activity: Whether the activity cooldown refused it and the task's
            exemption admitted it.

    Yields:
        Nothing; :func:`admitted_past_activity` answers ``past_activity`` inside.
    """
    token = _ADMITTED_PAST_ACTIVITY.set(past_activity)
    try:
        yield
    finally:
        _ADMITTED_PAST_ACTIVITY.reset(token)
