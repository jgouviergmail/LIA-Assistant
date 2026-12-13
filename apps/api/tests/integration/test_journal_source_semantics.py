"""Source identity follows consumed evidence, not exposure bookkeeping."""

from contextlib import asynccontextmanager
from dataclasses import replace
from datetime import UTC, date, datetime, timedelta
from unittest.mock import AsyncMock
from uuid import uuid4

import pytest

from src.core.config import settings
from src.core.constants import RELATION_DEBRIEF_BODY_VERSION
from src.domains.conversations.exchange_history_models import ExchangeAuthor, ExchangeRecord
from src.domains.habits import portrait_source as habits_source
from src.domains.habits.models import UserHabit
from src.domains.habits.repository import HabitsRepository
from src.domains.interests import portrait_source as interests_source
from src.domains.interests.models import UserInterest
from src.domains.interests.repository import InterestRepository
from src.domains.journals import source_state
from src.domains.journals.consolidation_lifecycle import consolidation_needed
from src.domains.journals.source_state import portrait_source_state
from src.domains.relations.debrief import portrait_source as debrief_source
from src.domains.relations.debrief.models import DebriefState, RelationDebrief
from src.domains.shared import portrait_sources
from src.domains.users.models import User

pytestmark = [pytest.mark.integration, pytest.mark.asyncio]


def authorize_source(monkeypatch, db, source) -> AsyncMock:
    """Install one source alone, its gate open; the gate is returned to be closed by a test."""

    @asynccontextmanager
    async def context():
        yield db

    allowed = AsyncMock(return_value=True)
    monkeypatch.setattr(source, "_allowed", allowed)
    monkeypatch.setattr(source, "get_db_context", context)
    monkeypatch.setattr(
        portrait_sources,
        "_REGISTRY",
        {
            source.KEY: (
                getattr(source, f"read_{source.KEY}"),
                replace(source.FRESHNESS, allowed=allowed),
            )
        },
    )
    return allowed


async def owner(db):
    user = User(email=f"source-semantics-{uuid4().hex}@example.test", hashed_password="x")
    db.add(user)
    await db.flush()
    return user


async def test_interest_notification_cooldown_does_not_change_evidence_identity(
    async_session, monkeypatch
):
    db = async_session
    user = await owner(db)
    authorize_source(monkeypatch, db, interests_source)
    interest = UserInterest(
        user_id=user.id,
        topic="Observing migratory birds",
        category="other",
        last_mentioned_at=datetime.now(UTC),
    )
    db.add(interest)
    await db.flush()
    before = await portrait_source_state(db, user)
    rendered_before = await interests_source.read_interests(user_id=user.id, language="en")
    previous_stamp = interest.updated_at
    await InterestRepository(db).mark_notified(interest)
    await db.flush()
    assert interest.updated_at != previous_stamp
    rendered_after = await interests_source.read_interests(user_id=user.id, language="en")
    assert rendered_before.text == rendered_after.text
    assert await portrait_source_state(db, user) == before


async def test_habit_profile_changed_without_mirror_row_changes_is_stale(
    async_session, monkeypatch
):
    db = async_session
    user = await owner(db)
    authorize_source(monkeypatch, db, habits_source)
    now = datetime.now(UTC)
    repo = HabitsRepository(db)
    await repo.upsert_profile(user.id, {"sparse": True, "active_days_fraction": 0.25}, now, None)
    before = await portrait_source_state(db, user)
    rendered_before = await habits_source.read_habits(user_id=user.id, language="en")
    assert rendered_before.used == 1
    assert await repo.list_habits(user.id) == []
    await repo.upsert_profile(
        user.id, {"sparse": True, "active_days_fraction": 0.5}, now + timedelta(seconds=1), None
    )
    user_id = user.id
    db.expire_all()
    # Scalar snapshot ownership survives expire_all without lazy IO.
    user = await db.get(User, user_id)
    rendered_after = await habits_source.read_habits(user_id=user.id, language="en")
    assert rendered_before.text != rendered_after.text
    assert await portrait_source_state(db, user) != before


async def test_identical_habit_profile_recompute_keeps_evidence_identity(
    async_session, monkeypatch
):
    db = async_session
    user = await owner(db)
    authorize_source(monkeypatch, db, habits_source)
    now = datetime.now(UTC)
    repo = HabitsRepository(db)
    payload = {"sparse": True, "active_days_fraction": 0.25}
    await repo.upsert_profile(user.id, payload, now, None)
    before = await portrait_source_state(db, user)
    await repo.upsert_profile(user.id, payload, now + timedelta(hours=1), now)
    assert await portrait_source_state(db, user) == before


async def test_the_nightly_need_refresh_preserves_identity_but_a_read_descriptor_changes_it(
    async_session, monkeypatch
):
    """ADR-375: the nightly refresh rewrites a need's counts every night; the
    portrait reads its cadence, weekday, part of the day and intent only."""
    db = async_session
    user = await owner(db)
    authorize_source(monkeypatch, db, habits_source)
    now = datetime.now(UTC)
    payload = {
        "version": 2,
        "domain": "event",
        "cadence": "weekly",
        "weekday": 6,
        "usual_hour": 19.5,
        "prefill_hour": 19.25,
        "part_of_day": "evening",
        "distinct_days": 4,
        "active_days": 9,
        "occurrences": 4,
        "at_automation_bar": False,
        "last_day": now.date().isoformat(),
        "usual_intent": "search",
    }
    habit = UserHabit(
        user_id=user.id,
        kind="recurring_request",
        key="event",
        payload=payload,
        last_observed_at=now,
    )
    db.add(habit)
    await db.flush()
    before = await portrait_source_state(db, user)
    repo = HabitsRepository(db)
    await repo.upsert_habit(
        user_id=user.id,
        kind="recurring_request",
        key="event",
        payload={**payload, "distinct_days": 6, "occurrences": 7, "usual_hour": 19.75},
        last_observed_at=now + timedelta(days=1),
    )
    await repo.record_feedback(user.id, "recurring_request", "event", positive=True)
    await db.flush()
    assert await portrait_source_state(db, user) == before
    await repo.upsert_habit(
        user_id=user.id,
        kind="recurring_request",
        key="event",
        payload={**payload, "part_of_day": "night"},
        last_observed_at=now + timedelta(days=2),
    )
    await db.flush()
    assert await portrait_source_state(db, user) != before


async def test_debrief_cost_and_lease_bookkeeping_preserve_identity_but_state_changes_it(
    async_session, monkeypatch
):
    db = async_session
    user = await owner(db)
    authorize_source(monkeypatch, db, debrief_source)
    now = datetime.now(UTC)
    debrief = RelationDebrief(
        user_id=user.id,
        name_key="alex",
        display_name="Alex",
        generated_for=now.date(),
        generated_at=now,
        language="en",
        scope_digest="a" * 64,
        state=DebriefState.READY,
        body={
            "version": RELATION_DEBRIEF_BODY_VERSION,
            "headline": "Plans remain tentative",
            "where_we_stand": "Alex suggested a meeting and the date has yet to be confirmed.",
        },
    )
    db.add(debrief)
    await db.flush()
    before = await portrait_source_state(db, user)
    debrief.usage = {"cost_eur": 0.02}
    debrief.claim_owner = uuid4()
    debrief.held_until = now + timedelta(hours=1)
    await db.flush()
    assert await portrait_source_state(db, user) == before
    debrief.state = DebriefState.BUILDING
    await db.flush()
    assert await portrait_source_state(db, user) != before


def _debrief(user: User, name: str, *, generated_for: date) -> RelationDebrief:
    """A ready debrief written for one local day."""
    return RelationDebrief(
        user_id=user.id,
        name_key=name,
        display_name=name.title(),
        generated_for=generated_for,
        generated_at=datetime.now(UTC),
        language="en",
        scope_digest="a" * 64,
        state=DebriefState.READY,
        body={
            "version": RELATION_DEBRIEF_BODY_VERSION,
            "headline": "Plans remain tentative",
            "where_we_stand": "A meeting was suggested and its date is not confirmed.",
        },
    )


def _on(monkeypatch, day: date) -> None:
    """Read the sources as on ``day``, the person's local date."""
    monkeypatch.setattr(source_state, "_today", lambda _user: day)


async def test_a_new_day_moves_the_debriefs_identity_only_when_one_ages_out(
    async_session, monkeypatch
):
    """A consolidation is paid for what its sources hold, never for the date alone."""
    db = async_session
    user = await owner(db)
    authorize_source(monkeypatch, db, debrief_source)
    written = date(2026, 6, 10)
    max_age = settings.relation_debrief_injection_max_age_days
    db.add(_debrief(user, "alex", generated_for=written))
    await db.flush()

    _on(monkeypatch, written)
    before = await portrait_source_state(db, user)
    # Every day the debrief is still young enough to be read: nothing moved.
    for later in range(1, max_age + 1):
        _on(monkeypatch, written + timedelta(days=later))
        assert await portrait_source_state(db, user) == before, f"day +{later}"
    # The day it grows older than the published age, the source reads one debrief less.
    _on(monkeypatch, written + timedelta(days=max_age + 1))
    assert await portrait_source_state(db, user) != before


async def test_an_account_with_no_debrief_keeps_one_identity_whatever_the_day(
    async_session, monkeypatch
):
    db = async_session
    user = await owner(db)
    authorize_source(monkeypatch, db, debrief_source)

    _on(monkeypatch, date(2026, 6, 10))
    before = await portrait_source_state(db, user)
    _on(monkeypatch, date(2026, 6, 11))

    assert await portrait_source_state(db, user) == before


async def test_a_portrait_is_not_compiled_again_for_a_new_day_alone(async_session, monkeypatch):
    """The decision to pay reads the same identity: a quiet account costs nothing."""
    db = async_session
    user = await owner(db)
    authorize_source(monkeypatch, db, debrief_source)
    compiled = date(2026, 6, 10)
    db.add(_debrief(user, "alex", generated_for=compiled))
    await db.flush()
    _on(monkeypatch, compiled)
    # Compiled a moment ago: nothing here is due by the background period alone.
    await _settled(db, user, hours_ago=0)
    assert not await consolidation_needed(db, user)

    _on(monkeypatch, compiled + timedelta(days=1))

    assert not await consolidation_needed(db, user)
    # A debrief that aged out is work again: the portrait read it, and no longer may.
    _on(
        monkeypatch,
        compiled + timedelta(days=settings.relation_debrief_injection_max_age_days + 1),
    )
    assert await consolidation_needed(db, user)


# The rhythm of a consolidation (ADR-343 amendment 2026-12-10): what LIA keeps about the
# person and what was said are BACKGROUND matter, paid for once in a period; a setting,
# a gate that closed and something erased are settled at the next pass.


def _well_within() -> float:
    """Hours ago that are well inside the background period."""
    return settings.journal_consolidation_background_hours / 2


def _past() -> float:
    """Hours ago that are past the background period."""
    return settings.journal_consolidation_background_hours + 1


async def _settled(db, user: User, *, hours_ago: float) -> None:
    """A portrait compiled from the sources as they stand, ``hours_ago`` hours ago."""
    user.journal_last_attempt_status = "success"
    user.journal_consolidated_revision = user.journal_revision
    user.journal_last_consolidated_at = datetime.now(UTC) - timedelta(hours=hours_ago)
    user.journal_portrait_sources = {
        "journal_revision": user.journal_revision,
        "source_state": await portrait_source_state(db, user),
    }
    await db.flush()


def _interest(user: User, topic: str) -> UserInterest:
    return UserInterest(
        user_id=user.id, topic=topic, category="other", last_mentioned_at=datetime.now(UTC)
    )


async def test_what_a_source_gained_waits_for_the_background_period(async_session, monkeypatch):
    db = async_session
    user = await owner(db)
    authorize_source(monkeypatch, db, interests_source)
    db.add(_interest(user, "Observing migratory birds"))
    await db.flush()
    await _settled(db, user, hours_ago=_well_within())

    db.add(_interest(user, "Restoring old maps"))
    await db.flush()

    # The portrait is stale, and says so on its page; it is not paid for again yet.
    assert not await consolidation_needed(db, user)
    user.journal_last_consolidated_at = datetime.now(UTC) - timedelta(hours=_past())
    await db.flush()
    assert await consolidation_needed(db, user)


@pytest.mark.parametrize(
    ("status", "again"),
    [
        ("sources_unavailable", True),
        ("failed", True),
        ("invalid_output", True),
        ("stale", True),
        ("success", False),
        ("no_op", False),
    ],
)
async def test_an_attempt_that_did_not_settle_is_taken_again_at_the_next_pass(
    async_session, monkeypatch, status: str, again: bool
):
    """An attempt that ended without settling owes its work; a settled one owes nothing."""
    db = async_session
    user = await owner(db)
    authorize_source(monkeypatch, db, interests_source)
    await _settled(db, user, hours_ago=_well_within())

    user.journal_last_attempt_status = status
    await db.flush()

    assert await consolidation_needed(db, user) is again


async def test_a_portrait_with_no_readable_provenance_is_compiled_again(async_session, monkeypatch):
    """Words nobody can say the sources of are no current portrait."""
    db = async_session
    user = await owner(db)
    authorize_source(monkeypatch, db, interests_source)
    await _settled(db, user, hours_ago=_well_within())
    assert not await consolidation_needed(db, user)

    user.journal_portrait_sources = None
    await db.flush()

    assert await consolidation_needed(db, user)


async def test_a_first_consolidation_does_not_wait_for_a_period(async_session, monkeypatch):
    """With no consolidation behind it there is no period to count from: matter is due."""
    db = async_session
    user = await owner(db)
    authorize_source(monkeypatch, db, interests_source)
    await _settled(db, user, hours_ago=_well_within())
    user.journal_last_consolidated_at = None
    db.add(_interest(user, "Observing migratory birds"))
    await db.flush()

    assert await consolidation_needed(db, user)


async def test_what_a_source_lost_is_settled_at_the_next_pass(async_session, monkeypatch):
    """Something the person removed must not stay in a portrait for a whole period."""
    db = async_session
    user = await owner(db)
    authorize_source(monkeypatch, db, interests_source)
    kept, removed = _interest(user, "Observing migratory birds"), _interest(user, "Old maps")
    db.add_all([kept, removed])
    await db.flush()
    await _settled(db, user, hours_ago=_well_within())

    await db.delete(removed)
    await db.flush()

    assert await consolidation_needed(db, user)


async def test_a_gate_that_closed_is_settled_at_the_next_pass(async_session, monkeypatch):
    db = async_session
    user = await owner(db)
    allowed = authorize_source(monkeypatch, db, interests_source)
    db.add(_interest(user, "Observing migratory birds"))
    await db.flush()
    await _settled(db, user, hours_ago=_well_within())

    allowed.return_value = False

    assert await consolidation_needed(db, user)


async def test_a_rendering_setting_that_changed_is_settled_at_the_next_pass(
    async_session, monkeypatch
):
    db = async_session
    user = await owner(db)
    authorize_source(monkeypatch, db, interests_source)
    await _settled(db, user, hours_ago=_well_within())

    user.language = "de"
    await db.flush()

    assert await consolidation_needed(db, user)


async def test_a_journal_that_changed_is_settled_at_the_next_pass(async_session, monkeypatch):
    db = async_session
    user = await owner(db)
    authorize_source(monkeypatch, db, interests_source)
    await _settled(db, user, hours_ago=_well_within())

    user.journal_revision += 1
    await db.flush()

    assert await consolidation_needed(db, user)


def _said(user: User, words: str, *, at: datetime, **marks) -> ExchangeRecord:
    return ExchangeRecord(
        user_id=user.id,
        message_id=uuid4(),
        conversation_id=uuid4(),
        author=ExchangeAuthor.PERSON,
        words=words,
        written_at=at,
        **marks,
    )


async def test_what_was_said_since_is_read_once_in_the_background_period(
    async_session, monkeypatch
):
    db = async_session
    user = await owner(db)
    user.journal_consolidation_with_history = True
    authorize_source(monkeypatch, db, interests_source)
    now = datetime.now(UTC)
    # Said before the last consolidation: it read it already.
    db.add(_said(user, "An earlier word", at=now - timedelta(hours=_past() + 5)))
    await db.flush()
    await _settled(db, user, hours_ago=_past())
    assert not await consolidation_needed(db, user)

    await _settled(db, user, hours_ago=_well_within())
    db.add(_said(user, "A new word", at=now))
    await db.flush()
    # Something was said since, and the period has not gone by: not yet.
    assert not await consolidation_needed(db, user)

    user.journal_last_consolidated_at = now - timedelta(hours=_past())
    await db.flush()
    assert await consolidation_needed(db, user)


async def test_what_was_said_is_no_matter_for_an_account_that_does_not_have_it_read(
    async_session, monkeypatch
):
    db = async_session
    user = await owner(db)
    authorize_source(monkeypatch, db, interests_source)
    now = datetime.now(UTC)
    db.add(_said(user, "A new word", at=now))
    await db.flush()

    # The person did not let the consolidation read their exchanges. (The choice is a
    # rendering setting: each one is settled before what was said is looked at.)
    user.journal_consolidation_with_history = False
    await _settled(db, user, hours_ago=_past())
    assert not await consolidation_needed(db, user)

    # They did, but the history itself is switched off.
    user.journal_consolidation_with_history = True
    user.exchange_history_enabled = False
    await _settled(db, user, hours_ago=_past())
    assert not await consolidation_needed(db, user)

    user.exchange_history_enabled = True
    await db.flush()
    assert await consolidation_needed(db, user)


async def test_a_routine_s_turn_alone_is_no_matter(async_session, monkeypatch):
    """An automatism that ran is nothing to step back from: it buys no consolidation."""
    db = async_session
    user = await owner(db)
    user.journal_consolidation_with_history = True
    authorize_source(monkeypatch, db, interests_source)
    await _settled(db, user, hours_ago=_past())

    db.add(_said(user, "Morning brief", at=datetime.now(UTC), automated=True, run_id="run-routine"))
    await db.flush()

    assert not await consolidation_needed(db, user)
