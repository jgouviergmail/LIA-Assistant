"""Whether an account is lived in by a model: the one door (spec 2026-12-22).

An account is lived in when its row says so AND the account is active, not deleted and
not an administrator. Nothing is cached and nothing is copied: the answer is read from
``residents`` and ``users`` by the statement that needs it, so an account promoted,
deactivated or deleted since stops being lived in at its next read.
"""

from __future__ import annotations

from collections.abc import Collection
from typing import Final
from uuid import UUID

from sqlalchemy import ColumnElement, FromClause, and_, select
from sqlalchemy.ext.asyncio import AsyncSession

from src.domains.resident.models import Resident
from src.domains.users.models import User

#: The accounts' table read as a TABLE, under a name of its own: an ORM alias built at
#: import would configure every mapper (``users/administrators.py`` paid for it), and the
#: clause sits in statements that may read ``users`` themselves.
_ACCOUNT: Final[FromClause] = User.__table__.alias("lived_in_account")


def lived_in_clause() -> ColumnElement[bool]:
    """What makes a row of ``residents`` a lived-in account, for the caller's statement.

    Returns:
        The row's switch AND an ``EXISTS`` on its account — active, not deleted, not an
        administrator — correlated on ``residents.user_id``.
    """
    account_may_be_lived_in = (
        select(_ACCOUNT.c.id)
        .where(
            _ACCOUNT.c.id == Resident.user_id,
            _ACCOUNT.c.is_active.is_(True),
            _ACCOUNT.c.deleted_at.is_(None),
            _ACCOUNT.c.is_superuser.is_(False),
        )
        .correlate(Resident.__table__)
        .exists()
    )
    # The switch is written bare, as the partial index of the sweep spells it.
    return and_(Resident.enabled, account_may_be_lived_in)


async def lived_in_among(db: AsyncSession, user_ids: Collection[UUID]) -> set[UUID]:
    """Which of these accounts a model lives in right now, read in one statement.

    Args:
        db: The caller's session.
        user_ids: The accounts; naming none asks nothing.

    Returns:
        Those whose row is switched on, whose account is active, not deleted and not an
        administrator.
    """
    if not user_ids:
        return set()
    found = await db.scalars(
        select(Resident.user_id).where(Resident.user_id.in_(user_ids), lived_in_clause())
    )
    return set(found)


async def lived_in(db: AsyncSession, user_id: UUID) -> bool:
    """Whether an account is lived in by a model right now.

    Args:
        db: The caller's session.
        user_id: The account.

    Returns:
        What :func:`lived_in_among` answers for this account alone.
    """
    return user_id in await lived_in_among(db, (user_id,))
