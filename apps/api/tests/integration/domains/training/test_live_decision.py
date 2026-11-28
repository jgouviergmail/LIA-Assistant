"""A private voice connection is filed in the decision register, on real PostgreSQL.

What must hold (ADR-263): a Theatre rehearsal or a Language session held by VOICE runs on the
person's own Live key, so no platform accounting names its run — it is filed all the same, once,
when the person closes it, under the run its opening collected its consultation in. The row says
what the connection MEASURED: its connected time, even when the close comes days after a lost
transport, and ``answered`` only when some was measured. A connection whose credential was never
issued files nothing, an account files only its own, and a close replayed after a lost response
adds nothing.
"""

from datetime import UTC, datetime, timedelta
from decimal import Decimal
from typing import Literal
from uuid import UUID, uuid4

import pytest
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession

from src.core.config import settings
from src.core.conversation_execution import ExecutionPhase
from src.domains.agents.effects.decisions import OUT_OF_TURN_EXECUTION_MODE
from src.domains.agents.effects.models import AgentDecision, DecisionOutcome, EffectSource
from src.domains.conversations.live_models import LiveReservation
from src.domains.conversations.reservation_repository import ConversationReservationRepository
from src.domains.live.session_start import live_session_run_id
from src.domains.training import live_routes
from src.domains.training.controls import TrainingControls
from src.domains.training.decision import file_live_decision
from src.domains.training.live_schemas import TrainingLiveClose
from src.domains.training.live_usage_models import TrainingLiveUsage
from src.domains.training.live_usage_schemas import LiveUsageObservation
from src.domains.training.schemas import ControlCommand, CreateAttempt, Preparation
from src.domains.training.service import TrainingService
from src.domains.training.types import TrainingFeature
from src.domains.users.models import User
from tests.helpers.committed_users import commit_owner

pytestmark = pytest.mark.integration

#: How long before its close a connection of these tests was opened, by default.
_OPENED_AGO = timedelta(minutes=10)


async def _reserved(engine: AsyncEngine, owner: UUID, feature: TrainingFeature) -> UUID:
    """Commit the closed reservation of one private connection; return its session identity."""
    session = uuid4()
    async with AsyncSession(engine) as db:
        db.add(
            LiveReservation(
                user_id=owner,
                feature=feature.value,
                attempt_id=uuid4(),
                attempt_revision=1,
                generation=1,
                capability_revision=1,
                live_capability_revision=1,
                worker_id=uuid4(),
                run_id=live_session_run_id(session.hex),
                stream_id=session.hex,
                phase=ExecutionPhase.CLOSED,
                closed_at=datetime.now(UTC),
            )
        )
        await db.commit()
    return session


async def _opened(
    engine: AsyncEngine,
    owner: UUID,
    session: UUID,
    *,
    seconds: float,
    ago: timedelta = _OPENED_AGO,
) -> datetime:
    """Commit the observation row an issued credential leaves; return when it was opened.

    Args:
        engine: The test database.
        owner: The account.
        session: The connection's identity.
        seconds: The connected time its observation holds once the close finalized it.
        ago: How long ago the credential was issued.
    """
    opened_at = datetime.now(UTC) - ago
    async with AsyncSession(engine) as db:
        db.add(
            TrainingLiveUsage(
                id=session,
                user_id=owner,
                attempt_id=uuid4(),
                generation=1,
                provider="gemini",
                model="voice-model",
                usd_eur_rate=Decimal(".9"),
                seconds=seconds,
                created_at=opened_at,
            )
        )
        await db.commit()
    return opened_at


async def _decisions(engine: AsyncEngine, owner: UUID) -> list[AgentDecision]:
    async with AsyncSession(engine) as db:
        rows = await db.scalars(select(AgentDecision).where(AgentDecision.user_id == owner))
        return list(rows.all())


@pytest.mark.parametrize(
    ("feature", "route"),
    [(TrainingFeature.THEATRE, "theatre_live"), (TrainingFeature.LANGUAGE, "language_live")],
)
async def test_a_closed_voice_connection_is_filed_once_under_its_run(
    async_engine: AsyncEngine,
    committed_user_ids: list[UUID],
    feature: TrainingFeature,
    route: str,
) -> None:
    owner = await commit_owner(async_engine, committed_user_ids)
    session = await _reserved(async_engine, owner, feature)
    opened_at = await _opened(async_engine, owner, session, seconds=95.5)

    first = await file_live_decision(user_id=owner, session=session)
    # A close replayed after a lost response: the same connection, nothing more to file.
    again = await file_live_decision(user_id=owner, session=session)

    assert first is True and again is True
    rows = await _decisions(async_engine, owner)
    assert len(rows) == 1
    row = rows[0]
    # The run the opening collected the selected ticket's consultation under: the registers join.
    assert row.run_id == row.thread_id == live_session_run_id(session.hex)
    assert (row.route, row.source, row.outcome) == (
        route,
        EffectSource.USER,
        DecisionOutcome.ANSWERED,
    )
    assert row.execution_mode == OUT_OF_TURN_EXECUTION_MODE and row.segments == 1
    # Dated from the connection's opening, lasting what it measured, pointing at no conversation.
    assert row.started_at == opened_at
    assert (row.ended_at - row.started_at, row.duration_ms) == (timedelta(seconds=95.5), 95_500)
    assert row.request_message_id is None and row.response_message_id is None


async def test_a_close_that_comes_days_late_states_the_measured_time_never_the_wait(
    async_engine: AsyncEngine, committed_user_ids: list[UUID]
) -> None:
    """A lost transport leaves the connection open until the person joins it from the workspace."""
    owner = await commit_owner(async_engine, committed_user_ids)
    session = await _reserved(async_engine, owner, TrainingFeature.THEATRE)
    opened_at = await _opened(async_engine, owner, session, seconds=95.5, ago=timedelta(days=3))

    assert await file_live_decision(user_id=owner, session=session) is True

    (row,) = await _decisions(async_engine, owner)
    assert row.started_at == opened_at
    assert row.ended_at == opened_at + timedelta(seconds=95.5)
    assert row.duration_ms == 95_500, "the three days before the close are no connected time"
    assert row.outcome is DecisionOutcome.ANSWERED


async def test_a_connection_that_measured_no_connected_time_is_filed_but_not_answered(
    async_engine: AsyncEngine, committed_user_ids: list[UUID]
) -> None:
    """A credential the browser never connected with: the run exists, nothing proves it answered."""
    owner = await commit_owner(async_engine, committed_user_ids)
    session = await _reserved(async_engine, owner, TrainingFeature.LANGUAGE)
    opened_at = await _opened(async_engine, owner, session, seconds=0)

    assert await file_live_decision(user_id=owner, session=session) is True

    (row,) = await _decisions(async_engine, owner)
    assert (row.route, row.outcome) == ("language_live", DecisionOutcome.INTERRUPTED)
    assert (row.started_at, row.ended_at, row.duration_ms) == (opened_at, opened_at, 0)


async def test_a_measure_longer_than_the_time_since_the_opening_is_bounded(
    async_engine: AsyncEngine, committed_user_ids: list[UUID]
) -> None:
    """The figure is the browser's: an impossible one neither costs the row nor dates it ahead."""
    owner = await commit_owner(async_engine, committed_user_ids)
    session = await _reserved(async_engine, owner, TrainingFeature.THEATRE)
    since = timedelta(seconds=30)
    opened_at = await _opened(async_engine, owner, session, seconds=1e12, ago=since)

    assert await file_live_decision(user_id=owner, session=session) is True

    (row,) = await _decisions(async_engine, owner)
    assert row.started_at == opened_at
    assert since <= row.ended_at - row.started_at < 2 * since
    assert row.ended_at <= datetime.now(UTC)


@pytest.mark.parametrize("action", ["pause", "stop"])
async def test_the_persons_close_files_the_connection_through_the_real_door(
    async_engine: AsyncEngine,
    committed_user_ids: list[UUID],
    monkeypatch: pytest.MonkeyPatch,
    action: Literal["pause", "stop"],
) -> None:
    """The HTTP close itself: native reservation, account fence, usage row, then the register."""
    monkeypatch.setattr(settings, "theatre_enabled", True)
    monkeypatch.setattr(settings, "live_enabled", True)
    owner = await commit_owner(async_engine, committed_user_ids)
    session = uuid4()
    run_id = live_session_run_id(session.hex)
    async with AsyncSession(async_engine, expire_on_commit=False) as db:
        service = TrainingService(db)
        grant = await service.grant(owner)
        await service.create(
            owner,
            CreateAttempt(
                command_id=uuid4(),
                resource_id=grant.resource_id,
                grant=grant.grant,
                preparation=Preparation(title="Synthetic rehearsal", goal="Ask for assistance"),
                modality="live",
            ),
        )
        await TrainingControls(db).apply(
            owner, grant.resource_id, ControlCommand(command_id=uuid4(), revision=1, action="start")
        )
        await db.commit()
        # What a completed opening leaves: its reservation running, its observation row.
        repo = ConversationReservationRepository(db)
        opening = await repo.open_training(
            owner, grant.resource_id, 2, session_id=session.hex, run_id=run_id, worker_id=uuid4()
        )
        await db.commit()
        assert await repo.finish(opening)
        db.add(
            TrainingLiveUsage(
                id=session,
                user_id=owner,
                attempt_id=grant.resource_id,
                generation=1,
                provider="gemini",
                model="voice-model",
                usd_eur_rate=Decimal(".9"),
                created_at=datetime.now(UTC) - _OPENED_AGO,
            )
        )
        await db.commit()
        user = await db.get(User, owner)
        assert user is not None
        db.expunge(user)

    # The browser's final cumulative observation rides the close, which finalizes it.
    close = TrainingLiveClose(
        command_id=uuid4(),
        generation=1,
        action=action,
        transport_joined=True,
        usage=LiveUsageObservation(
            reports=0, text_in=0, audio_in=0, text_out=0, audio_out=0, thoughts=0, seconds=42
        ),
    )
    status = await live_routes.close_live(session, close, user)
    # A lost response: the browser sends the identical close again.
    again = await live_routes.close_live(session, close, user)

    assert status.phase == again.phase == ExecutionPhase.CLOSED
    rows = await _decisions(async_engine, owner)
    assert len(rows) == 1
    assert (rows[0].run_id, rows[0].route) == (run_id, "theatre_live")
    assert (rows[0].source, rows[0].outcome) == (EffectSource.USER, DecisionOutcome.ANSWERED)
    # The connected time the close finalized, read back by the filing that follows it.
    assert rows[0].duration_ms == 42_000


async def test_a_connection_whose_credential_was_never_issued_files_nothing(
    async_engine: AsyncEngine, committed_user_ids: list[UUID]
) -> None:
    owner = await commit_owner(async_engine, committed_user_ids)
    # An opening that failed leaves its closed reservation and no observation row.
    session = await _reserved(async_engine, owner, TrainingFeature.THEATRE)

    assert await file_live_decision(user_id=owner, session=session) is False
    assert await _decisions(async_engine, owner) == []


async def test_an_account_files_only_its_own_connection(
    async_engine: AsyncEngine, committed_user_ids: list[UUID]
) -> None:
    owner = await commit_owner(async_engine, committed_user_ids)
    other = await commit_owner(async_engine, committed_user_ids)
    session = await _reserved(async_engine, owner, TrainingFeature.LANGUAGE)
    await _opened(async_engine, owner, session, seconds=95.5)

    assert await file_live_decision(user_id=other, session=session) is False
    assert await _decisions(async_engine, other) == []
    assert await _decisions(async_engine, owner) == []
