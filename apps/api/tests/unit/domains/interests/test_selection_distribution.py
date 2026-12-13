"""Thirty days of draws, replayed: what a person actually receives.

Two pool shapes measured in production are pinned here, one per complaint the draw
has to answer at once:

- 2026-07 (ADR-131): one subject holding 9 interests of 19 took half the notifications;
- 2026-12: after that fix gave every SUBJECT one share, the three interests alone in
  their subject took more than half, five times what an interest of the largest subject got.

The replay is deterministic (seeded RNG, fixed send instants).
"""

import random
import uuid
from collections import Counter
from datetime import UTC, datetime, timedelta

import pytest

from src.domains.interests.selection import SelectionConfig, plan_rotation, select_interest

RATE = 4.0
#: Four sends a day, at least an hour apart, inside a 9 h - 23 h window.
SEND_HOURS = (9.5, 13.0, 18.5, 22.0)


class FakeInterest:
    def __init__(self, subject: str) -> None:
        self.id = uuid.uuid4()
        self.subject = subject
        self.last_searched_at = None


def _config(**overrides: float) -> SelectionConfig:
    values: dict[str, float] = {
        "subject_size_exponent": 0.5,
        "score_heat_exponent": 1.0,
        "return_cooldown_fraction": 0.5,
        "topic_cooldown_floor_hours": 12.0,
    }
    values.update(overrides)
    return SelectionConfig(
        subject_rarity_gamma=1.0,
        intra_subject_rarity_gamma=1.0,
        lookback_days=30,
        subject_size_exponent=values["subject_size_exponent"],
        score_heat_exponent=values["score_heat_exponent"],
        return_cooldown_fraction=values["return_cooldown_fraction"],
        topic_cooldown_floor_hours=values["topic_cooldown_floor_hours"],
    )


def _replay(
    actives: list[tuple[FakeInterest, float]],
    config: SelectionConfig,
    *,
    days: int = 60,
    measured_from: int = 30,
    seed: int = 42,
) -> list[tuple[datetime, FakeInterest]]:
    """Replay ``days`` of draws; hand back what was sent from ``measured_from`` on."""
    rng = random.Random(seed)
    start = datetime(2026, 7, 1, tzinfo=UTC)
    ledger: list[tuple[uuid.UUID | None, datetime]] = []
    sent: list[tuple[datetime, FakeInterest]] = []
    for day in range(days):
        for hour in SEND_HOURS:
            now = start + timedelta(days=day, hours=hour)
            result = select_interest(actives, list(ledger), now, config, RATE, rng=rng)
            if result is None:
                continue
            picked = result[0]
            ledger.append((picked.id, now))
            if day >= measured_from:
                sent.append((now, picked))
        floor = start + timedelta(days=day - 31)
        ledger = [(interest_id, at) for interest_id, at in ledger if at >= floor]
    return sent


def _pool(sizes: list[int], score: float = 0.9) -> list[tuple[FakeInterest, float]]:
    return [(FakeInterest(f"s{s}"), score) for s, size in enumerate(sizes) for _ in range(size)]


@pytest.mark.unit
def test_no_interest_takes_over_and_none_is_forgotten() -> None:
    """Sizes 7+3+1+1+1: the shape that made three interests half of what was sent."""
    actives = _pool([7, 3, 1, 1, 1])
    sent = _replay(actives, _config())
    per_interest = Counter(picked.id for _, picked in sent)
    counts = sorted((per_interest.get(i.id, 0) for i, _ in actives), reverse=True)
    largest_subject = sum(1 for _, picked in sent if picked.subject == "s0")

    assert len(sent) == 30 * len(SEND_HOURS)
    # Thresholds hold on 40 seeds (14-15 for the most told, 32-37 % for the three most
    # told, 44 tellings on average for the subject of seven). The draw it replaces gave
    # 21.7, 54 % and 27.
    assert counts[0] <= 16, f"one interest told {counts[0]} times in 30 days"
    assert sum(counts[:3]) / len(sent) < 0.40, "three interests still take over"
    assert largest_subject >= 36, f"the subject of seven was told {largest_subject} times"


@pytest.mark.unit
def test_the_largest_subject_no_longer_takes_half() -> None:
    """Sizes 9 + ten of one (ADR-131's shape): the big subject stays far under its 47 %."""
    actives = _pool([9] + [1] * 10)
    sent = _replay(actives, _config())
    big = sum(1 for _, picked in sent if picked.subject == "s0")
    per_interest = Counter(picked.id for _, picked in sent)

    assert big / len(sent) < 0.35
    # 19 interests for 120 sends: at most one misses its turn on 40 seeds.
    starved = sum(1 for i, _ in actives if per_interest.get(i.id, 0) == 0)
    assert starved <= 2, f"{starved} interests never told in 30 days"


@pytest.mark.unit
def test_an_interest_never_comes_back_within_its_rest() -> None:
    actives = _pool([7, 3, 1, 1, 1])
    config = _config()
    rest = plan_rotation(actives, config, RATE).topic_cooldown
    sent = _replay(actives, config)
    last: dict[uuid.UUID, datetime] = {}
    for at, picked in sent:
        if picked.id in last:
            assert at - last[picked.id] >= rest
        last[picked.id] = at


@pytest.mark.unit
def test_what_is_sent_follows_the_shares_the_plan_states() -> None:
    """With no rest in the way, each subject is told its stated share (within 4 points).

    This is what the exponent ``1 + gamma`` on a mass buys: with a bare mass the draw
    settles on the square root of the shares, 4.5 points off on this very pool.
    """
    scores = [1.0, 1.0, 1.0, 0.5, 0.5, 0.5, 0.5, 1.0, 0.75, 0.5, 1.0, 0.75, 0.5]
    base = _pool([7, 3, 1, 1, 1])
    actives = [(interest, score) for (interest, _), score in zip(base, scores, strict=True)]
    config = _config(return_cooldown_fraction=0.0, topic_cooldown_floor_hours=0.0)
    plan = plan_rotation(actives, config, RATE)
    total_mass = sum(plan.subject_mass.values())

    told: Counter[str] = Counter()
    total = 0
    for seed in range(6):
        sent = _replay(actives, config, seed=seed)
        total += len(sent)
        told.update(picked.subject for _, picked in sent)

    for subject, mass in plan.subject_mass.items():
        assert abs(told[subject] / total - mass / total_mass) < 0.04, subject


@pytest.mark.unit
def test_a_small_pool_is_told_as_often_as_before() -> None:
    """Three interests keep the 12 h floor: nothing is taken from a small pool."""
    actives = _pool([1, 1, 1])
    sent = _replay(actives, _config())
    # 3 interests, each at most once per 12 h inside a 13 h window: 3 a day, as before.
    assert len(sent) / 30 >= 2.9
