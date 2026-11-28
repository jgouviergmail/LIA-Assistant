"""FSRS-6 spaced-repetition scheduling for the notebook, without random fuzz.

A faithful port of the scheduler of Open Spaced Repetition's reference implementation
(py-fsrs, MIT License, Copyright (c) 2022 Open Spaced Repetition), with its default
parameters, learning and relearning steps; ``tests/.../fsrs_golden.json`` holds sequences
the reference produced, which this module must reproduce. Fuzzing is left out on purpose:
a due date the person reads is the one the scheduler computed. The upstream copyright
and permission notice is retained in the adjacent ``FSRS_LICENSE.txt``.
"""

import math
from dataclasses import dataclass, replace
from datetime import UTC, datetime, timedelta
from typing import Final, Literal

State = Literal["learning", "review", "relearning"]

#: Again, Hard, Good, Easy.
AGAIN: Final = 1
HARD: Final = 2
GOOD: Final = 3
EASY: Final = 4

DEFAULT_PARAMETERS: Final[tuple[float, ...]] = (
    0.212,
    1.2931,
    2.3065,
    8.2956,
    6.4133,
    0.8334,
    3.0194,
    0.001,
    1.8722,
    0.1666,
    0.796,
    1.4835,
    0.0614,
    0.2629,
    1.6483,
    0.6014,
    1.8729,
    0.5425,
    0.0912,
    0.0658,
    0.1542,
)
DESIRED_RETENTION: Final = 0.9
LEARNING_STEPS: Final = (timedelta(minutes=1), timedelta(minutes=10))
RELEARNING_STEPS: Final = (timedelta(minutes=10),)
MAXIMUM_INTERVAL_DAYS: Final = 36500
STABILITY_MIN: Final = 0.001
DIFFICULTY_MIN: Final = 1.0
DIFFICULTY_MAX: Final = 10.0

_W = DEFAULT_PARAMETERS
_DECAY: Final = -_W[20]
_FACTOR: Final = 0.9 ** (1 / _DECAY) - 1


@dataclass(frozen=True)
class Memory:
    """What the scheduler knows of one entry: its state, strength and next due instant."""

    state: State
    step: int | None
    stability: float | None
    difficulty: float | None
    due: datetime
    last_review: datetime | None
    reps: int = 0
    lapses: int = 0


def _utc(instant: datetime) -> datetime:
    if instant.tzinfo is None or instant.utcoffset() is None:
        raise ValueError("timezone_required")
    return instant.astimezone(UTC)


def new_memory(now: datetime) -> Memory:
    """An entry never reviewed: due at once, with no strength yet."""
    return Memory("learning", 0, None, None, _utc(now), None)


def retrievability(memory: Memory, now: datetime) -> float:
    """The predicted probability of recalling the entry at ``now``."""
    if memory.last_review is None or memory.stability is None:
        return 0.0
    elapsed = max(0, (_utc(now) - memory.last_review).days)
    return float((1 + _FACTOR * elapsed / memory.stability) ** _DECAY)


def _stability(value: float) -> float:
    return max(value, STABILITY_MIN)


def _difficulty_bound(value: float) -> float:
    return min(max(value, DIFFICULTY_MIN), DIFFICULTY_MAX)


def _initial_stability(rating: int) -> float:
    return _stability(_W[rating - 1])


def _initial_difficulty(rating: int, *, clamp: bool) -> float:
    value = _W[4] - math.e ** (_W[5] * (rating - 1)) + 1
    return _difficulty_bound(value) if clamp else value


def _interval_days(stability: float) -> int:
    days = round(float((stability / _FACTOR) * (DESIRED_RETENTION ** (1 / _DECAY) - 1)))
    return min(max(days, 1), MAXIMUM_INTERVAL_DAYS)


def _short_term_stability(stability: float, rating: int) -> float:
    increase = (math.e ** (_W[17] * (rating - 3 + _W[18]))) * stability ** -_W[19]
    if rating >= HARD:
        increase = max(increase, 1.0)
    return _stability(stability * increase)


def _next_difficulty(difficulty: float, rating: int) -> float:
    delta = -(_W[6] * (rating - 3))
    damped = difficulty + (10.0 - difficulty) * delta / 9.0
    reverted = _W[7] * _initial_difficulty(EASY, clamp=False) + (1 - _W[7]) * damped
    return _difficulty_bound(reverted)


def _forget_stability(difficulty: float, stability: float, recall: float) -> float:
    long_term = (
        _W[11]
        * difficulty ** -_W[12]
        * ((stability + 1) ** _W[13] - 1)
        * math.e ** ((1 - recall) * _W[14])
    )
    return float(min(long_term, stability / math.e ** (_W[17] * _W[18])))


def _recall_stability(difficulty: float, stability: float, recall: float, rating: int) -> float:
    hard_penalty = _W[15] if rating == HARD else 1.0
    easy_bonus = _W[16] if rating == EASY else 1.0
    return float(
        stability
        * (
            1
            + math.e ** _W[8]
            * (11 - difficulty)
            * stability ** -_W[9]
            * (math.e ** ((1 - recall) * _W[10]) - 1)
            * hard_penalty
            * easy_bonus
        )
    )


def _strength(memory: Memory, rating: int, now: datetime) -> tuple[float, float]:
    """The stability and difficulty after this review."""
    if memory.stability is None or memory.difficulty is None:
        return _initial_stability(rating), _initial_difficulty(rating, clamp=True)
    same_day = memory.last_review is not None and (now - memory.last_review).days < 1
    if same_day:
        stability = _short_term_stability(memory.stability, rating)
    else:
        recall = retrievability(memory, now)
        stability = _stability(
            _forget_stability(memory.difficulty, memory.stability, recall)
            if rating == AGAIN
            else _recall_stability(memory.difficulty, memory.stability, recall, rating)
        )
    return stability, _next_difficulty(memory.difficulty, rating)


def _stepped(
    steps: tuple[timedelta, ...], step: int, rating: int, stability: float
) -> tuple[State | None, int | None, timedelta]:
    """Where a learning or relearning step goes; ``None`` keeps the current state."""
    if not steps or (step >= len(steps) and rating >= HARD):
        return "review", None, timedelta(days=_interval_days(stability))
    if rating == AGAIN:
        return None, 0, steps[0]
    if rating == HARD:
        if step == 0:
            return None, 0, steps[0] * 1.5 if len(steps) == 1 else (steps[0] + steps[1]) / 2.0
        return None, step, steps[step]
    if rating == GOOD and step + 1 < len(steps):
        return None, step + 1, steps[step + 1]
    return "review", None, timedelta(days=_interval_days(stability))


def review(memory: Memory, rating: int, now: datetime) -> Memory:
    """Schedule the entry after one review graded Again (1), Hard (2), Good (3) or Easy (4).

    Raises:
        ValueError: ``fsrs_rating_unknown`` for another rating, ``timezone_required`` for a
            wall clock without a zone.
    """
    if rating not in (AGAIN, HARD, GOOD, EASY):
        raise ValueError("fsrs_rating_unknown")
    now = _utc(now)
    stability, difficulty = _strength(memory, rating, now)
    lapses = memory.lapses
    state: State
    if memory.state == "review":
        if rating == AGAIN and RELEARNING_STEPS:
            state, step, interval = "relearning", 0, RELEARNING_STEPS[0]
            lapses += 1
        else:
            state, step = "review", None
            interval = timedelta(days=_interval_days(stability))
    else:
        steps = LEARNING_STEPS if memory.state == "learning" else RELEARNING_STEPS
        moved, step, interval = _stepped(steps, memory.step or 0, rating, stability)
        state = moved or memory.state
    return replace(
        memory,
        state=state,
        step=step,
        stability=stability,
        difficulty=difficulty,
        due=now + interval,
        last_review=now,
        reps=memory.reps + 1,
        lapses=lapses,
    )
