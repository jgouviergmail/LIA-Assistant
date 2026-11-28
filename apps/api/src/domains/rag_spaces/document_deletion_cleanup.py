"""Post-ACK cleanup of the exact old file only; missing/changed files are never invented."""

import asyncio
from uuid import UUID

import structlog

from src.domains.rag_spaces.document_access import owned_document_path
from src.infrastructure.async_utils import finish_owned_task
from src.infrastructure.file_transfer import LocalFileRead

logger = structlog.get_logger(__name__)


async def cleanup_deleted_document_file(
    actor_id: UUID,
    space_id: UUID,
    filename: str,
    expected_digest: str | None,
    *,
    allow_unobserved: bool = False,
) -> bool:
    """Join the whole file retirement through cancellation and report a refusal."""
    return await finish_owned_task(
        asyncio.create_task(
            _cleanup_and_report(
                actor_id, space_id, filename, expected_digest, allow_unobserved=allow_unobserved
            )
        )
    )


async def _cleanup_and_report(
    actor_id: UUID,
    space_id: UUID,
    filename: str,
    expected_digest: str | None,
    *,
    allow_unobserved: bool = False,
) -> bool:
    """A refusal remains visible even when the SQL deletion already succeeded."""
    removed = await _cleanup_owned_file(
        actor_id, space_id, filename, expected_digest, allow_unobserved=allow_unobserved
    )
    if not removed:
        logger.warning(
            "rag_document_file_cleanup_pending", actor_id=str(actor_id), space_id=str(space_id)
        )
    return removed


async def _cleanup_owned_file(
    actor_id: UUID,
    space_id: UUID,
    filename: str,
    expected_digest: str | None,
    *,
    allow_unobserved: bool = False,
) -> bool:
    """Remove only an unchanged file under the declared owner and space."""
    path = await asyncio.to_thread(owned_document_path, actor_id, space_id, filename)
    if path is None:
        return False
    try:
        reader = await LocalFileRead.async_open(path)
    except FileNotFoundError:
        return True
    except OSError, ValueError:
        return False
    try:
        same_file = (
            reader.identity_digest == expected_digest
            if expected_digest is not None
            else allow_unobserved
        )
    finally:
        await reader.close()
    if not same_file:
        return False
    try:
        await asyncio.to_thread(path.unlink)
        return True
    except FileNotFoundError:
        return True
    except OSError:
        return False
