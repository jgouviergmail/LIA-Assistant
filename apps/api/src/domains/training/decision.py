"""File a content-free user-requested model decision, without an ordinary conversation.

Two kinds of run reach the decision register from a private rehearsal, each once:

- a WRITTEN call (actor, coach, research), billed by the platform and filed by its runner once
  it was actually sent (:func:`file_decision`);
- a VOICE connection, which runs on the person's own Live key: nothing of it is billed by the
  platform, so no accounting names it — it is filed when the person closes it
  (:func:`file_live_decision`), as an ordinary Live session files its own
  (``infrastructure/scheduler/voice_session_closing``), with no archive, card or learning.
  Its row states what the connection MEASURED: the connected time its repetition shows, and
  ``answered`` only when it measured some — a close may come days after a lost transport, and
  a credential the browser never connected with is no answered run.
"""

from datetime import UTC, datetime, timedelta
from uuid import UUID

import structlog
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from src.core.constants import TRAINING_LIVE_ROUTE_SUFFIX
from src.domains.agents.effects.decision_recorder import record_decision_once
from src.domains.agents.effects.decisions import out_of_turn_decision
from src.domains.agents.effects.models import AgentDecision, DecisionOutcome, EffectSource
from src.domains.conversations.live_models import LiveReservation
from src.domains.training.execution_models import ExecutionOutcome
from src.domains.training.features import training_policy
from src.domains.training.live_usage_models import TrainingLiveUsage
from src.domains.training.types import TrainingFeature
from src.infrastructure.database.session import get_db_context

logger = structlog.get_logger(__name__)


async def file_decision(
    *,
    user_id: UUID,
    run_id: str,
    started_at: datetime,
    purpose: str,
    outcome: ExecutionOutcome,
    feature: TrainingFeature,
) -> bool:
    """Actor and coach only propose words; neither is a real-world action effect."""
    decision = out_of_turn_decision(
        run_id=run_id, user_id=user_id, thread_id=run_id, source=EffectSource.USER.value
    )
    decision.route = training_policy(feature).slot_for(purpose)
    decision.started_at = started_at
    decision.outcome = (
        DecisionOutcome.ANSWERED
        if outcome == "answered"
        else (
            DecisionOutcome.INTERRUPTED
            if outcome in {"revoked", "cancelled"}
            else DecisionOutcome.FAILED
        )
    )
    await record_decision_once(decision)
    async with get_db_context() as db:
        return await _filed(db, user_id, run_id)


async def _filed(db: AsyncSession, user_id: UUID, run_id: str) -> bool:
    """Whether the run's row is in the register — read back, never assumed."""
    return (
        await db.scalar(
            select(AgentDecision.id).where(
                AgentDecision.run_id == run_id, AgentDecision.user_id == user_id
            )
        )
        is not None
    )


def live_route(feature: TrainingFeature) -> str:
    """The route a feature's private voice connection is filed under.

    Args:
        feature: The workspace the connection rehearses in.

    Returns:
        ``theatre_live`` or ``language_live``: never a platform slot's name.
    """
    return f"{feature.value}{TRAINING_LIVE_ROUTE_SUFFIX}"


def connected_seconds(observed: float, since_opening: float) -> float:
    """The connected time a connection measured, bounded by the time since it opened.

    The figure is the browser's cumulative observation, finalized by the close (or the
    provider's own duration): a connection cannot have run longer than the time elapsed since
    its opening, and a value that is not a duration measures nothing.

    Args:
        observed: The seconds the connection's observation row holds.
        since_opening: The seconds elapsed since the credential was issued.

    Returns:
        The seconds to state, ``0.0`` when nothing was measured.
    """
    ceiling = max(0.0, since_opening)
    if 0 < observed <= ceiling:
        return observed
    return ceiling if observed > ceiling else 0.0


async def file_live_decision(*, user_id: UUID, session: UUID) -> bool:
    """File the private voice connection the person just closed — once, content-free.

    Read from the connection's two content-free rows, after its close committed: the
    observation row exists only for a connection whose credential was issued (an opening that
    failed files nothing); it dates the start and holds the connected time the close just
    finalized. The reservation names the run — the one the selected ticket's consultation was
    collected under at the opening, so the two registers join — and the workspace.

    The row says what the connection MEASURED, never what the wall clock suggests: a close may
    come days after a lost transport (the workspace keeps the connection until the person
    joins it), so the end is the opening plus the connected time, and the outcome is
    ``answered`` only when some was measured — a credential the browser never connected with
    keeps the register's ``interrupted``. A close replayed after a lost response files nothing
    more. A rehearsal the person erased while its connection was open took its observation row
    with it: nothing dates that run any more, and nothing is filed.

    Never raises: the connection is closed already, and a register that could turn that close
    into an error would cost the person their way out.

    Args:
        user_id: The account that closed the connection.
        session: The connection's stable identity.

    Returns:
        Whether the connection's row is in the register after this call.
    """
    try:
        async with get_db_context() as db:
            observation = (
                await db.execute(
                    select(TrainingLiveUsage.created_at, TrainingLiveUsage.seconds).where(
                        TrainingLiveUsage.id == session, TrainingLiveUsage.user_id == user_id
                    )
                )
            ).first()
            reservation = (
                await db.execute(
                    select(LiveReservation.run_id, LiveReservation.feature).where(
                        LiveReservation.user_id == user_id,
                        LiveReservation.stream_id == session.hex,
                        LiveReservation.attempt_id.is_not(None),
                    )
                )
            ).first()
            if observation is None or reservation is None or reservation.feature is None:
                return False
            if await _filed(db, user_id, reservation.run_id):
                return True
        opened_at: datetime = observation.created_at
        connected = connected_seconds(
            float(observation.seconds), (datetime.now(UTC) - opened_at).total_seconds()
        )
        decision = out_of_turn_decision(
            run_id=reservation.run_id,
            user_id=user_id,
            thread_id=reservation.run_id,
            source=EffectSource.USER.value,
        )
        decision.route = live_route(TrainingFeature(reservation.feature))
        decision.started_at = opened_at
        decision.ended_at = opened_at + timedelta(seconds=connected)
        # Closed from an explicit result: connected time was measured, or the default stands.
        if connected > 0:
            decision.outcome = DecisionOutcome.ANSWERED
        await record_decision_once(decision)
        async with get_db_context() as db:
            return await _filed(db, user_id, reservation.run_id)
    except Exception as exc:  # noqa: BLE001 - observing never breaks the observed
        logger.warning("training_live_decision_not_recorded", error_type=type(exc).__name__)
        return False
