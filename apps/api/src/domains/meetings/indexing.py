"""The minutes reach the « Réunions » knowledge space (ADR-258).

The space is found by ROLE (``rag_spaces.kind = 'meetings'``), never by name:
the user may rename it freely and it is created in their language the first
time minutes exist. Each meeting owns ONE RAG document. A revision is built
beside its serving original and published with its passages in one transaction;
a refused or interrupted replacement leaves the last complete version serving.

This module never raises into the job: an indexing failure is recorded on the
meeting (``index_state = error``) and the minutes stay READY — the knowledge
space is a projection of the minutes, not their storage.
"""

from __future__ import annotations

import asyncio
from uuid import UUID

import structlog
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from src.core.config import settings
from src.core.constants import MEETINGS_SPACE_KIND
from src.core.i18n import normalize_language
from src.core.i18n_meetings import get_space_description, get_space_name
from src.domains.meetings.index_repository import MeetingIndexRepository
from src.domains.meetings.models import Meeting, MeetingIndexState
from src.domains.meetings.render import minutes_filename_stem, render_all
from src.domains.meetings.repository import MeetingRepository
from src.domains.meetings.schemas import MeetingReport
from src.domains.rag_spaces.drive_ingest import DocumentProcessingArgs, create_pending_document
from src.domains.rag_spaces.file_lifecycle import FileWriteReceipt, close_failed_file
from src.domains.rag_spaces.models import (
    RAGDocumentSourceType,
    RAGSpace,
)
from src.domains.rag_spaces.repository import RAGDocumentRepository, RAGSpaceRepository
from src.domains.users.file_writers import account_file_write
from src.domains.users.repository import UserRepository
from src.infrastructure.async_utils import finish_owned_task, safe_fire_and_forget
from src.infrastructure.database import get_db_context

logger = structlog.get_logger(__name__)

_MARKDOWN_MIME = "text/markdown"
#: Suffix tried when the localized default name is already taken by another space.
_NAME_RETRY_LIMIT = 5


async def ensure_meetings_space(db: AsyncSession, user_id: UUID, language: str) -> RAGSpace:
    """The user's meetings space, created on first use.

    Exempt from the per-user space cap on purpose: the space is a system-managed
    projection the user did not ask for as a quota item. A name clash with a
    space the user created by hand is resolved by suffixing, never by adopting
    the user's space.
    """
    repo = RAGSpaceRepository(db)
    existing = await repo.get_by_kind_for_user(user_id, MEETINGS_SPACE_KIND)
    if existing is not None:
        return existing
    base_name = get_space_name(language)
    description = get_space_description(language)
    for attempt in range(_NAME_RETRY_LIMIT):
        name = base_name if attempt == 0 else f"{base_name} ({attempt + 1})"
        try:
            space = await repo.create(
                {
                    "user_id": user_id,
                    "name": name,
                    "description": description,
                    "is_active": True,
                    "is_system": False,
                    "kind": MEETINGS_SPACE_KIND,
                }
            )
            await db.commit()
        except IntegrityError:
            await db.rollback()
            # Lost a race with a concurrent job: the kind is unique per user.
            existing = await repo.get_by_kind_for_user(user_id, MEETINGS_SPACE_KIND)
            if existing is not None:
                return existing
            continue
        logger.info("meeting_space_created", user_id=str(user_id), space_id=str(space.id))
        return space
    raise RuntimeError("could not create the meetings knowledge space")


async def _stage_document(
    db: AsyncSession, meeting: Meeting, space: RAGSpace, language: str, receipt: FileWriteReceipt
) -> DocumentProcessingArgs:
    """Use the source pipeline's durable candidate and atomic revision publication."""
    report = MeetingReport.model_validate(meeting.report_current)
    _header, markdown = render_all(meeting, report, language=language)
    previous = (
        await RAGDocumentRepository(db).get_by_id(meeting.rag_document_id)
        if meeting.rag_document_id
        else None
    )
    if previous is not None and (
        previous.user_id != meeting.user_id
        or previous.space_id != space.id
        or previous.source_type != RAGDocumentSourceType.MEETING
    ):
        raise ValueError("Meeting projection does not belong to its source")
    return await create_pending_document(
        db,
        space_id=space.id,
        user_id=meeting.user_id,
        content=markdown.encode("utf-8"),
        extension=".md",
        original_name=f"{minutes_filename_stem(meeting, report)}.md",
        content_type=_MARKDOWN_MIME,
        source_fields={"source_type": RAGDocumentSourceType.MEETING},
        replaces=previous,
        commit=False,
        file_receipt=receipt,
    )


async def _owned_index_source(
    db: AsyncSession,
    meeting: Meeting,
    language: str,
) -> tuple[Meeting, RAGSpace] | None:
    """Keep account/meeting fences until document and projection link commit together."""
    owner_id, meeting_id = meeting.user_id, meeting.id
    actor = await UserRepository(db).get_by_id_for_preference_update(owner_id)
    if actor is None or not actor.is_active:
        return None
    space = await ensure_meetings_space(db, owner_id, language)
    # First-use space creation can commit. Reacquire the account fence and
    # reread the meeting before creating a document from any old observation.
    actor = await UserRepository(db).get_by_id_for_preference_update(owner_id)
    if actor is None or not actor.is_active:
        return None
    current = await MeetingRepository(db).get_for_user(meeting_id, owner_id, lock=True)
    if current is None or not current.report_current:
        return None
    return current, space


async def _prepare_minutes(meeting_id: UUID) -> DocumentProcessingArgs | None:
    """Stage the current report and its durable projection link, with no provider wait."""
    async with get_db_context() as db:
        repo = MeetingRepository(db)
        indexes = MeetingIndexRepository(db)
        meeting = await repo.get_by_id(meeting_id)
        if meeting is None or not meeting.report_current:
            return None
        if not settings.rag_spaces_enabled:
            await indexes.set_state(
                meeting_id,
                state=MeetingIndexState.DISABLED,
                rag_document_id=meeting.rag_document_id,
                indexed_at=None,
            )
            return None
        user = await UserRepository(db).get_by_id(meeting.user_id)
        language = normalize_language(getattr(user, "language", None))
        async with account_file_write(db, meeting.user_id):
            receipt = FileWriteReceipt()
            expected_updated_at, previous_document_id = meeting.updated_at, meeting.rag_document_id
            try:
                owned = await _owned_index_source(db, meeting, language)
                if owned is None:
                    return None
                meeting, space = owned
                expected_updated_at = meeting.updated_at
                previous_document_id = meeting.rag_document_id
                kwargs = await _stage_document(db, meeting, space, language, receipt)
                await indexes.set_state(
                    meeting_id,
                    state=MeetingIndexState.PENDING,
                    rag_document_id=kwargs["document_id"],
                    indexed_at=None,
                    commit=False,
                )
                await db.commit()
            except (Exception, asyncio.CancelledError) as exc:
                if receipt.ticket is not None:
                    await finish_owned_task(
                        asyncio.create_task(close_failed_file(db, receipt.ticket))
                    )
                else:
                    await db.rollback()
                if isinstance(exc, asyncio.CancelledError):
                    raise
                logger.warning(
                    "meeting_index_prepare_failed",
                    meeting_id=str(meeting_id),
                    error_type=type(exc).__name__,
                )
                await indexes.set_state(
                    meeting_id,
                    state=MeetingIndexState.ERROR,
                    rag_document_id=previous_document_id,
                    indexed_at=None,
                    expected_updated_at=expected_updated_at,
                )
                return None

    return kwargs


async def index_minutes(meeting_id: UUID) -> bool:
    """Index a complete candidate while keeping the last validated report serving."""
    from src.domains.rag_spaces.processing import process_document

    kwargs = await _prepare_minutes(meeting_id)
    if kwargs is None:
        return False
    # The same processing door owns embeddings, spend, leases and atomic publication.
    ready = await process_document(**kwargs)
    # The source validator settles its exact rendering inside the document
    # transaction. A late launcher must never overwrite a newer source verdict.
    logger.info("meeting_indexed", meeting_id=str(meeting_id), ready=ready)
    return ready


def schedule_reindex(meeting_id: UUID) -> None:
    """Re-project edited minutes into the knowledge space, in the background."""
    safe_fire_and_forget(index_minutes(meeting_id), name=f"meeting_reindex_{meeting_id}")
