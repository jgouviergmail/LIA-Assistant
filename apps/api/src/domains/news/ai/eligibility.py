"""Current authority for stored AI evidence; a read never consults a model."""

from uuid import UUID

from sqlalchemy.ext.asyncio import AsyncSession

from src.core.exceptions import BaseAPIException
from src.domains.news.ai.schemas import NewsAssistSnapshot
from src.domains.news.ai.subjects import read_subjects
from src.domains.news.content_authority import require_current_content
from src.domains.news.errors import NewsError, refuse
from src.domains.news.models import NewsPreferences


async def require_assist_evidence(
    db: AsyncSession, owner: UUID, snapshot: NewsAssistSnapshot, *, automatic: bool
) -> None:
    """Check every immutable reference and the current automatic preference snapshot."""
    for article in snapshot.evidence.documents:
        await require_current_content(
            db,
            owner,
            article.ref,
            language=snapshot.evidence.language,
            automatic=automatic,
        )
    if automatic:
        preferences = await db.get(NewsPreferences, owner, populate_existing=True)
        if preferences is None or preferences.version != snapshot.preferences_version:
            refuse(NewsError.CONFLICT, 409)
    if snapshot.topics_version is not None:
        subjects, version = await read_subjects(db, owner, snapshot.evidence)
        if version != snapshot.topics_version or subjects != snapshot.subjects:
            refuse(NewsError.CONFLICT, 409)


async def assist_evidence_is_current(
    db: AsyncSession, owner: UUID, snapshot: NewsAssistSnapshot, *, automatic: bool
) -> bool:
    """Only a known authority refusal is stale; infrastructure failures must remain failures.

    Stale is an answer, not a refused request: a refusal caught here is never answered, so
    it logs nothing above DEBUG (ADR-023 amendment 2026-12-13).
    """
    try:
        await require_assist_evidence(db, owner, snapshot, automatic=automatic)
    except BaseAPIException as error:
        if error.status_code not in (403, 404, 409):
            raise
        return False
    return True
