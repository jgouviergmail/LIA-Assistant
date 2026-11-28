"""Prepare an exclusive destination copy after consent; keep originals through unknown SQL ACK."""

import asyncio
import os
from dataclasses import dataclass
from pathlib import Path
from typing import IO
from uuid import UUID

from sqlalchemy.ext.asyncio import AsyncSession

from src.domains.rag_spaces.document_access import owned_document_path
from src.domains.rag_spaces.file_lifecycle import (
    abandon_file,
    cleanup_retired_files,
    observe_file,
    reserve_file,
)
from src.domains.rag_spaces.file_repository import RAGFileRepository, RAGFileTicket
from src.infrastructure.async_utils import finish_owned_task
from src.infrastructure.database.session import get_db_context
from src.infrastructure.file_transfer import LocalFileRead


@dataclass(frozen=True)
class StagedDocumentFile:
    actor_id: UUID
    source_space_id: UUID
    target_space_id: UUID
    filename: str
    source_digest: str
    target_digest: str
    file_ticket: RAGFileTicket


def _path(actor_id: UUID, space_id: UUID, filename: str) -> Path:
    if (
        not filename
        or any(character in filename for character in "/\\:")
        or any(ord(character) < 32 for character in filename)
    ):
        raise ValueError("Choose a literal stored filename")
    selected = owned_document_path(actor_id, space_id, filename)
    if selected is None:
        raise ValueError("Document relocation requires an exact owned regular-file path")
    return selected


def destination_taken(actor_id: UUID, space_id: UUID, filename: str) -> bool:
    """Whether a move would land on an existing entry — run it in a worker thread."""
    return os.path.lexists(_path(actor_id, space_id, filename))


def _staging_paths(
    actor_id: UUID, source_space_id: UUID, target_space_id: UUID, filename: str
) -> tuple[Path, Path]:
    """Both exact paths, the destination still free — run it in a worker thread."""
    source = _path(actor_id, source_space_id, filename)
    destination = _path(actor_id, target_space_id, filename)
    if os.path.lexists(destination):
        raise FileExistsError("Document destination already exists")
    return source, destination


async def rollback_staged_file(staged: StagedDocumentFile) -> bool:
    """Before known rollback only, remove the exact copy created by this operation."""
    await abandon_file(staged.file_ticket)
    return await cleanup_retired_files(only_ids=(staged.file_ticket.id,))


async def publish_staged_file(db: AsyncSession, staged: StagedDocumentFile) -> UUID:
    """Publish the copy and retire its source in the same transaction as the row move."""
    repository = RAGFileRepository(db)
    await repository.publish(staged.file_ticket)
    return await repository.retire(
        staged.actor_id, staged.source_space_id, staged.filename, staged.source_digest
    )


async def _rollback_created_file(ticket: RAGFileTicket, identity: tuple[int, int] | None) -> None:
    """Even a failed flush owns only the newly opened inode, never a replacement."""
    async with get_db_context() as db:
        repository = RAGFileRepository(db)
        if identity is None:
            await repository.publish(ticket)
            return
        await repository.require_observed_removal(ticket)
    path = await asyncio.to_thread(_path, ticket.user_id, ticket.space_id, ticket.filename)
    try:
        reader = await LocalFileRead.async_open(path)
    except FileNotFoundError:
        reader = None
    except OSError, ValueError:
        reader = None
    if reader is not None:
        try:
            if reader.creation_identity == identity:
                await observe_file(ticket, reader.identity_digest)
        finally:
            await reader.close()
    await abandon_file(ticket)
    await cleanup_retired_files(only_ids=(ticket.id,))


def _open_destination(path: Path, ticket: RAGFileTicket) -> tuple[IO[bytes], tuple[int, int]]:
    path.parent.mkdir(parents=True, exist_ok=True)
    _path(ticket.user_id, ticket.space_id, ticket.filename)
    output = path.open("xb")
    try:
        created = os.fstat(output.fileno())
        return output, (created.st_dev, created.st_ino)
    except BaseException:
        output.close()
        raise


def _close_destination(output: IO[bytes]) -> int:
    try:
        output.flush()
        return os.fstat(output.fileno()).st_size
    finally:
        output.close()


async def stage_document_file(
    actor_id: UUID,
    source_space_id: UUID,
    target_space_id: UUID,
    filename: str,
    expected_digest: str | None,
    file_size: int,
) -> StagedDocumentFile | None:
    if source_space_id == target_space_id or file_size < 0:
        raise ValueError("Choose distinct owned spaces and a nonnegative observed size")
    source, destination = await asyncio.to_thread(
        _staging_paths, actor_id, source_space_id, target_space_id, filename
    )
    try:
        reader = await LocalFileRead.async_open(source)
    except FileNotFoundError:
        if expected_digest is None:
            return None
        raise ValueError("Observed document file disappeared") from None
    try:
        if reader.identity_digest != expected_digest or reader.file_size_bytes != file_size:
            raise ValueError("Document file changed since consent")
        await reader.freeze(max_bytes=file_size)
        ticket = await reserve_file(actor_id, target_space_id, filename)
        try:
            return await finish_owned_task(
                asyncio.create_task(
                    _copy_file(reader, destination, ticket, source_space_id, file_size)
                )
            )
        except BaseException:

            async def close_failed_copy() -> None:
                await abandon_file(ticket)
                await cleanup_retired_files(only_ids=(ticket.id,))

            await finish_owned_task(asyncio.create_task(close_failed_copy()))
            raise
    finally:
        await reader.close()


async def _copy_file(
    reader: LocalFileRead,
    destination: Path,
    ticket: RAGFileTicket,
    source_space_id: UUID,
    file_size: int,
) -> StagedDocumentFile:
    """One owned task holds all descriptors and publishes only a closed copy's identity."""
    created_identity: tuple[int, int] | None = None
    try:
        output, created_identity = await asyncio.to_thread(_open_destination, destination, ticket)
        try:
            await reader.copy_to(output)
        finally:
            try:
                await reader.close()
            finally:
                copied_size = await asyncio.to_thread(_close_destination, output)
        if copied_size != file_size:
            raise ValueError("Destination copy differs from the approved file size")
        observed = await LocalFileRead.async_open(destination)
        try:
            if observed.creation_identity != created_identity:
                raise ValueError("Created destination was replaced")
            await observe_file(ticket, observed.identity_digest)
            return StagedDocumentFile(
                ticket.user_id,
                source_space_id,
                ticket.space_id,
                ticket.filename,
                reader.identity_digest,
                observed.identity_digest,
                ticket,
            )
        finally:
            await observed.close()
    except BaseException:
        await _rollback_created_file(ticket, created_identity)
        raise
