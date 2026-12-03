"""A file of the person's drive, attached to a chat message (owner request 2026-12-03).

The composer's « + » offers the Tools' files beside the knowledge spaces' documents. The file is
read through the Tools' own download (``files_service.download_file``: one transfer at a time,
the published ceiling, a Google document as its first export) and enters the chat through the
upload's own door (``AttachmentService.upload``): its type decided by what it IS, the upload's
bounds, its text extracted and its pages of pictures read — as if the person had sent it from
their device. It is a COPY for the turn (ADR-279): a conversation reset removes it, the drive is
never touched. No session is held while the drive answers (ADR-304): the discussion the copy
joins is resolved once the bytes are here. The person's own act (ADR-369): no model runs, no
register row is filed.
"""

from __future__ import annotations

from io import BytesIO
from uuid import UUID

from fastapi import UploadFile
from pydantic import Field
from starlette.datastructures import Headers

from src.core.conversation_selection import ConversationSelection
from src.domains.attachments.schemas import AttachmentUploadResponse
from src.domains.attachments.service import AttachmentService
from src.domains.users.conversation_authority import resolve_conversation_source
from src.domains.workbench import files_service
from src.domains.workbench.ids import ProviderId
from src.domains.workbench.schemas.files import DownloadQuery
from src.infrastructure.database.session import get_db_context


class DriveChatAttachment(ConversationSelection):
    """A file of the person's drive, to attach to the discussion the composer writes in."""

    file_id: ProviderId = Field(description="The drive's id of the file to attach.")


async def attach_drive_file(
    user_id: UUID, request: DriveChatAttachment
) -> AttachmentUploadResponse:
    """Copy a file of the person's drive into their attachments, as an upload of theirs.

    Args:
        user_id: The account.
        request: The file, and the discussion the composer writes in.

    Returns:
        The attachment, as an upload answers it.

    Raises:
        BaseAPIException: What the drive refuses (the Tools' refusals: ``too_large``,
            ``not_supported_by_provider``, gone…), then what the upload refuses (413 past the
            attachments' bound, 415 for a type the chat does not read).
    """
    got = await files_service.download_file(user_id, DownloadQuery(id=request.file_id))
    upload = UploadFile(
        file=BytesIO(got.data),
        filename=got.filename,
        headers=Headers({"content-type": got.mime_type}),
    )
    async with get_db_context() as db:
        target = await resolve_conversation_source(db, user_id, request)
        attachment = await AttachmentService(db).upload(user_id=user_id, file=upload, target=target)
        return AttachmentUploadResponse.model_validate(attachment)


__all__ = ["DriveChatAttachment", "attach_drive_file"]
