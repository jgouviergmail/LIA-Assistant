"""Frozen content and persistent receipts shared by every writing destination."""

import asyncio
import hmac
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Literal, Self
from uuid import UUID, uuid4

from pydantic import BaseModel, Field, model_validator
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from src.core.config import settings
from src.core.constants import WRITING_EXPORT_LEASE_SECONDS
from src.domains.rag_spaces.models import RAGDocument
from src.domains.writing.errors import refuse
from src.domains.writing.models import WritingExport
from src.domains.writing.schemas import Command, DocumentView, RevisionNumber
from src.domains.writing.service import WritingService, command_fingerprint
from src.domains.writing.text_files import file_name, plain_export
from src.domains.writing.word_files import render_word
from src.domains.writing.word_source import NativeWordSource

Destination = Literal["knowledge", "drive"]
ExportState = Literal["running", "saved", "failed", "unknown"]
_CONTENT_TYPES = {
    "txt": "text/plain",
    "md": "text/markdown",
    "docx": "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
}


class ExportCommand(Command):
    """The person's explicit choice of a version and destination for a copy."""

    revision: RevisionNumber = Field(description="Saved revision to copy")
    destination: Destination = Field(description="Destination selected by the person")
    space_id: UUID | None = Field(default=None, description="Selected owned space")
    folder_id: str | None = Field(default=None, max_length=256, description="Selected drive folder")
    drive_binding: str | None = Field(
        default=None,
        min_length=64,
        max_length=64,
        description="Binding of the visible active drive",
    )

    @model_validator(mode="after")
    def ensure_destination(self) -> Self:
        if self.destination == "knowledge" and (
            self.space_id is None or self.folder_id is not None or self.drive_binding is not None
        ):
            raise ValueError("Knowledge copies require just a space identity")
        if self.destination == "drive" and (
            self.drive_binding is None or self.space_id is not None
        ):
            raise ValueError("Drive copies require the drive binding")
        return self


class ExportReceipt(BaseModel):
    """The definitive outcome, including separate knowledge indexing progress."""

    id: UUID = Field(description="Export identity")
    revision: int = Field(description="Version supplied to the destination")
    destination: Destination = Field(description="Type of destination")
    state: ExportState = Field(description="Publication state")
    remote_id: str | None = Field(description="Provider or knowledge document identifier")
    indexing: str | None = Field(default=None, description="Actual knowledge indexing state")


@dataclass(frozen=True)
class ExportTicket:
    """Bound version, source package and one caller authorized to perform the copy."""

    id: UUID
    owner: UUID
    document: UUID
    command: ExportCommand
    snapshot: DocumentView
    original: bytes | NativeWordSource | None


@dataclass(frozen=True)
class WritingFile:
    """Export payload derived from the exact version of a document."""

    name: str
    content: bytes
    mime_type: str


async def render_file(
    snapshot: DocumentView, original: bytes | NativeWordSource | None
) -> WritingFile:
    """Build a downloadable snapshot outside any database transaction."""
    format = snapshot.document.format
    if format == "docx":
        if original is None:
            refuse("writing_original_not_found", 404)
        data = await asyncio.to_thread(
            render_word,
            original,
            snapshot.word_blocks,
            projection_version=snapshot.word_projection_version,
        )
    else:
        if isinstance(original, NativeWordSource):
            refuse("writing_word_scope_conflict")
        data = await asyncio.to_thread(plain_export, snapshot.text, original)
    return WritingFile(
        f"{file_name(snapshot.document.title) or snapshot.document.id}.{format}",
        data,
        _CONTENT_TYPES[format],
    )


class WritingExports:
    """Claim an outgoing copy before any provider effect and read it by owner."""

    def __init__(self, db: AsyncSession) -> None:
        self.db = db
        self.documents = WritingService(db)

    async def _receipt(self, job: WritingExport) -> ExportReceipt:
        indexing = None
        if job.state == "saved" and job.destination == "knowledge" and job.remote_id is not None:
            indexing = (
                await self.db.scalar(
                    select(RAGDocument.status).where(
                        RAGDocument.id == UUID(job.remote_id),
                        RAGDocument.user_id == job.user_id,
                    )
                )
                or "removed"
            )
        state = (
            "unknown"
            if job.state == "running" and job.deadline_at <= datetime.now(UTC)
            else job.state
        )
        return ExportReceipt.model_validate(
            {
                "id": job.id,
                "revision": job.revision,
                "destination": job.destination,
                "state": state,
                "remote_id": job.remote_id,
                "indexing": indexing,
            }
        )

    async def claim(
        self, owner: UUID, document: UUID, command: ExportCommand
    ) -> tuple[ExportReceipt, ExportTicket | None]:
        """Freeze the authorized version and assign a durable destination identity."""
        await self.documents.lock_writer(owner)
        await self.documents.repository.owned(owner, document)
        digest = command_fingerprint(command, document)
        known = await self.db.scalar(
            select(WritingExport).where(
                WritingExport.user_id == owner, WritingExport.command_id == command.command_id
            )
        )
        if known is not None:
            if not hmac.compare_digest(known.fingerprint, digest):
                refuse("writing_command_reused")
            return await self._receipt(known), None
        count = await self.db.scalar(select(func.count()).where(WritingExport.user_id == owner))
        if settings.writing_max_exports and (count or 0) >= settings.writing_max_exports:
            refuse("writing_export_quota", 429)
        snapshot = await self.documents.read(owner, document, command.revision)
        if snapshot.document.format == "docx" and snapshot.has_native_revisions is not False:
            refuse("writing_word_review_pending")
        original = (
            await self.documents.native_source(owner, snapshot)
            if snapshot.document.format == "docx"
            else await self.documents.original(owner, document)
        )
        now = datetime.now(UTC)
        job = WritingExport(
            id=uuid4(),
            user_id=owner,
            document_id=document,
            revision=command.revision,
            command_id=command.command_id,
            fingerprint=digest,
            destination=command.destination,
            state="running",
            deadline_at=now + timedelta(seconds=WRITING_EXPORT_LEASE_SECONDS),
        )
        self.db.add(job)
        await self.db.flush()
        return await self._receipt(job), ExportTicket(
            job.id, owner, document, command, snapshot, original
        )

    async def read(self, owner: UUID, document: UUID, receipt_id: UUID) -> ExportReceipt:
        """Report persisted delivery or the independently observed knowledge status."""
        await self.documents.repository.owned(owner, document)
        row = await self.db.scalar(
            select(WritingExport).where(
                WritingExport.id == receipt_id,
                WritingExport.user_id == owner,
                WritingExport.document_id == document,
            )
        )
        if row is None:
            refuse("writing_export_not_found", 404)
        return await self._receipt(row)

    async def recent(self, owner: UUID, document: UUID) -> list[ExportReceipt]:
        """Recover the latest delivery after a lost acknowledgement or reload."""
        await self.documents.repository.owned(owner, document)
        rows = await self.db.scalars(
            select(WritingExport)
            .where(
                WritingExport.user_id == owner,
                WritingExport.document_id == document,
            )
            .order_by(WritingExport.created_at.desc(), WritingExport.id.desc())
            .limit(1)
        )
        return [await self._receipt(row) for row in rows]

    async def settle(
        self, ticket: ExportTicket, state: ExportState, remote_id: str | None = None
    ) -> ExportReceipt:
        """Close the claim on an explicit outcome. A replay never dispatches again."""
        row = await self.db.scalar(
            select(WritingExport)
            .where(
                WritingExport.id == ticket.id,
                WritingExport.user_id == ticket.owner,
            )
            .with_for_update()
        )
        if row is None:
            refuse("writing_export_not_found", 404)
        if row.state == "running":
            row.state, row.remote_id = state, remote_id
        return await self._receipt(row)
