"""Which interest LIA tells a person about next (ADR-131, recalibrated by ADR-407).

A pure two-level draw — a subject, then one of its interests — over what the pool's
shape decides once (:func:`plan_rotation`):

- **mass**: an interest weighs its score (its *heat*), divided by a power of its
  subject's size, so a subject of seven does not take seven shares and an interest
  alone in its subject does not take a whole one. ``subject_size_exponent`` is the
  dial: at 0 a subject's share ignores its size (ADR-131 as shipped: the mean heat
  of its interests), at 1 it is the sum of theirs (one share per interest);
- **rests**: an interest does not come back before a fraction of a full rotation of
  the pool at the person's daily rate (never under the floor) — whether it was told
  or searched and found to hold nothing to tell — and a subject not before the same
  fraction of its own return period; neither longer than the window the ledger
  remembers. A subject's rest that would silence every candidate is ignored
  (fail-open).

The draw then reads ``p ~ mass ** (1 + gamma) / (1 + recent_count) ** gamma`` at both
levels. The exponent ``1 + gamma`` is derived, not tuned: it is what makes the share
actually sent equal the share the masses state (with a bare mass the draw settles on
the ``gamma / (1 + gamma)`` power of the shares — measured 2026-12-08, 4.5 points off
on a 13-interest pool against 0.5).

Deliberately pure: no I/O, injected RNG. Callers load the active interests with their
scores and the unified ledger of what both proactive flows told (ADR-135).
"""

import random
from collections.abc import Collection, Sequence
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import TYPE_CHECKING, Any
from uuid import UUID

if TYPE_CHECKING:
    from src.domains.interests.models import UserInterest

_SOLO_PREFIX = "\x00solo:"  # Non-printable prefix: cannot collide with LLM labels
#: A score is a positive share of confidence; the guard keeps a power defined.
_MIN_SCORE = 1e-6
#: The fewest sends a day a rest is computed for: a rate of zero is no rate.
_MIN_DAILY_RATE = 0.1


@dataclass(frozen=True)
class SelectionConfig:
    """Tunables of the draw, sourced from Settings.

    Attributes:
        subject_rarity_gamma: Subject draw rarity exponent (0 = a plain lottery).
        intra_subject_rarity_gamma: The same, among a subject's interests.
        lookback_days: Rolling window of the tellings that count.
        subject_size_exponent: How a subject's share grows with its size
            (0 = not at all, 1 = one share per interest).
        score_heat_exponent: How much an interest's score weighs (0 = not at all).
        return_cooldown_fraction: The fraction of a return period an interest or a
            subject rests (0 = only the floor), never longer than the lookback.
        topic_cooldown_floor_hours: The shortest rest of an interest.
    """

    subject_rarity_gamma: float
    intra_subject_rarity_gamma: float
    lookback_days: int
    subject_size_exponent: float
    score_heat_exponent: float
    return_cooldown_fraction: float
    topic_cooldown_floor_hours: float

    @classmethod
    def from_settings(cls, settings: Any) -> SelectionConfig:
        """Build the config from the application Settings object.

        Args:
            settings: The composed application Settings instance.

        Returns:
            A frozen SelectionConfig snapshot of the relevant fields.
        """
        return cls(
            subject_rarity_gamma=settings.interest_subject_rarity_gamma,
            intra_subject_rarity_gamma=settings.interest_intra_subject_rarity_gamma,
            lookback_days=settings.interest_rarity_lookback_days,
            subject_size_exponent=settings.interest_subject_size_exponent,
            score_heat_exponent=settings.interest_score_heat_exponent,
            return_cooldown_fraction=settings.interest_return_cooldown_fraction,
            topic_cooldown_floor_hours=settings.interest_per_topic_cooldown_hours,
        )


@dataclass(frozen=True)
class RotationPlan:
    """What the pool's shape decides before any draw.

    Attributes:
        subject_of: The subject key of every active interest.
        heat: What every active interest weighs inside its subject.
        subject_mass: What every subject weighs: its share is its mass over their sum.
        topic_cooldown: How long an interest rests after being told, or searched
            for nothing.
        subject_cooldown: How long each subject rests after one of its interests is told.
    """

    subject_of: dict[UUID, str]
    heat: dict[UUID, float]
    subject_mass: dict[str, float]
    topic_cooldown: timedelta
    subject_cooldown: dict[str, timedelta]


@dataclass
class SelectionDebug:
    """Diagnostic payload for structured logging and metrics.

    Attributes:
        total_subjects: Subjects holding at least one candidate.
        eligible_subject_count: Those among them that are not resting.
        fail_open: True when every one of them rested and the rest was ignored.
        picked_subject: Chosen subject label ("(solo)" for unclustered singletons).
        candidates_count: Interests that could be told now.
        topic_cooldown_hours: The rest an interest observes in this pool.
    """

    total_subjects: int
    eligible_subject_count: int
    fail_open: bool
    picked_subject: str
    candidates_count: int
    topic_cooldown_hours: float


def _subject_key(interest_id: UUID, subject: str | None) -> str:
    """Map a (possibly NULL) subject label to a grouping key.

    NULL subjects (not yet clustered) become singleton groups so unclustered
    interests keep flowing while the clustering job catches up (fail-open).

    Args:
        interest_id: Interest UUID (singleton key material).
        subject: Subject label or None.

    Returns:
        A grouping key, unique per interest when subject is None.
    """
    return subject if subject else f"{_SOLO_PREFIX}{interest_id}"


@dataclass(frozen=True)
class _LedgerStats:
    """Serving statistics derived from the unified notification ledger.

    Attributes:
        subject_counts: Notifications per subject key within the lookback.
        subject_last: Most recent notification datetime per subject key.
        interest_counts: Notifications per interest within the lookback.
        interest_last: Most recent notification datetime per interest.
    """

    subject_counts: dict[str, int]
    subject_last: dict[str, datetime]
    interest_counts: dict[UUID, int]
    interest_last: dict[UUID, datetime]


def _scan_ledger(
    recent_notifications: Sequence[tuple[UUID | None, datetime]],
    subject_by_interest: dict[UUID, str | None],
    now: datetime,
    lookback_days: int,
) -> _LedgerStats:
    """Aggregate ledger rows into per-subject and per-interest serving stats.

    Shared by the draw and the varied context sample (ADR-135) so both read the
    ledger through the same, single rule set.

    Args:
        recent_notifications: (interest_id, created_at) pairs from ANY flow;
            None ids (deleted interests) are skipped, as are notifications of
            interests that are no longer active (absent from the subject map).
        subject_by_interest: Subject label for every ACTIVE interest.
        now: Timezone-aware current datetime.
        lookback_days: Window bounding which rows count.

    Returns:
        Aggregated _LedgerStats.
    """
    lookback_floor = now - timedelta(days=lookback_days)
    subject_counts: dict[str, int] = {}
    subject_last: dict[str, datetime] = {}
    interest_counts: dict[UUID, int] = {}
    interest_last: dict[UUID, datetime] = {}
    for interest_id, created_at in recent_notifications:
        if interest_id is None or interest_id not in subject_by_interest:
            continue
        if created_at < lookback_floor:
            continue
        key = _subject_key(interest_id, subject_by_interest[interest_id])
        subject_counts[key] = subject_counts.get(key, 0) + 1
        interest_counts[interest_id] = interest_counts.get(interest_id, 0) + 1
        if key not in subject_last or created_at > subject_last[key]:
            subject_last[key] = created_at
        if interest_id not in interest_last or created_at > interest_last[interest_id]:
            interest_last[interest_id] = created_at
    return _LedgerStats(subject_counts, subject_last, interest_counts, interest_last)


def plan_rotation(
    actives: Sequence[tuple[UserInterest, float]],
    config: SelectionConfig,
    sends_per_day: float,
) -> RotationPlan:
    """Weigh every active interest and size the rests from the pool's own shape.

    Args:
        actives: Every ACTIVE interest of the person with its score.
        config: Selection tunables.
        sends_per_day: How many notifications a day the person asked for.

    Returns:
        The plan every draw of this pool reads.
    """
    subject_of = {i.id: _subject_key(i.id, i.subject) for i, _ in actives}
    sizes: dict[str, int] = {}
    for key in subject_of.values():
        sizes[key] = sizes.get(key, 0) + 1

    heat = {i.id: max(score, _MIN_SCORE) ** config.score_heat_exponent for i, score in actives}
    subject_mass: dict[str, float] = {}
    for interest_id, key in subject_of.items():
        tempered = heat[interest_id] * sizes[key] ** (config.subject_size_exponent - 1.0)
        subject_mass[key] = subject_mass.get(key, 0.0) + tempered

    hours_between_sends = 24.0 / max(sends_per_day, _MIN_DAILY_RATE)
    fraction = config.return_cooldown_fraction
    # The ledger reads no telling older than its window: a longer rest states a wait
    # nothing enforces (and, at the settings' bounds, one no timedelta holds).
    longest_hours = config.lookback_days * 24.0
    # A full rotation tells every interest once: nobody comes back before a fraction of it.
    topic_hours = min(
        longest_hours,
        max(config.topic_cooldown_floor_hours, fraction * hours_between_sends * len(subject_of)),
    )
    total_mass = sum(subject_mass.values())
    subject_cooldown = {
        # A subject returns every ``hours_between_sends / share``: it rests a fraction of that.
        key: timedelta(hours=min(longest_hours, fraction * hours_between_sends * total_mass / mass))
        for key, mass in subject_mass.items()
    }
    return RotationPlan(
        subject_of=subject_of,
        heat=heat,
        subject_mass=subject_mass,
        topic_cooldown=timedelta(hours=topic_hours),
        subject_cooldown=subject_cooldown,
    )


def _weight(mass: float, recent_count: int, gamma: float) -> float:
    """The draw's weight: ``mass ** (1 + gamma) / (1 + recent_count) ** gamma``."""
    return float(mass ** (1.0 + gamma) / (1.0 + recent_count) ** gamma)


def _came_up(interest: UserInterest, stats: _LedgerStats) -> datetime | None:
    """When an interest last came up: told, or searched and found to hold nothing to tell.

    Args:
        interest: The interest.
        stats: What the ledger says was told.

    Returns:
        The later of the two instants, None when it never came up.
    """
    told, searched = stats.interest_last.get(interest.id), interest.last_searched_at
    if told is None or searched is None:
        return told or searched
    return max(told, searched)


def _tellable_by_subject(
    actives: Sequence[tuple[UserInterest, float]],
    plan: RotationPlan,
    stats: _LedgerStats,
    now: datetime,
    excluded: Collection[UUID],
) -> dict[str, list[UserInterest]]:
    """The interests that may be told now, by subject: neither set aside nor resting.

    Args:
        actives: Every ACTIVE interest of the person with its score.
        plan: The rests this pool observes.
        stats: What the ledger says was told.
        now: Timezone-aware current datetime.
        excluded: Interests the caller sets aside.

    Returns:
        The candidates of each subject that holds at least one.
    """
    rested_before = now - plan.topic_cooldown
    groups: dict[str, list[UserInterest]] = {}
    for interest, _score in actives:
        # Told or searched dry, an interest rests before it is looked at again.
        came_up = _came_up(interest, stats)
        if interest.id in excluded or (came_up is not None and came_up > rested_before):
            continue
        groups.setdefault(plan.subject_of[interest.id], []).append(interest)
    return groups


def _rested_subjects(
    groups: dict[str, list[UserInterest]],
    plan: RotationPlan,
    stats: _LedgerStats,
    now: datetime,
) -> dict[str, list[UserInterest]]:
    """The subjects whose own rest is over, with their candidates.

    Args:
        groups: The candidates of each subject.
        plan: The rests this pool observes.
        stats: What the ledger says was told.
        now: Timezone-aware current datetime.

    Returns:
        The subjects never told within the window, or told longer ago than their rest.
    """
    return {
        key: members
        for key, members in groups.items()
        if key not in stats.subject_last
        or stats.subject_last[key] <= now - plan.subject_cooldown[key]
    }


def pick_varied_sample(
    candidates: list[UserInterest],
    subject_by_interest: dict[UUID, str | None],
    recent_notifications: list[tuple[UUID | None, datetime]],
    now: datetime,
    sample_size: int,
    lookback_days: int,
    rng: random.Random | None = None,
) -> list[UserInterest]:
    """Pick a subject-diverse interest sample for context injection (ADR-135).

    One interest per subject, subjects ordered least-recently-served first
    (never-served subjects lead, RNG tiebreak), and within a subject the
    least-served member wins. Replaces top-by-weight context fetches whose
    fixed composition anchored the heartbeat LLM on the same topics.

    Args:
        candidates: Active interests to sample from.
        subject_by_interest: Subject label per ACTIVE interest (ADR-131).
        recent_notifications: (interest_id, created_at) pairs from ANY flow
            (unified ledger); None ids (deleted interests) are skipped.
        now: Timezone-aware current datetime.
        sample_size: Max interests returned.
        lookback_days: Serving-count window.
        rng: Injected RNG for deterministic tests; defaults to the module RNG.

    Returns:
        Up to sample_size interests, one per subject, diversity-ordered.
    """
    if not candidates or sample_size <= 0:
        return []
    draw: random.Random | Any = rng or random

    stats = _scan_ledger(recent_notifications, subject_by_interest, now, lookback_days)

    groups: dict[str, list[UserInterest]] = {}
    for interest in candidates:
        key = _subject_key(interest.id, subject_by_interest.get(interest.id))
        groups.setdefault(key, []).append(interest)

    def subject_rank(key: str) -> tuple[int, float, float]:
        last = stats.subject_last.get(key)
        # Never-served subjects first (0), then oldest-served first.
        return (
            0 if last is None else 1,
            last.timestamp() if last is not None else 0.0,
            draw.random(),
        )

    def member_rank(interest: UserInterest) -> tuple[int, float]:
        return (stats.interest_counts.get(interest.id, 0), draw.random())

    sample: list[UserInterest] = []
    for key in sorted(groups, key=subject_rank)[:sample_size]:
        sample.append(min(groups[key], key=member_rank))
    return sample


def select_interest(
    actives: Sequence[tuple[UserInterest, float]],
    recent_notifications: Sequence[tuple[UUID | None, datetime]],
    now: datetime,
    config: SelectionConfig,
    sends_per_day: float,
    *,
    excluded: Collection[UUID] = (),
    rng: random.Random | None = None,
) -> tuple[UserInterest, SelectionDebug] | None:
    """Draw the interest to tell the person about now.

    Args:
        actives: Every ACTIVE interest of the person with its score — not only
            those that may be told now: a resting sibling still weighs in its
            subject's share and still rests its subject.
        recent_notifications: (interest_id, created_at) pairs from ANY flow within
            the lookback; a None id (a deleted interest) is skipped.
        now: Timezone-aware current datetime.
        config: Selection tunables.
        sends_per_day: How many notifications a day the person asked for.
        excluded: Interests the caller sets aside (already tried in this pass).
        rng: Injected RNG for deterministic tests; defaults to the module RNG.

    Returns:
        (selected_interest, debug), or None when no interest may be told now.
    """
    if not actives:
        return None
    draw: random.Random | Any = rng or random

    plan = plan_rotation(actives, config, sends_per_day)
    stats = _scan_ledger(
        recent_notifications,
        {i.id: i.subject for i, _ in actives},
        now,
        config.lookback_days,
    )

    groups = _tellable_by_subject(actives, plan, stats, now, excluded)
    if not groups:
        return None

    eligible = _rested_subjects(groups, plan, stats, now)
    fail_open = not eligible
    if fail_open:
        eligible = groups

    keys = list(eligible)
    picked_key: str = draw.choices(
        keys,
        weights=[
            _weight(
                plan.subject_mass[key],
                stats.subject_counts.get(key, 0),
                config.subject_rarity_gamma,
            )
            for key in keys
        ],
    )[0]
    members = eligible[picked_key]
    selected: UserInterest = draw.choices(
        members,
        weights=[
            _weight(
                plan.heat[member.id],
                stats.interest_counts.get(member.id, 0),
                config.intra_subject_rarity_gamma,
            )
            for member in members
        ],
    )[0]

    debug = SelectionDebug(
        total_subjects=len(groups),
        eligible_subject_count=len(eligible),
        fail_open=fail_open,
        picked_subject="(solo)" if picked_key.startswith(_SOLO_PREFIX) else picked_key,
        candidates_count=sum(len(members) for members in groups.values()),
        topic_cooldown_hours=round(plan.topic_cooldown.total_seconds() / 3600, 1),
    )
    return selected, debug
