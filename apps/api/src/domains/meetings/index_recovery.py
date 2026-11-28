"""Re-drive committed minutes revisions whose indexing launcher stopped or lost a race."""

from src.core.config import settings
from src.domains.meetings.index_repository import MeetingIndexRepository
from src.domains.meetings.indexing import index_minutes
from src.infrastructure.database.session import get_db_context


async def recover_pending_indexes(*, limit: int, grace_seconds: int) -> None:
    """Read a bounded queue; the shared document claim admits each actual worker.

    The scan grants no ownership. Publication rechecks the current source and
    live document token, so another launcher or a later edit can supersede it.
    Provider failures settle ERROR and are not retried by this sweep.
    """
    if not settings.rag_spaces_enabled:
        return
    async with get_db_context() as db:
        identities = await MeetingIndexRepository(db).pending(
            limit=limit, grace_seconds=grace_seconds
        )
    for meeting_id in identities:
        await index_minutes(meeting_id)
