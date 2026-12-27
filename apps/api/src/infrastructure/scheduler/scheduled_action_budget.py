"""A routine run's time budget, and how many runs a worker holds at once (ADR-265).

One attempt lasts what its model calls may take (``unattended_turn_seconds``, ADR-221); a run is
every attempt at that bound plus the pauses between them, and its reservation lives as long, or
as long as an operator's longer threshold (point 19).

Executor ticks may overlap (ADR-265 amendment 2026-12-26): a tick waits for the slowest action
of its batch, and the routines due meanwhile waited with it (three ticks skipped on 2026-12-26,
up to two minutes late). As many ticks as a live run spans may now be in flight, and they share
ONE bound of concurrency, the worker's: a tick takes free places before it claims, claims no
more routines than the places it took, and each run gives its place back as it ends. A routine
that finds no free place is never claimed into a queue, where a deployment would strand it in
``executing`` until the recovery: it stays due for the next tick.
"""

from __future__ import annotations

import asyncio
import math
import uuid
from collections.abc import Awaitable, Sequence
from dataclasses import dataclass
from typing import Any, Protocol

import structlog

from src.core.config import settings
from src.core.constants import (
    SCHEDULED_ACTIONS_EXECUTOR_INTERVAL_SECONDS,
    SCHEDULED_ACTIONS_MAX_RETRIES,
    SCHEDULED_ACTIONS_RETRY_DELAY_SECONDS,
)
from src.infrastructure.scheduler.out_of_turn_run import (
    unattended_turn_seconds,
    worst_case_run_seconds,
)

logger = structlog.get_logger(__name__)


class RunsOneRoutine(Protocol):
    """What runs one claimed routine: the executor's ``execute_single_action``."""

    def __call__(
        self, *, action_id: uuid.UUID, user_id: uuid.UUID, execution_token: uuid.UUID | None
    ) -> Awaitable[str]:
        """Run the routine under its reservation; an empty answer is a skip."""
        ...


@dataclass
class _Places:
    """The worker's places for running actions on one event loop, and how many are held."""

    held: int = 0


#: The worker's places, per event loop: one loop is one worker's life (a test's, apart).
_places: tuple[asyncio.AbstractEventLoop, _Places] | None = None


def attempt_bound_seconds() -> int:
    """How long one attempt of a routine may last, read by its run and its recovery.

    Returns:
        The bound, in seconds.
    """
    return unattended_turn_seconds(settings.scheduled_actions_execution_timeout_seconds)


def reservation_lifetime_seconds() -> int:
    """How long a live tick may hold its reservation: the recovery's threshold.

    The worst case of a run (every attempt at its bound, plus the pauses between them), or
    the configured threshold when an operator set a longer one. With the defaults, the
    setting alone fell under that worst case, and the recovery could hand a live run's
    routine to the next tick: two runs (point 19).

    Returns:
        The threshold, in seconds.
    """
    return max(
        settings.scheduled_actions_stale_timeout_minutes * 60,
        worst_case_run_seconds(
            attempt_bound_seconds(),
            SCHEDULED_ACTIONS_MAX_RETRIES + 1,
            SCHEDULED_ACTIONS_RETRY_DELAY_SECONDS,
        ),
    )


def ticks_in_flight() -> int:
    """How many executor ticks may run at once: as many as a live run spans, plus one.

    A tick holds its batch until the batch ends, and the longest a run can live is the
    recovery's threshold. Past this many, a tick is skipped again, and that is then a real
    anomaly: a run outliving its own budget.

    Returns:
        ``ceil(reservation lifetime / tick interval) + 1``.
    """
    return (
        math.ceil(reservation_lifetime_seconds() / SCHEDULED_ACTIONS_EXECUTOR_INTERVAL_SECONDS) + 1
    )


def reserve_places(wanted: int) -> int:
    """Take up to ``wanted`` of the worker's free places for running actions.

    ONE bound for every tick of the worker however many overlap
    (``scheduled_actions_max_concurrency``). Synchronous on the event loop, so two ticks never
    take the same place: a tick claims at most what it took
    (``get_and_lock_due_actions(limit=...)``), gives back what it did not claim, and each run
    gives back its own place as it ends (:func:`release_places`).

    Args:
        wanted: How many places the tick could use (its batch size).

    Returns:
        How many it now holds: zero when every place runs an action.
    """
    places = _loop_places()
    granted = max(0, min(wanted, settings.scheduled_actions_max_concurrency - places.held))
    places.held += granted
    return granted


def release_places(count: int) -> None:
    """Give back ``count`` places taken by :func:`reserve_places`.

    Args:
        count: How many; zero gives back nothing.
    """
    if count <= 0:
        return
    places = _loop_places()
    if count > places.held:
        # More given back than held is a defect of the accounting: said, never hidden, and
        # the count never goes below zero (it would admit more runs than the bound).
        logger.warning("scheduled_action_places_over_released", held=places.held, count=count)
        count = places.held
    places.held -= count


def places_held() -> int:
    """How many of the worker's places a claimed routine holds (for the tick's log)."""
    return _loop_places().held


async def run_batch(
    action_refs: Sequence[tuple[uuid.UUID, uuid.UUID, uuid.UUID | None]],
    stats: dict[str, Any],
    execute: RunsOneRoutine,
) -> None:
    """Run the claimed routines at once, each on the place its tick took for it.

    Each call opens its own DB session and handles its own success/failure marking, so
    running several at once respects the rule that an AsyncSession is never shared across
    tasks. Executing them one at a time made the tick cost the SUM of the batch: 373 ticks
    measured in production with a 0.01s median but a tail at 26s, 51s, 81s and 187s.

    Args:
        action_refs: ``(action id, owner id, reservation token)`` of each claimed routine.
        stats: The tick's counters, updated with each outcome.
        execute: What runs one routine (the executor's ``execute_single_action``).
    """
    unstarted = len(action_refs)

    async def _run_one(
        action_id: uuid.UUID, action_user_id: uuid.UUID, token: uuid.UUID | None
    ) -> str:
        """Execute one action, give its place back, and return its outcome."""
        nonlocal unstarted
        unstarted -= 1
        try:
            response = await execute(
                action_id=action_id,
                user_id=action_user_id,
                execution_token=token,
            )
            return "success" if response else "skipped"
        except Exception as e:
            logger.error(
                "scheduled_action_process_error",
                action_id=str(action_id),
                error_type=type(e).__name__,
            )
            logger.debug(
                "scheduled_action_process_error_details", action_id=str(action_id), exc_info=e
            )
            # execute_single_action handles its own failure marking. If it raises
            # unexpectedly, the action stays in 'executing' and recover_stale_executing
            # resets it.
            return "failed"
        finally:
            release_places(1)

    try:
        # return_exceptions=True so one sibling can never cancel the batch; _run_one
        # already converts every failure into an outcome, this is the belt to that pair
        # of braces.
        outcomes = await asyncio.gather(
            *(_run_one(action_id, user_id, token) for action_id, user_id, token in action_refs),
            return_exceptions=True,
        )
    finally:
        # A run cancelled before it began never reached its own release.
        release_places(unstarted)

    for outcome in outcomes:
        stats["processed"] += 1
        if isinstance(outcome, BaseException):
            stats["failed"] += 1
            logger.error("scheduled_action_batch_task_error", error_type=type(outcome).__name__)
        else:
            stats[outcome] += 1


def _loop_places() -> _Places:
    """The places of the running event loop, made at its first use."""
    global _places
    loop = asyncio.get_running_loop()
    if _places is None or _places[0] is not loop:
        _places = (loop, _Places())
    return _places[1]


__all__ = [
    "attempt_bound_seconds",
    "places_held",
    "release_places",
    "reservation_lifetime_seconds",
    "reserve_places",
    "run_batch",
    "ticks_in_flight",
]
