"""Immutable closure and one validity predicate for every inherited-text reader."""

from datetime import datetime
from uuid import UUID

from sqlalchemy import ColumnElement, Select, SQLColumnExpression, func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from src.core.constants import TRAINING_LINEAGE_MAX_DEPTH
from src.domains.training.errors import refuse
from src.domains.training.models import TrainingAttempt, TrainingLineage, TrainingPayload


def lineage_valid(attempt_id: SQLColumnExpression[UUID], owner: UUID) -> ColumnElement[bool]:
    """Fail closed when any ancestor disappeared, expired or lost its payload."""
    lineage = TrainingLineage.__table__.alias("dependency")
    ancestor = TrainingAttempt.__table__.alias("ancestor")
    payload = TrainingPayload.__table__.alias("ancestor_payload")
    return (
        ~select(lineage.c.id)
        .select_from(
            lineage.outerjoin(
                ancestor, (lineage.c.ancestor_id == ancestor.c.id) & (ancestor.c.user_id == owner)
            ).outerjoin(payload, (payload.c.id == ancestor.c.id) & (payload.c.user_id == owner))
        )
        .where(
            lineage.c.descendant_id == attempt_id,
            lineage.c.user_id == owner,
            or_(
                ancestor.c.id.is_(None),
                payload.c.id.is_(None),
                ancestor.c.expires_at <= func.clock_timestamp(),
            ),
        )
        .exists()
    )


def dependents(predicate: ColumnElement[bool]) -> Select[tuple[UUID]]:
    """Expand the selected roots through immutable reverse dependencies in one statement."""
    roots = select(TrainingAttempt.id).where(predicate).cte("withdrawn_training_roots")
    return select(TrainingAttempt.id).where(
        or_(
            TrainingAttempt.id.in_(select(roots.c.id)),
            TrainingAttempt.id.in_(
                select(TrainingLineage.descendant_id).where(
                    TrainingLineage.ancestor_id.in_(select(roots.c.id))
                )
            ),
        )
    )


async def inherit(db: AsyncSession, owner: UUID, parent: UUID, child: UUID, now: datetime) -> None:
    """Copy the complete bounded closure; an ancestor id has deliberately no nullable FK."""
    ancestors = set(
        (
            await db.scalars(
                select(TrainingLineage.ancestor_id).where(
                    TrainingLineage.descendant_id == parent,
                    TrainingLineage.user_id == owner,
                )
            )
        ).all()
    ) | {parent}
    if len(ancestors) > TRAINING_LINEAGE_MAX_DEPTH:
        refuse("training_lineage_limit")
    db.add_all(
        [
            TrainingLineage(
                user_id=owner,
                descendant_id=child,
                ancestor_id=ancestor,
                created_at=now,
                updated_at=now,
            )
            for ancestor in sorted(ancestors)
        ]
    )
