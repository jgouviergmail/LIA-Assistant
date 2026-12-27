"""The files of an e-mail exchange with LIA, both ways (spec 2026-12-23, §6).

RECEIVED — the files a person attached to an e-mail they sent LIA go through the chat's
own door (``channels.channel_files.store_file``: what a file IS decided from its bytes,
the instance's limits), under the ATTACHMENTS switch read at the act (ADR-280), and all
or nothing: an e-mail whose files cannot all be received keeps none of them, and its
sender is told why (the channels' own :class:`FileRefusal`).

MADE — the files LIA made in the turn (the cards of its answer) leave attached to its
e-mail, each from its own row, while they fit what the mailbox carries; one that does not
fit is named, with where to find it. A file gone from disk is neither sent nor promised.

A file the mailbox cannot serve NOW (its provider unreachable, its token refused) is no
refusal: the failure is raised, and the e-mail waits for the next pass.
"""

from __future__ import annotations

import asyncio
from collections.abc import Sequence
from dataclasses import dataclass
from typing import Final
from uuid import UUID

import structlog

from src.core.config import settings
from src.core.exceptions import ConnectorAPIError
from src.domains.channels.channel_files import (
    FileRefusal,
    FileRefused,
    forget_files,
    made_files,
    storable_name,
    store_file,
)
from src.domains.feature_switches.registry import PlatformCapability, is_capability_enabled
from src.domains.lia_mailbox.mailbox import FileReader, MailFile, read_file
from src.infrastructure.email.outgoing import OutgoingAttachment

__all__ = ["OutgoingFiles", "outgoing_files", "receive_mail_files"]

logger = structlog.get_logger(__name__)

_MEBIBYTE: Final = 1024 * 1024


def _largest_accepted() -> int:
    """The size no file of any kind may pass: listed larger, it is never downloaded."""
    return _MEBIBYTE * max(
        settings.attachments_max_image_size_mb, settings.attachments_max_doc_size_mb
    )


async def receive_mail_files(
    client: FileReader, gmail_message_id: str, files: Sequence[MailFile], *, user_id: UUID
) -> tuple[UUID, ...] | FileRefusal:
    """Store the files an e-mail carries, as the chat stores an upload.

    Args:
        client: The mailbox's client, open on the message's mailbox.
        gmail_message_id: The provider's id of the e-mail.
        files: Its attached files, in order.
        user_id: The person they are stored for.

    Returns:
        The stored attachments' ids, in the files' order — empty for an e-mail that
        carries none; the refusal when they cannot all be received (none is then kept).

    Raises:
        AuthenticationError: The mailbox's token was refused (none of the files is kept).
        ExternalServiceError: The mailbox cannot be reached now (none is kept).
        Exception: Any other failure that is no refusal (none is kept).
    """
    if not files:
        return ()
    if not settings.attachments_enabled or not await is_capability_enabled(
        PlatformCapability.ATTACHMENTS
    ):
        return FileRefusal.UNAVAILABLE
    if len(files) > settings.attachments_max_per_message:
        return FileRefusal.TOO_MANY
    ceiling = _largest_accepted()
    if any((file.size or 0) > ceiling for file in files):
        return FileRefusal.TOO_LARGE
    stored: list[UUID] = []
    try:
        for file in files:
            try:
                content = await read_file(client, gmail_message_id, file)
            except ConnectorAPIError as unserved:
                # The provider answered, and not with the file: it is gone, or malformed.
                raise FileRefused(FileRefusal.UNREADABLE) from unserved
            stored.append(
                await store_file(user_id, filename=storable_name(file.filename), content=content)
            )
    except FileRefused as refused:
        await forget_files(stored, user_id=user_id)
        logger.info("lia_mailbox_files_refused", user_id=str(user_id), reason=refused.reason.value)
        return refused.reason
    except Exception:
        await forget_files(stored, user_id=user_id)
        raise
    logger.info("lia_mailbox_files_received", user_id=str(user_id), files=len(stored))
    return tuple(stored)


@dataclass(frozen=True, slots=True)
class OutgoingFiles:
    """The files of a turn, as its e-mail carries them.

    Attributes:
        attached: The files that leave with the e-mail, in the answer's order.
        left: The names of the files the mailbox cannot carry: said, never cut.
    """

    attached: tuple[OutgoingAttachment, ...]
    left: tuple[str, ...]


async def outgoing_files(
    attachment_ids: Sequence[UUID], *, user_id: UUID, max_bytes: int
) -> OutgoingFiles:
    """Read the files a turn made, for the e-mail that answers it.

    Args:
        attachment_ids: The files the answer's cards show, in the chat's order.
        user_id: The person: another account's file is never read.
        max_bytes: What the files of one e-mail may weigh together (the mailbox's own
            published limit).

    Returns:
        The files that fit, as their bytes, and the names of those that do not.
    """
    if not attachment_ids:
        return OutgoingFiles((), ())
    attached: list[OutgoingAttachment] = []
    left: list[str] = []
    carried = 0
    for file in await made_files(attachment_ids, user_id):
        if carried + file.size > max_bytes:
            left.append(file.filename)
            continue
        try:
            data = await asyncio.to_thread(file.path.read_bytes)
        except OSError as gone:
            logger.warning(
                "lia_mailbox_made_file_missing",
                user_id=str(user_id),
                error_type=type(gone).__name__,
            )
            continue
        attached.append(
            OutgoingAttachment(filename=file.filename, mime_type=file.mime_type, data=data)
        )
        carried += len(data)
    return OutgoingFiles(tuple(attached), tuple(left))
