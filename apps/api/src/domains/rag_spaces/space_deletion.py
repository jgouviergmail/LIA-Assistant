"""Source post-commit file cleanup and deletion telemetry, shared by GUI and native tools."""

import asyncio
import shutil
from pathlib import Path
from uuid import UUID

from src.core.config import settings
from src.domains.rag_spaces.document_access import owned_space_path
from src.infrastructure.async_utils import finish_owned_task
from src.infrastructure.observability.metrics_rag_spaces import (
    rag_documents_total_count,
    rag_spaces_active_count,
    rag_spaces_total_count,
)


def _cleanup_space_files(user_id: UUID, space_id: UUID) -> bool:
    target = owned_space_path(Path(settings.rag_spaces_storage_path), user_id, space_id)
    if target is None:
        return False
    try:
        if target.exists():
            shutil.rmtree(target)
        return not target.exists()
    except OSError:
        return False


async def cleanup_space_files(user_id: UUID, space_id: UUID) -> bool:
    """Join the journal-owned tree removal, including through repeated cancellation."""
    return await finish_owned_task(
        asyncio.create_task(asyncio.to_thread(_cleanup_space_files, user_id, space_id))
    )


def publish_space_deletion(active: bool, document_statuses: tuple[str, ...]) -> None:
    rag_spaces_total_count.dec()
    if active:
        rag_spaces_active_count.dec()
    for status in document_statuses:
        rag_documents_total_count.labels(status=status).dec()
