"""Minutes whose projected original was lost are written again (ADR-395).

A meeting's knowledge-space document is a RENDERING of its current minutes
(ADR-258): ``index_minutes`` stages a complete rendering beside the old file
and re-embeds it. Publication revalidates the current report and replaces the
file and passages atomically, keeping the document's identity.

Installed into ``rag_spaces.original_restoration`` at boot, which cannot import
this domain (``meetings`` imports ``rag_spaces``).
"""

from __future__ import annotations

from uuid import UUID

from sqlalchemy import select

from src.domains.meetings.indexing import index_minutes
from src.domains.meetings.models import Meeting
from src.infrastructure.database.session import get_db_context


async def restore_minutes_original(document_id: UUID) -> bool:
    """Write the minutes back into the document whose original was lost.

    Args:
        document_id: The projection whose stored file is gone.

    Returns:
        True when the document is ready again; False when no meeting points at
        it any more, or the indexing did not complete (the meeting's index
        state says why).
    """
    async with get_db_context() as db:
        meeting_id = await db.scalar(
            select(Meeting.id).where(Meeting.rag_document_id == document_id)
        )
    if meeting_id is None:
        return False
    return await index_minutes(meeting_id)
