"""Portable rehearsal fields obey the same original deadline as a private read."""

from uuid import UUID

from sqlalchemy import Select, func, or_, select

from src.domains.training.lineage import lineage_valid
from src.domains.training.mail_models import TrainingMailHandoff, TrainingMailPayload
from src.domains.training.models import TrainingAttempt, TrainingPayload, TrainingSavedOutcome
from src.domains.workboard.board_queries import visible_predicate
from src.domains.workboard.models import WorkboardTicket

TRAINING_EXPORT_TABLES = frozenset(
    {"training_attempts", "training_payloads", "training_mail_payloads"}
)


def training_export_query(table_name: str, owner: UUID) -> Select[tuple[object, ...]]:
    """Select only existing owner payloads; propagate expiry to the archive lifetime."""
    if table_name == "training_mail_payloads":
        return _mail_export_query(owner)
    attempt = TrainingAttempt.__table__
    payload = TrainingPayload.__table__
    columns = (
        (payload.c.id, payload.c.created_at, payload.c.content_encrypted, attempt.c.expires_at)
        if table_name == "training_payloads"
        else (
            attempt.c.id,
            attempt.c.exercise_id,
            attempt.c.created_at,
            attempt.c.expires_at,
            attempt.c.phase,
            attempt.c.started_at,
            attempt.c.stopped_at,
            attempt.c.outcome,
        )
    )
    return (
        select(*columns)
        .select_from(
            attempt.join(
                payload, (attempt.c.id == payload.c.id) & (attempt.c.user_id == payload.c.user_id)
            )
        )
        .where(
            attempt.c.user_id == owner,
            attempt.c.expires_at > func.clock_timestamp(),
            lineage_valid(attempt.c.id, owner),
            or_(
                attempt.c.source_kind != "workboard_ticket",
                select(WorkboardTicket.id)
                .where(WorkboardTicket.id == attempt.c.source_ticket_id, visible_predicate(owner))
                .exists(),
            ),
        )
        .order_by(attempt.c.created_at, attempt.c.id)
    )


def _mail_export_query(owner: UUID) -> Select[tuple[object, ...]]:
    """Unadopted edited words keep their exact source revision, ACL and earliest deadline."""
    handoff, payload = TrainingMailHandoff.__table__, TrainingMailPayload.__table__
    readable_attempts = (
        training_export_query("training_attempts", owner)
        .with_only_columns(TrainingAttempt.__table__.c.id)
        .order_by(None)
    )
    attempt = (
        select(TrainingAttempt.id)
        .where(
            TrainingAttempt.id == handoff.c.source_id,
            TrainingAttempt.revision == handoff.c.source_revision,
            TrainingAttempt.id.in_(readable_attempts),
        )
        .exists()
    )
    saved = (
        select(TrainingSavedOutcome.id)
        .where(
            TrainingSavedOutcome.id == handoff.c.source_id,
            TrainingSavedOutcome.user_id == owner,
            TrainingSavedOutcome.revision == handoff.c.source_revision,
        )
        .exists()
    )
    return (
        select(
            handoff.c.id,
            handoff.c.created_at,
            handoff.c.source_kind,
            handoff.c.source_id,
            handoff.c.source_revision,
            handoff.c.expires_at,
            payload.c.body_encrypted,
            payload.c.html_encrypted,
        )
        .select_from(handoff.join(payload, handoff.c.id == payload.c.id))
        .where(
            handoff.c.user_id == owner,
            payload.c.user_id == owner,
            handoff.c.state == "ready",
            handoff.c.expires_at > func.clock_timestamp(),
            or_(
                (handoff.c.source_kind == "attempt") & attempt,
                (handoff.c.source_kind == "saved") & saved,
            ),
        )
        .order_by(handoff.c.created_at, handoff.c.id)
    )
