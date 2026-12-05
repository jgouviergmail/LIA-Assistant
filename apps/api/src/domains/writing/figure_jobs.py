"""Admit, publish and read one figure job: the assists' own table, quotas and locks.

A figure is a job of the writing workspace like any assist: one awaited request per account,
the day's requests and reserved euros, the instance's concurrent calls. What differs is what
it produces — a generated file of the account, named on the job once it is ready — and what
it needs of the document: only that it is the person's own Word document. The caret the
picture goes to is the editor's, never the server's.
"""

import hmac
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from uuid import UUID, uuid4

from sqlalchemy import select

from src.core.constants import (
    WRITING_ASSIST_ADMISSION_SCOPE,
    WRITING_ASSIST_LEASE_GRACE_SECONDS,
    WRITING_FIGURE_KINDS,
)
from src.domains.attachments.models import Attachment, AttachmentStatus
from src.domains.attachments.origin import is_generated
from src.domains.writing.assist_jobs import WritingJobs
from src.domains.writing.errors import refuse
from src.domains.writing.figure_schemas import FigureCommand, FigureFile, FigureReceipt
from src.domains.writing.models import WritingAssistJob
from src.domains.writing.service import command_fingerprint
from src.infrastructure.database.owner_lock import INSTANCE_OWNER, hold_owner_lock


@dataclass(frozen=True)
class FigureDispatch:
    """Immutable context and authority acquired before anything is generated."""

    owner: UUID
    document: UUID
    job: UUID
    started_at: datetime
    command: FigureCommand


def _live(file: Attachment, owner: UUID, now: datetime) -> bool:
    """Whether a figure's file is still the owner's to read: generated, ready, kept or in time."""
    return (
        file.user_id == owner
        and is_generated(file.origin)
        and file.status == AttachmentStatus.READY
        and (file.expires_at is None or file.expires_at > now)
    )


def figure_receipt(job: WritingAssistJob, file: Attachment | None, now: datetime) -> FigureReceipt:
    """Project a figure job, its picture named only while the file is still kept.

    Args:
        job: The figure job.
        file: The generated file the job names, when it still exists.
        now: The reading instant.

    Returns:
        The receipt; a running job past its deadline reads ``unknown``.
    """
    expired = job.state == "running" and job.deadline_at <= now
    figure = (
        FigureFile(
            attachment_id=file.id,
            mime_type=file.mime_type,
            alt=file.title or "",
        )
        if job.state == "ready" and file is not None and _live(file, job.user_id, now)
        else None
    )
    return FigureReceipt.model_validate(
        {
            "id": job.id,
            "kind": job.kind,
            "state": "unknown" if expired else job.state,
            "figure": figure,
            "error_code": "writing_assist_unknown" if expired else job.error_code,
        }
    )


class FigureJobs(WritingJobs):
    """The figure jobs of the assists' table: same admission, another product."""

    async def _receipt(self, job: WritingAssistJob, now: datetime) -> FigureReceipt:
        file = (
            await self.db.get(Attachment, job.figure_attachment_id)
            if job.figure_attachment_id is not None
            else None
        )
        return figure_receipt(job, file, now)

    async def admit_figure(
        self,
        owner: UUID,
        document: UUID,
        command: FigureCommand,
        *,
        cost_micros: int,
        timeout: float,
    ) -> tuple[FigureReceipt, FigureDispatch | None]:
        """Reserve a conservative upper cost and return exactly one dispatch ticket.

        Args:
            owner: The account asking.
            document: The Word document the figure is for.
            command: What is asked.
            cost_micros: Conservative upper cost, in millionths of a euro.
            timeout: The generation's wall clock, in seconds.

        Returns:
            The receipt, and the ticket of a NEW request (none for a replayed command).

        Raises:
            BaseAPIException: 404 for a document that is not the owner's, 409
                ``writing_figure_format`` for a document that is not Word,
                ``writing_document_archived`` for an archived one,
                ``writing_command_reused`` for a command id that named another request,
                429 for a quota.
        """
        await hold_owner_lock(self.db, WRITING_ASSIST_ADMISSION_SCOPE, INSTANCE_OWNER)
        await self.documents.lock_writer(owner)
        row = await self.documents.repository.owned(owner, document)
        digest = command_fingerprint(command, document)
        known = await self.db.scalar(
            select(WritingAssistJob).where(
                WritingAssistJob.user_id == owner, WritingAssistJob.command_id == command.command_id
            )
        )
        now = datetime.now(UTC)
        if known is not None:
            same = hmac.compare_digest(known.fingerprint, digest)
            if not same or known.kind not in WRITING_FIGURE_KINDS:
                refuse("writing_command_reused")
            return await self._receipt(known, now), None
        if row.format != "docx":
            # Only a Word document holds a picture: text and Markdown carry none.
            refuse("writing_figure_format")
        if row.archived_at is not None:
            refuse("writing_document_archived")
        await self._quota(owner, now, cost_micros)
        job = WritingAssistJob(
            id=uuid4(),
            user_id=owner,
            document_id=document,
            command_id=command.command_id,
            fingerprint=digest,
            state="running",
            kind=command.kind,
            cost_micros=cost_micros,
            deadline_at=now + timedelta(seconds=timeout + WRITING_ASSIST_LEASE_GRACE_SECONDS),
        )
        self.db.add(job)
        await self.db.flush()
        return figure_receipt(job, None, now), FigureDispatch(owner, document, job.id, now, command)

    async def read_figure(self, owner: UUID, document: UUID, job: UUID) -> FigureReceipt:
        """Read one figure after a reconnect or a lost acknowledgement.

        Raises:
            BaseAPIException: 404 when the job is not a figure of the owner's document.
        """
        row = await self._owned(owner, document, job, kinds=WRITING_FIGURE_KINDS)
        return await self._receipt(row, datetime.now(UTC))

    async def running(self, dispatch: FigureDispatch) -> bool:
        """Whether the job may still publish: nothing is generated for a request that lost it."""
        row = await self.db.scalar(
            select(WritingAssistJob).where(
                WritingAssistJob.id == dispatch.job, WritingAssistJob.user_id == dispatch.owner
            )
        )
        return row is not None and row.state == "running" and row.deadline_at > datetime.now(UTC)

    async def publish_figure(self, dispatch: FigureDispatch, attachment: UUID) -> bool:
        """Name the figure's picture on its job, only while the job still has authority.

        Args:
            dispatch: The admitted request.
            attachment: The generated file holding the picture.

        Returns:
            False when the job lost its authority meanwhile: the picture stays among the
            person's generated files, and the receipt says the request did not finish.
        """
        row = await self.db.scalar(
            select(WritingAssistJob)
            .where(WritingAssistJob.id == dispatch.job, WritingAssistJob.user_id == dispatch.owner)
            .with_for_update()
        )
        now = datetime.now(UTC)
        if row is None or row.state != "running" or row.deadline_at <= now:
            return False
        row.figure_attachment_id = attachment
        row.state = "ready"
        row.finished_at = now
        return True


__all__ = ["FigureDispatch", "FigureJobs", "figure_receipt"]
