"""What an administrator reads of the lived-in accounts (spec 2026-12-22).

One row per declared account, assembled from three readings:

- the account's row and the sessions of ITS day, in one statement — the day's boundary
  is the account's own midnight, taken in its zone by the server;
- what its cycle cost and its own model's share of it: the usage limits' own figures;
- for an account that could run, and only for it, the ceilings' verdict.

Nothing of the notebook, nothing of what was said.
"""

from __future__ import annotations

from datetime import UTC, datetime
from decimal import Decimal
from typing import Any, Final
from uuid import UUID

from sqlalchemy import DateTime, FromClause, Row, Select, func, literal, select
from sqlalchemy.ext.asyncio import AsyncSession

from src.core.constants import RESIDENT_MIND_LLM_TYPE
from src.core.exceptions import ResourceNotFoundError
from src.domains.resident.admin_service import pause_note_of
from src.domains.resident.authority import lived_in_clause
from src.domains.resident.models import Resident, ResidentSession
from src.domains.resident.schemas import ResidentAdminRow
from src.domains.resident.vocabulary import ResidentState
from src.domains.usage_limits.service import CycleSpend, UsageLimitService
from src.domains.users.models import User

#: The account a row names, read as a TABLE under a name of its own (an ORM alias built
#: at import would configure every mapper: ``users/administrators.py``).
_ACCOUNT: Final[FromClause] = User.__table__.alias("listed_account")
_NO_SPEND: Final = CycleSpend(cycle_cost=Decimal("0"), slot_tokens=0, slot_cost=Decimal("0"))


def state_of(*, in_session: bool, lived_in: bool, paused: bool, blocked: bool) -> ResidentState:
    """Where a declared account stands: the first of these that holds.

    Args:
        in_session: A session holds the account's claim.
        lived_in: The account may be lived in (its switch, and the account itself).
        paused: An administrator paused it.
        blocked: A ceiling refuses its next session.

    Returns:
        The state an administrator reads.
    """
    if in_session:
        return ResidentState.IN_SESSION
    if not lived_in:
        return ResidentState.OFF
    if paused:
        return ResidentState.PAUSED
    if blocked:
        return ResidentState.BLOCKED
    return ResidentState.ASLEEP


def _rows_statement(now: datetime, user_id: UUID | None) -> Select[Any]:
    """Every declared account with its address and the sessions of its day, in one statement."""
    instant = literal(now, DateTime(timezone=True))
    # The account's own midnight: PostgreSQL truncates in the zone the account states,
    # whatever the clocks did that day.
    midnight = func.date_trunc("day", instant, _ACCOUNT.c.timezone)
    sessions_today = (
        select(func.count())
        .select_from(ResidentSession)
        .where(
            ResidentSession.user_id == Resident.user_id,
            ResidentSession.started_at >= midnight,
        )
        .scalar_subquery()
    )
    statement = (
        select(
            Resident,
            _ACCOUNT.c.email,
            _ACCOUNT.c.full_name,
            lived_in_clause().label("lived_in"),
            sessions_today.label("sessions_today"),
        )
        .join(_ACCOUNT, _ACCOUNT.c.id == Resident.user_id)
        .order_by(Resident.created_at, Resident.id)
    )
    if user_id is not None:
        statement = statement.where(Resident.user_id == user_id)
    return statement


async def _row(read: Row[Any], spend: CycleSpend) -> ResidentAdminRow:
    resident: Resident = read[0]
    in_session = resident.claim_token is not None
    paused = resident.paused_at is not None
    could_run = bool(read.lived_in) and not in_session and not paused
    # The verdict is asked only where it decides the state: one read per such account.
    blocked = (
        could_run and not (await UsageLimitService.check_user_allowed(resident.user_id)).allowed
    )
    return ResidentAdminRow(
        user_id=resident.user_id,
        email=read.email,
        full_name=read.full_name,
        enabled=resident.enabled,
        state=state_of(
            in_session=in_session, lived_in=bool(read.lived_in), paused=paused, blocked=blocked
        ),
        paused_at=resident.paused_at,
        pause_note=pause_note_of(resident),
        next_wake_at=resident.next_wake_at,
        wake_trigger=resident.wake_trigger,
        sessions_today=read.sessions_today,
        last_ending=resident.last_ending,
        last_ended_at=resident.last_ended_at,
        cycle_cost_eur=spend.cycle_cost,
        own_model_cost_eur=spend.slot_cost,
    )


async def _rows(db: AsyncSession, now: datetime, user_id: UUID | None) -> list[ResidentAdminRow]:
    read = (await db.execute(_rows_statement(now, user_id))).all()
    spend = await UsageLimitService(db).cycle_spend(
        [row[0].user_id for row in read], slot=RESIDENT_MIND_LLM_TYPE
    )
    return [await _row(row, spend.get(row[0].user_id, _NO_SPEND)) for row in read]


async def resident_admin_rows(
    db: AsyncSession, *, now: datetime | None = None
) -> list[ResidentAdminRow]:
    """Every account declared lived in, in the order it was declared.

    Args:
        db: The caller's session.
        now: The present instant; the clock's when none is given.

    Returns:
        One row per declared account, switched on or off.
    """
    return await _rows(db, now or datetime.now(UTC), None)


async def resident_admin_row(
    db: AsyncSession, user_id: UUID, *, now: datetime | None = None
) -> ResidentAdminRow:
    """One declared account, as the list reads it.

    Args:
        db: The caller's session.
        user_id: The account.
        now: The present instant; the clock's when none is given.

    Returns:
        Its row.

    Raises:
        ResourceNotFoundError: The account was never declared lived in.
    """
    rows = await _rows(db, now or datetime.now(UTC), user_id)
    if not rows:
        raise ResourceNotFoundError("resident", resource_id=user_id)
    return rows[0]
