"""Who administers the instance, read at the moment it matters.

« An administrator » is a role an account holds NOW: a superuser whose account
is active and not deleted. It has ONE spelling, here, for the readers that
decide on it inside a statement of their own — the Workboard's sight of the
tickets the administration holds, the recipients of what is filed there
(ADR-276 amendment 2026-12-24).

Nothing here is cached and nothing is copied onto another row: the role is read
from ``users`` by the statement that needs it, so an account that loses it
stops reading at its next query, with no task to run and nothing to catch up.
"""

from __future__ import annotations

from collections.abc import Collection
from typing import Final
from uuid import UUID

from sqlalchemy import ColumnElement, FromClause, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from src.domains.users.models import User

#: The accounts' table, read as a TABLE. An ORM alias built here would
#: configure every mapper when this module is imported — before the models a
#: relationship of ``User`` names are loaded, in a process that imports this
#: one early (the lifespan modules do): the import itself then fails.
_USERS: Final[FromClause] = User.__table__
#: The account read by :func:`is_active_administrator`, under a name of its own:
#: the clause is embedded in statements that may read ``users`` themselves, and
#: it must never be correlated with their rows.
_ADMINISTRATOR: Final[FromClause] = _USERS.alias("administrator")


def _administers(accounts: FromClause) -> tuple[ColumnElement[bool], ...]:
    """What makes an account an administrator of the instance right now.

    Args:
        accounts: The accounts' table, or an alias of it.

    Returns:
        The three conditions, for the caller's ``where``.
    """
    return (
        accounts.c.is_superuser.is_(True),
        accounts.c.is_active.is_(True),
        accounts.c.deleted_at.is_(None),
    )


def is_active_administrator(user_id: UUID) -> ColumnElement[bool]:
    """Whether an account administers the instance, as a clause of the caller's statement.

    An uncorrelated ``EXISTS``: PostgreSQL evaluates it once per statement, and
    the answer is the role as it stands when the statement runs.

    Args:
        user_id: The account.

    Returns:
        The predicate.
    """
    return (
        select(_ADMINISTRATOR.c.id)
        .where(_ADMINISTRATOR.c.id == user_id, *_administers(_ADMINISTRATOR))
        .correlate(None)
        .exists()
    )


async def active_administrator_ids(db: AsyncSession) -> list[UUID]:
    """Every account that administers the instance right now.

    Args:
        db: The caller's session.

    Returns:
        Their ids, in a stable order; empty on an instance nobody administers.
    """
    rows = await db.execute(select(_USERS.c.id).where(*_administers(_USERS)).order_by(_USERS.c.id))
    return list(rows.scalars().all())


async def administers(db: AsyncSession, user_id: UUID) -> bool:
    """Whether an account administers the instance right now.

    Args:
        db: The caller's session.
        user_id: The account.

    Returns:
        True for an active administrator.
    """
    return bool(await db.scalar(select(is_active_administrator(user_id))))


async def names_for_administrator(
    db: AsyncSession, reader_id: UUID, user_ids: Collection[UUID]
) -> dict[UUID, str]:
    """Name some accounts to a reader who administers the instance, and to nobody else.

    The authority is in the statement: a reader who is not an administrator when
    it runs gets no name, whatever ids they send. An account with no name is
    named by its address — administrators read both on the accounts' screen.

    Args:
        db: The caller's session.
        reader_id: Who asks.
        user_ids: The accounts to name.

    Returns:
        One entry per account found; empty for any other reader.
    """
    if not user_ids:
        return {}
    name = func.coalesce(func.nullif(func.btrim(User.full_name), ""), User.email)
    rows = await db.execute(
        select(User.id, name).where(User.id.in_(user_ids), is_active_administrator(reader_id))
    )
    return {account_id: str(shown) for account_id, shown in rows.all()}


__all__ = [
    "active_administrator_ids",
    "administers",
    "is_active_administrator",
    "names_for_administrator",
]
