"""Tests for the pure interest draw: tempered shares, earned score, rests that follow the pool.

The draw is a pure function (injected RNG): every statistical expectation below is
the closed form of the formula it pins, with a margin wide enough for 400 draws.
"""

import random
import uuid
from datetime import UTC, datetime, timedelta

import pytest

from src.domains.interests.selection import (
    SelectionConfig,
    plan_rotation,
    select_interest,
)


class FakeInterest:
    """Duck-typed stand-in: the draw reads ``id``, ``subject`` and ``last_searched_at``."""

    def __init__(self, subject: str | None, *, searched: datetime | None = None) -> None:
        self.id = uuid.uuid4()
        self.subject = subject
        self.last_searched_at = searched


def _config(**overrides: float) -> SelectionConfig:
    values: dict[str, float] = {
        "subject_rarity_gamma": 1.0,
        "intra_subject_rarity_gamma": 1.0,
        "lookback_days": 30,
        "subject_size_exponent": 0.5,
        "score_heat_exponent": 1.0,
        "return_cooldown_fraction": 0.5,
        "topic_cooldown_floor_hours": 12.0,
    }
    values.update(overrides)
    return SelectionConfig(
        subject_rarity_gamma=values["subject_rarity_gamma"],
        intra_subject_rarity_gamma=values["intra_subject_rarity_gamma"],
        lookback_days=int(values["lookback_days"]),
        subject_size_exponent=values["subject_size_exponent"],
        score_heat_exponent=values["score_heat_exponent"],
        return_cooldown_fraction=values["return_cooldown_fraction"],
        topic_cooldown_floor_hours=values["topic_cooldown_floor_hours"],
    )


#: No rest at all: isolates the draw's own probabilities.
NO_REST = {"return_cooldown_fraction": 0.0, "topic_cooldown_floor_hours": 0.0}
NOW = datetime(2026, 7, 18, 12, 0, tzinfo=UTC)
RATE = 4.0  # sends per day


def _scored(interests: list[FakeInterest], score: float = 0.9) -> list[tuple[FakeInterest, float]]:
    return [(interest, score) for interest in interests]


def _share(
    actives: list[tuple[FakeInterest, float]],
    wanted: set[uuid.UUID],
    config: SelectionConfig,
    recent: list[tuple[uuid.UUID | None, datetime]] | None = None,
    draws: int = 400,
) -> float:
    """How often the draw lands in ``wanted``, over seeded draws."""
    hits = 0
    for seed in range(draws):
        result = select_interest(actives, recent or [], NOW, config, RATE, rng=random.Random(seed))
        assert result is not None
        hits += result[0].id in wanted
    return hits / draws


@pytest.mark.unit
class TestRotationPlan:
    def test_an_interest_rests_half_a_rotation_of_the_pool(self) -> None:
        """13 interests at 4 a day turn in 78 h: nobody comes back before 39 h."""
        actives = _scored([FakeInterest(f"s{k}") for k in range(13)])
        plan = plan_rotation(actives, _config(), RATE)
        assert plan.topic_cooldown == timedelta(hours=39)

    def test_a_small_pool_keeps_the_floor(self) -> None:
        """3 interests turn in 18 h: half of it is under the floor, the floor holds."""
        actives = _scored([FakeInterest(f"s{k}") for k in range(3)])
        plan = plan_rotation(actives, _config(), RATE)
        assert plan.topic_cooldown == timedelta(hours=12)

    def test_a_null_fraction_leaves_the_floor_alone(self) -> None:
        actives = _scored([FakeInterest(f"s{k}") for k in range(13)])
        plan = plan_rotation(actives, _config(return_cooldown_fraction=0.0), RATE)
        assert plan.topic_cooldown == timedelta(hours=12)
        assert set(plan.subject_cooldown.values()) == {timedelta(0)}

    def test_a_subject_rests_half_its_own_return_period(self) -> None:
        """Sizes 7+3+1+1+1 tempered by a square root: 35.9 %, 23.5 %, 13.6 % each."""
        big = [FakeInterest("big") for _ in range(7)]
        mid = [FakeInterest("mid") for _ in range(3)]
        solos = [FakeInterest(f"solo{k}") for k in range(3)]
        plan = plan_rotation(_scored(big + mid + solos), _config(), RATE)
        hours = {s: round(c.total_seconds() / 3600, 1) for s, c in plan.subject_cooldown.items()}
        assert hours == {"big": 8.4, "mid": 12.8, "solo0": 22.1, "solo1": 22.1, "solo2": 22.1}

    def test_an_unclustered_interest_is_its_own_subject(self) -> None:
        a, b = FakeInterest(None), FakeInterest(None)
        plan = plan_rotation(_scored([a, b]), _config(), RATE)
        assert len(plan.subject_mass) == 2
        assert plan.subject_of[a.id] != plan.subject_of[b.id]

    def test_the_rate_is_never_read_as_zero(self) -> None:
        """A person asking for no notification a day must not divide by zero."""
        plan = plan_rotation(_scored([FakeInterest("a"), FakeInterest("b")]), _config(), 0.0)
        assert plan.topic_cooldown >= timedelta(hours=12)

    def test_a_rest_never_outlasts_what_the_ledger_remembers(self) -> None:
        """A rest longer than the lookback states a wait nothing enforces.

        The ledger reads no telling older than the window, so the window is the
        longest rest there is. At the settings' own bounds (the highest heat
        exponent, an interest at the lowest score beside two hundred at the
        highest) the unbounded formula asked for a rest no ``timedelta`` holds.
        """
        cold = FakeInterest("cold")
        hot = [FakeInterest(f"hot{k}") for k in range(200)]
        config = _config(score_heat_exponent=3.0, return_cooldown_fraction=1.0)

        plan = plan_rotation([(cold, 1e-4), *_scored(hot, 1.0)], config, 0.5)

        window = timedelta(days=30)
        assert plan.subject_cooldown["cold"] == window
        assert plan.topic_cooldown == window


@pytest.mark.unit
class TestRests:
    def test_an_interest_told_within_its_rest_is_not_drawn(self) -> None:
        told, other = FakeInterest("a"), FakeInterest("b")
        recent = [(told.id, NOW - timedelta(hours=11))]
        for seed in range(30):
            result = select_interest(
                _scored([told, other]), recent, NOW, _config(), RATE, rng=random.Random(seed)
            )
            assert result is not None and result[0] is other

    def test_nothing_is_drawn_while_every_interest_rests(self) -> None:
        only = FakeInterest("a")
        recent = [(only.id, NOW - timedelta(hours=2))]
        assert select_interest(_scored([only]), recent, NOW, _config(), RATE) is None

    def test_an_interest_searched_for_nothing_rests_like_one_that_was_told(self) -> None:
        """A dry search is no telling, and still no reason to search again at once."""
        dry = FakeInterest("a", searched=NOW - timedelta(hours=11))
        rested = FakeInterest("b", searched=NOW - timedelta(hours=13))
        for seed in range(30):
            result = select_interest(
                _scored([dry, rested]), [], NOW, _config(), RATE, rng=random.Random(seed)
            )
            assert result is not None and result[0] is rested

    def test_a_dry_search_does_not_rest_the_subject(self) -> None:
        """Nothing was said: the sibling of a dry interest is as free as before."""
        dry = FakeInterest("s", searched=NOW - timedelta(hours=1))
        sibling = FakeInterest("s")
        result = select_interest(
            _scored([dry, sibling]), [], NOW, _config(), RATE, rng=random.Random(0)
        )
        assert result is not None
        picked, debug = result
        assert picked is sibling and debug.fail_open is False

    def test_an_excluded_interest_is_never_drawn(self) -> None:
        """An interest already tried in this pass is set aside by its caller."""
        dry, other = FakeInterest("a"), FakeInterest("b")
        for seed in range(30):
            result = select_interest(
                _scored([dry, other]),
                [],
                NOW,
                _config(),
                RATE,
                excluded={dry.id},
                rng=random.Random(seed),
            )
            assert result is not None and result[0] is other

    def test_a_subject_just_told_steps_aside(self) -> None:
        """Two subjects of four: the one told an hour ago waits for the other."""
        told = [FakeInterest("a") for _ in range(4)]
        other = [FakeInterest("b") for _ in range(4)]
        recent = [(told[0].id, NOW - timedelta(hours=1))]
        for seed in range(30):
            result = select_interest(
                _scored(told + other), recent, NOW, _config(), RATE, rng=random.Random(seed)
            )
            assert result is not None
            picked, debug = result
            assert picked in other
            assert debug.fail_open is False

    def test_the_only_subject_is_told_again_rather_than_nothing(self) -> None:
        """Fail-open: a rest that would silence every candidate is ignored."""
        told, sibling = FakeInterest("only"), FakeInterest("only")
        recent = [(told.id, NOW - timedelta(hours=2))]  # the subject rests 3 h, its sibling is free
        result = select_interest(
            _scored([told, sibling]), recent, NOW, _config(), RATE, rng=random.Random(0)
        )
        assert result is not None
        picked, debug = result
        assert picked is sibling
        assert debug.fail_open is True


@pytest.mark.unit
class TestShares:
    def test_a_subject_weighs_the_root_of_its_size(self) -> None:
        """Four interests against one, tempered by a square root: 2²/(2²+1²) = 0.80."""
        four = [FakeInterest("four") for _ in range(4)]
        solo = FakeInterest("solo")
        share = _share(_scored(four + [solo]), {i.id for i in four}, _config(**NO_REST))
        assert 0.73 <= share <= 0.87

    def test_exponent_zero_gives_every_subject_one_share(self) -> None:
        """The behaviour before this calibration: a subject of four weighs one of one."""
        four = [FakeInterest("four") for _ in range(4)]
        solo = FakeInterest("solo")
        config = _config(subject_size_exponent=0.0, **NO_REST)
        share = _share(_scored(four + [solo]), {i.id for i in four}, config)
        assert 0.42 <= share <= 0.58

    def test_exponent_one_gives_every_interest_one_share(self) -> None:
        """4²/(4²+1²) = 0.94: the subject of four is told about four times in five... and more."""
        four = [FakeInterest("four") for _ in range(4)]
        solo = FakeInterest("solo")
        config = _config(subject_size_exponent=1.0, **NO_REST)
        share = _share(_scored(four + [solo]), {i.id for i in four}, config)
        assert share >= 0.89

    def test_a_higher_score_is_told_more_often_within_its_subject(self) -> None:
        """Scores 1.0 and 0.5 in one subject: 1²/(1²+0.5²) = 0.80."""
        hot, cold = FakeInterest("s"), FakeInterest("s")
        share = _share([(hot, 1.0), (cold, 0.5)], {hot.id}, _config(**NO_REST))
        assert 0.73 <= share <= 0.87

    def test_a_null_heat_exponent_ignores_the_score(self) -> None:
        hot, cold = FakeInterest("s"), FakeInterest("s")
        config = _config(score_heat_exponent=0.0, **NO_REST)
        share = _share([(hot, 1.0), (cold, 0.5)], {hot.id}, config)
        assert 0.42 <= share <= 0.58

    def test_a_subject_told_more_gives_way(self) -> None:
        """Five recent tellings against none: 1/(1+5) against 1, so 6/7 = 0.86 for the fresh one."""
        served, fresh = FakeInterest("a"), FakeInterest("b")
        recent = [(served.id, NOW - timedelta(days=d)) for d in (3, 6, 9, 12, 15)]
        share = _share(_scored([served, fresh]), {fresh.id}, _config(**NO_REST), recent)
        assert 0.79 <= share <= 0.93

    def test_within_a_subject_the_least_told_comes_first(self) -> None:
        heavy, light = FakeInterest("s"), FakeInterest("s")
        recent = [(heavy.id, NOW - timedelta(days=d)) for d in (2, 5, 8, 11)]
        share = _share(_scored([heavy, light]), {light.id}, _config(**NO_REST), recent)
        assert 0.76 <= share <= 0.90  # 5/6


@pytest.mark.unit
class TestEdgeCases:
    def test_no_active_interest_draws_nothing(self) -> None:
        assert select_interest([], [], NOW, _config(), RATE) is None

    def test_a_telling_of_an_unknown_interest_is_ignored(self) -> None:
        """Rows of a deleted or dormant interest neither crash nor count."""
        a = FakeInterest("s")
        recent: list[tuple[uuid.UUID | None, datetime]] = [(uuid.uuid4(), NOW), (None, NOW)]
        result = select_interest(_scored([a]), recent, NOW, _config(), RATE, rng=random.Random(0))
        assert result is not None and result[0] is a

    def test_a_telling_older_than_the_window_does_not_count(self) -> None:
        a, b = FakeInterest("a"), FakeInterest("b")
        old = [(a.id, NOW - timedelta(days=40))]
        share = _share(_scored([a, b]), {a.id}, _config(**NO_REST), old, draws=300)
        assert 0.40 <= share <= 0.60

    def test_the_debug_names_what_was_decided(self) -> None:
        a, b = FakeInterest("a"), FakeInterest(None)
        result = select_interest(_scored([a, b]), [], NOW, _config(), RATE, rng=random.Random(1))
        assert result is not None
        debug = result[1]
        assert debug.total_subjects == 2
        assert debug.eligible_subject_count == 2
        assert debug.candidates_count == 2
        assert debug.topic_cooldown_hours == 12.0
        assert debug.picked_subject in {"a", "(solo)"}
