"""Publish minutes only while their current rendering still equals the indexed candidate."""

import asyncio
import hashlib
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from src.core.i18n import normalize_language
from src.domains.meetings.index_repository import MeetingIndexRepository
from src.domains.meetings.models import Meeting, MeetingIndexState
from src.domains.meetings.render import render_all
from src.domains.meetings.schemas import MeetingReport
from src.domains.rag_spaces.models import RAGDocument, RAGSpace
from src.domains.rag_spaces.publication import DocumentPublication
from src.domains.rag_spaces.source_worker_lease import SourceLeaseLost
from src.domains.users.models import User
from src.infrastructure.async_utils import finish_owned_task
from src.infrastructure.database.session import get_db_context


def _content_digest(path: Path) -> str:
    """Hash the staged bytes with bounded read memory, on the disk worker."""
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


async def _render_current(
    db: AsyncSession, document_id: UUID, user_id: UUID, space_id: UUID
) -> tuple[Meeting, str]:
    """Lock account, parent and source in the same order as the minutes writer."""
    owner = await db.scalar(
        select(User)
        .where(User.id == user_id, User.is_active.is_(True), User.deleted_at.is_(None))
        .with_for_update()
        .execution_options(populate_existing=True)
    )
    parent = await db.scalar(
        select(RAGSpace.id)
        .where(RAGSpace.id == space_id, RAGSpace.user_id == user_id)
        .with_for_update()
    )
    meeting = await db.scalar(
        select(Meeting)
        .where(Meeting.rag_document_id == document_id, Meeting.user_id == user_id)
        .with_for_update()
        .execution_options(populate_existing=True)
    )
    if owner is None or parent is None or meeting is None or not meeting.report_current:
        raise SourceLeaseLost("Minutes publication source is unavailable")
    report = MeetingReport.model_validate(meeting.report_current)
    _, markdown = render_all(meeting, report, language=normalize_language(owner.language))
    return meeting, markdown


@dataclass(frozen=True, slots=True)
class MinutesPublication:
    """Exact candidate identity, including every header and localization input."""

    document_id: UUID
    user_id: UUID
    space_id: UUID
    digest: str
    fallback_text: str | None = None

    async def _current(self, db: AsyncSession) -> Meeting:
        """Refuse a source whose current rendering differs from the captured candidate."""
        meeting, markdown = await _render_current(db, self.document_id, self.user_id, self.space_id)
        if hashlib.sha256(markdown.encode("utf-8")).hexdigest() != self.digest:
            raise SourceLeaseLost("Minutes changed after their candidate was staged")
        return meeting

    async def validate(self, db: AsyncSession) -> None:
        """Refuse obsolete bytes before extraction/paid work and release locks before waiting."""
        await self._current(db)

    async def publish(self, db: AsyncSession) -> None:
        """The source verdict and passages commit together, including after a lost acknowledgement."""
        meeting = await self._current(db)
        await MeetingIndexRepository(db).set_state(
            meeting.id,
            state=MeetingIndexState.INDEXED,
            rag_document_id=self.document_id,
            indexed_at=datetime.now(UTC),
            commit=False,
        )

    async def failed(self) -> None:
        """An old failure neither settles an edited report nor overwrites another worker."""
        async with get_db_context() as db:
            try:
                meeting = await self._current(db)
            except SourceLeaseLost:
                return
            document = await db.scalar(
                select(RAGDocument)
                .where(RAGDocument.id == self.document_id)
                .with_for_update()
                .execution_options(populate_existing=True)
            )
            if (
                document is None
                or document.worker_id is not None
                or meeting.index_state != MeetingIndexState.PENDING
            ):
                return
            await MeetingIndexRepository(db).set_state(
                meeting.id,
                state=MeetingIndexState.ERROR,
                rag_document_id=self.document_id,
                indexed_at=None,
                commit=False,
            )


async def capture_minutes_publication(
    document_id: UUID, user_id: UUID, space_id: UUID, path: Path
) -> DocumentPublication:
    """Capture file content without retaining SQL or detaching a cancelled disk read."""
    fallback_text = None
    try:
        digest = await finish_owned_task(
            asyncio.create_task(asyncio.to_thread(_content_digest, path))
        )
    except FileNotFoundError:
        # The authoritative minutes still exist. Reindex their captured rendering,
        # then hold every paid batch and publication to that same source version.
        async with get_db_context() as db:
            _, fallback_text = await _render_current(db, document_id, user_id, space_id)
        digest = hashlib.sha256(fallback_text.encode("utf-8")).hexdigest()
    return MinutesPublication(document_id, user_id, space_id, digest, fallback_text)
