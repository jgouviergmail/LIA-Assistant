"""One filtered union supplies exact history counts without duplicating saved repetitions."""

from uuid import UUID

from sqlalchemy import func, select, true
from sqlalchemy.ext.asyncio import AsyncSession

from src.core.retention import published_deadline
from src.core.security.utils import decrypt_data
from src.core.training import PracticeLanguage
from src.domains.training.export import training_export_query
from src.domains.training.models import TrainingAttempt, TrainingPayload, TrainingSavedOutcome
from src.domains.training.saved_repository import saved_content
from src.domains.training.schemas import AttemptContent
from src.domains.training.types import TrainingFeature
from src.domains.training.usage import read_attempt_usage
from src.domains.training.usage_schemas import AttemptUsage
from src.domains.training.workspace_schemas import HistoryEntry


def _entry(
    identity: UUID,
    attempt: TrainingAttempt | None,
    payload: TrainingPayload | None,
    saved: TrainingSavedOutcome | None,
    usage: AttemptUsage,
) -> HistoryEntry:
    """Read only the available side; a retained copy never reopens expired scene words."""
    if attempt is not None and payload is not None:
        content = AttemptContent.model_validate_json(decrypt_data(payload.content_encrypted))
        return HistoryEntry(
            id=identity,
            revision=attempt.revision,
            usage=usage,
            exercise_id=attempt.exercise_id,
            title=content.preparation.title,
            phase=attempt.phase,
            created_at=attempt.created_at,
            expires_at=published_deadline(attempt.expires_at),
            saved_outcome_id=saved.id if saved else None,
            saved_revision=saved.revision if saved else None,
        )
    if saved is None:
        raise ValueError("training_history_record_missing")
    return HistoryEntry(
        id=identity,
        kind="saved",
        revision=saved.revision,
        usage=usage,
        exercise_id=saved.exercise_id,
        title=saved_content(saved).title,
        phase="closed",
        created_at=saved.origin_created_at,
        expires_at=None,
        saved_outcome_id=saved.id,
        saved_revision=saved.revision,
    )


async def history_page(
    db: AsyncSession,
    owner: UUID,
    feature: TrainingFeature,
    offset: int,
    limit: int,
    *,
    language: PracticeLanguage | None = None,
) -> tuple[list[HistoryEntry], int]:
    """Coalesce by immutable origin identity, then count/page the same owner-scoped union.

    Args:
        language: For the Language Quarter, the one practised language whose sessions are
            listed; every language is its own world. A language session keeps no saved copy
            (the notebook keeps what it taught), so only sessions are filtered.
    """
    sessions = TrainingAttempt.__table__.c
    transient_query = (
        training_export_query("training_attempts", owner)
        .with_only_columns(sessions.id, sessions.created_at)
        .where(sessions.feature == feature)
        .order_by(None)
    )
    if language is not None:
        transient_query = transient_query.where(sessions.practice_language == language)
    transient = transient_query.cte("training_transient")
    retained = (
        select(TrainingSavedOutcome)
        .where(TrainingSavedOutcome.user_id == owner, TrainingSavedOutcome.feature == feature)
        .cte("training_retained")
    )
    visible = (
        select(
            func.coalesce(transient.c.id, retained.c.origin_attempt_ref).label("id"),
            func.coalesce(transient.c.created_at, retained.c.origin_created_at).label("created_at"),
            transient.c.id.label("attempt_id"),
            retained.c.id.label("saved_id"),
        )
        .select_from(
            transient.join(retained, transient.c.id == retained.c.origin_attempt_ref, full=True)
        )
        .cte("training_history")
    )
    page = (
        select(visible)
        .order_by(visible.c.created_at.desc(), visible.c.id.desc())
        .offset(offset)
        .limit(limit)
        .cte("training_page")
    )
    total = select(func.count().label("total")).select_from(visible).cte("training_total")
    rows = (
        await db.execute(
            select(page.c.id, TrainingAttempt, TrainingPayload, TrainingSavedOutcome, total.c.total)
            .select_from(total)
            .outerjoin(page, true())
            .outerjoin(TrainingAttempt, TrainingAttempt.id == page.c.attempt_id)
            .outerjoin(TrainingPayload, TrainingPayload.id == page.c.attempt_id)
            .outerjoin(TrainingSavedOutcome, TrainingSavedOutcome.id == page.c.saved_id)
            .order_by(page.c.created_at.desc(), page.c.id.desc())
        )
    ).all()
    usage = await read_attempt_usage(
        db,
        owner,
        [row.id for row in rows if row.id is not None],
    )
    items = [
        _entry(identity, attempt, payload, saved, usage[identity])
        for identity, attempt, payload, saved, _ in rows
        if identity is not None
    ]
    return items, int(rows[0][-1])
