"""One rehearsal allowance covers written calls, coaching and explicit native Live openings."""

from datetime import datetime, timedelta
from uuid import UUID

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from src.core.config import settings
from src.domains.conversations.live_models import LiveReservation
from src.domains.training.errors import refuse
from src.domains.training.execution_models import TrainingExecution
from src.domains.training.models import TrainingAttempt


async def check_attempt_budget(db: AsyncSession, owner: UUID, attempt: UUID, now: datetime) -> None:
    """Count all admitted requests under the caller's training owner fence, including failures."""
    generations = await db.scalar(
        select(TrainingAttempt.live_generation).where(
            TrainingAttempt.id == attempt, TrainingAttempt.user_id == owner
        )
    )
    calls = await db.scalar(
        select(func.count())
        .select_from(TrainingExecution)
        .where(TrainingExecution.user_id == owner, TrainingExecution.attempt_id == attempt)
    )
    since = now - timedelta(minutes=1)
    recent = await db.scalar(
        select(func.count())
        .select_from(TrainingExecution)
        .where(TrainingExecution.user_id == owner, TrainingExecution.created_at > since)
    )
    connections = await db.scalar(
        select(func.count())
        .select_from(LiveReservation)
        .where(
            LiveReservation.user_id == owner,
            LiveReservation.attempt_id.is_not(None),
            LiveReservation.created_at > since,
        )
    )
    if (calls or 0) + (generations or 0) >= settings.training_turns_per_attempt or (
        (recent or 0) + (connections or 0) >= settings.training_runs_per_minute
    ):
        refuse("training_run_limit", 429)
