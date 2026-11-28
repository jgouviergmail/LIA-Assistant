"""Explicit portable fields; operational receipts and expired private work never export."""

from uuid import UUID

from sqlalchemy import Select, and_, func, or_, select

from src.domains.focus.attempt_models import FocusAttempt, FocusExecution
from src.domains.focus.models import FocusInterval, FocusOutcome
from src.domains.focus.shared_models import FocusMembership
from src.domains.workboard.board_queries import visible_predicate
from src.domains.workboard.models import WorkboardTicket

FOCUS_EXPORT_TABLES = frozenset(
    {"focus_intervals", "focus_outcomes", "focus_memberships", "focus_attempts"}
)


def focus_export_query(table_name: str, owner: UUID) -> Select[tuple[object, ...]]:
    """Select personal facts only, under the current SQL lifetime predicate."""
    if table_name == "focus_attempts":
        table = FocusAttempt.__table__
        return (
            select(
                table.c.id,
                table.c.created_at,
                table.c.purpose,
                table.c.input_encrypted,
                table.c.result_encrypted,
                table.c.expires_at,
            )
            .join(FocusExecution, FocusExecution.id == table.c.id)
            .where(
                table.c.user_id == owner,
                table.c.expires_at > func.clock_timestamp(),
                FocusExecution.revoked_at.is_(None),
                table.c.input_encrypted.is_not(None),
                or_(
                    table.c.source_kind == "none",
                    and_(
                        table.c.source_kind == "ticket",
                        select(WorkboardTicket.id)
                        .where(
                            WorkboardTicket.id == table.c.source_ticket_id, visible_predicate(owner)
                        )
                        .exists(),
                    ),
                ),
            )
            .order_by(table.c.created_at, table.c.id)
        )
    if table_name == "focus_memberships":
        table = FocusMembership.__table__
        return (
            select(
                table.c.id,
                table.c.created_at,
                table.c.state,
                table.c.organizer,
                table.c.future_admissions,
                table.c.consent_at,
                table.c.expires_at,
            )
            .where(table.c.user_id == owner, table.c.expires_at > func.clock_timestamp())
            .order_by(table.c.created_at, table.c.id)
        )
    if table_name == "focus_intervals":
        table = FocusInterval.__table__
        return (
            select(
                table.c.id,
                table.c.created_at,
                table.c.phase,
                table.c.reason,
                table.c.duration_seconds,
                table.c.started_at,
                table.c.deadline_at,
                table.c.paused_at,
                table.c.ended_at,
                table.c.expires_at,
                table.c.content_encrypted,
            )
            .where(
                table.c.user_id == owner,
                table.c.expires_at > func.clock_timestamp(),
                table.c.deleted_at.is_(None),
                table.c.content_encrypted.is_not(None),
            )
            .order_by(table.c.created_at, table.c.id)
        )
    table = FocusOutcome.__table__
    return (
        select(table.c.id, table.c.created_at, table.c.content_encrypted, table.c.coach_encrypted)
        .where(table.c.user_id == owner)
        .order_by(table.c.created_at, table.c.id)
    )
