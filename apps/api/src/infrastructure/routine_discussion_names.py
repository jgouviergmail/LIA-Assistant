"""A deleted discussion's last name, kept by the routines that run in it.

ADR-378 amendment 2026-12-18. A deletion erases the discussion's own title — the
person's words leave with its messages — yet a routine running there recreates
it at its next run, under its LAST name. That name is written to those routines
in the deletion's own transaction, before the title is erased: exact even when
the discussion was renamed after the routine named it, where a copy taken when
the routine was saved would bring back a name the person had replaced.

A composition module, like ``discussion_invalidation``: it writes the routines'
table through the shared metadata, so the conversations domain never imports the
routines (``scheduled_actions`` already imports ``conversations``).
"""

from uuid import UUID

from sqlalchemy import update
from sqlalchemy.ext.asyncio import AsyncSession

from src.infrastructure.database.models import Base


async def keep_last_name_for_routines(
    db: AsyncSession, owner: UUID, conversation_id: UUID, title: str
) -> None:
    """Record a discussion's last name on the routines of its account that run in it.

    Args:
        db: The deletion's session, committed by the caller with the deletion.
        owner: The discussion's account: no other account's row is ever written.
        conversation_id: The discussion being deleted.
        title: Its name at the moment it is deleted.
    """
    routines = Base.metadata.tables["scheduled_actions"]
    await db.execute(
        update(routines)
        .where(
            routines.c.user_id == owner,
            routines.c.target_conversation_id == conversation_id,
        )
        .values(target_conversation_title=title)
    )
