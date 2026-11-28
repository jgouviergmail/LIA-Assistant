"""Where an upload lands and the one local writer that puts it there, both off the event loop.

The writer finishes before cleaning a failed, newly minted upload file.
"""

import asyncio
import uuid
from pathlib import Path

from src.domains.rag_spaces.document_access import owned_space_path
from src.infrastructure.async_utils import finish_owned_task


async def prepare_space_directory(root: str, user_id: uuid.UUID, space_id: uuid.UUID) -> Path:
    """The space's storage directory under ``root``, resolved inside it and created (AC-035).

    ``user_id`` and ``space_id`` are typed UUIDs upstream, so the segments cannot
    carry traversal sequences; the resolve + containment check is defense in
    depth that survives a future signature change. Resolving and creating are
    disk calls: they run in a worker thread.

    Raises:
        RuntimeError: The resolved directory escapes the storage root.
    """
    return await finish_owned_task(
        asyncio.create_task(asyncio.to_thread(_space_directory, root, user_id, space_id))
    )


def _space_directory(root: str, user_id: uuid.UUID, space_id: uuid.UUID) -> Path:
    storage_dir = owned_space_path(Path(root), user_id, space_id)
    if storage_dir is None:
        raise RuntimeError(
            "RAG storage path integrity violation: directory does not belong to its exact scope"
        )
    storage_dir.mkdir(parents=True, exist_ok=True)
    return storage_dir


async def write_uploaded_file(path: Path, content: bytes) -> None:
    """Join an exclusive write; the durable intent's owner reconciles every failure."""
    written = await finish_owned_task(asyncio.create_task(asyncio.to_thread(_write, path, content)))
    if written != len(content):
        raise OSError("Incomplete local upload write")


def _write(path: Path, content: bytes) -> int:
    """A filename collision cannot overwrite another operation's file."""
    with path.open("xb") as output:
        return output.write(content)
