"""The account's verified e-mail address, read through one door.

It is the only address LIA writes to on its own (an e-mail from its own mailbox, spec
2026-12-23), and the only one a message is judged against as « the person's ». It is
read from the database at every act — never kept from an earlier read, never taken from
a message — so an address the person changed is followed at once, and one they have not
verified yet is nobody's.
"""

from __future__ import annotations

from uuid import UUID

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from src.domains.users.models import User

__all__ = ["verified_address_of"]


async def verified_address_of(db: AsyncSession, user_id: UUID) -> str | None:
    """The account's verified e-mail address.

    Args:
        db: The caller's session.
        user_id: The account.

    Returns:
        The address, or None when the account is unknown, unverified, switched off,
        being deleted or deleted.
    """
    # An account being deleted is inactive by the table's own constraint
    # (``ck_users_deletion_inactive``); a deleted one keeps its row, and is named apart.
    address: str | None = await db.scalar(
        select(User.email).where(
            User.id == user_id,
            User.is_verified.is_(True),
            User.is_active.is_(True),
            User.deleted_at.is_(None),
        )
    )
    return address
