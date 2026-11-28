"""Content-free native decision row for a paid World call (a translation, a lot of remarks)."""

from datetime import datetime
from uuid import UUID

from src.domains.agents.effects.decision_recorder import record_decision_once
from src.domains.agents.effects.decisions import out_of_turn_decision
from src.domains.agents.effects.models import DecisionOutcome, EffectSource


async def file_translation(
    *,
    user_id: UUID,
    run_id: str,
    started_at: datetime,
    outcome: DecisionOutcome,
    route: str = "world_translation",
) -> None:
    """Record content-free evidence of a paid World call through the payer's native effect register.

    Args:
        user_id: Account the call was made for.
        run_id: Run the spend is accounted under.
        started_at: When the call began.
        outcome: How the call ended.
        route: What the row is filed as; a translation unless the caller says otherwise.
    """
    decision = out_of_turn_decision(
        run_id=run_id, user_id=user_id, thread_id=run_id, source=EffectSource.USER.value
    )
    decision.route = route
    decision.started_at = started_at
    decision.outcome = outcome
    await record_decision_once(decision)
