"""Content-free USER decision, filed once and read back instead of assumed present."""

from datetime import datetime
from uuid import UUID

from sqlalchemy import select

from src.domains.agents.effects.decision_recorder import record_decision_once
from src.domains.agents.effects.decisions import out_of_turn_decision
from src.domains.agents.effects.models import AgentDecision, DecisionOutcome, EffectSource
from src.infrastructure.database.session import get_db_context


async def file_coach(*, user_id: UUID, run_id: str, started_at: datetime, outcome: str) -> bool:
    """No action effect: this model only proposes words and changes no ticket."""
    decision = out_of_turn_decision(
        run_id=run_id, user_id=user_id, thread_id=run_id, source=EffectSource.USER.value
    )
    decision.route = "focus_coach"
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
        return (
            await db.scalar(
                select(AgentDecision.id).where(
                    AgentDecision.run_id == run_id, AgentDecision.user_id == user_id
                )
            )
            is not None
        )
