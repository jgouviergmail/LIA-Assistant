"""A partial Drive census retains routing coverage and cannot claim a completed sync."""

from collections.abc import Mapping
from dataclasses import dataclass
from datetime import UTC, datetime
from uuid import UUID

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from src.domains.rag_spaces.drive_ingest import is_supported_drive_file, is_unchanged
from src.domains.rag_spaces.drive_walk import DriveTree
from src.domains.rag_spaces.models import (
    RAGDocument,
    RAGDocumentStatus,
    RAGDriveSource,
    RAGDriveSyncStatus,
)
from src.domains.rag_spaces.source_worker_lease import current_source_worker, require_source_worker


@dataclass(frozen=True, slots=True)
class DrivePreflight:
    """What one synchronisation would do to the linked tree, counted exactly.

    Every figure is computed by the code the synchronisation runs — the same
    walk, the same ``is_unchanged`` and ``is_supported_drive_file`` — under
    the space's document cap, and the walk's bounds travel with them: a cut
    walk (``truncated``) makes every count a floor.
    """

    total_files: int
    unsupported: int
    unchanged: int
    modified: int
    new: int
    #: New files the space has no room for (``rag_spaces_max_docs_per_space``).
    over_capacity: int
    #: ``modified + new`` within capacity — the files a synchronisation writes.
    to_index: int
    folders: int
    unreadable_folders: int
    truncated: bool
    #: Published bounds and threshold (ADR-184: what is enforced is read).
    threshold: int
    max_files: int
    max_folders: int
    requires_confirmation: bool


def count_preflight(
    tree: DriveTree,
    existing_by_id: Mapping[str, RAGDocument],
    presence: Mapping[UUID, bool],
    *,
    capacity: int,
    threshold: int,
    max_files: int,
    max_folders: int,
) -> DrivePreflight:
    """Classify every walked file with the ingest's own predicates, and count.

    Pure: the caller walked the tree, read the documents the files already
    have, judged whether their originals are still stored and read the
    bounds; a lost original counts as modified — the synchronisation writes
    its file again (ADR-395).

    Args:
        tree: The walk the synchronisation would run.
        existing_by_id: The space's documents, by Drive file id.
        presence: Whether each of those documents still has its original.
        capacity: How many new documents the space still accepts.
        threshold: Above how many files to index a confirmation is asked.
        max_files: The walk's file bound.
        max_folders: The walk's folder bound.

    Returns:
        The figures, with the bounds they were counted under.
    """
    unsupported = unchanged = modified = new = 0
    for drive_file in tree.files:
        if not is_supported_drive_file(drive_file):
            unsupported += 1
            continue
        existing = existing_by_id.get(str(drive_file["id"]))
        if existing is None:
            new += 1
        elif is_unchanged(existing, drive_file) and presence[existing.id]:
            unchanged += 1
        else:
            modified += 1
    new_within_capacity = min(new, capacity)
    to_index = modified + new_within_capacity
    return DrivePreflight(
        total_files=len(tree.files),
        unsupported=unsupported,
        unchanged=unchanged,
        modified=modified,
        new=new,
        over_capacity=new - new_within_capacity,
        to_index=to_index,
        folders=len(tree.folder_ids),
        unreadable_folders=tree.unreadable_folders,
        truncated=tree.truncated,
        threshold=threshold,
        max_files=max_files,
        max_folders=max_folders,
        requires_confirmation=to_index > threshold,
    )


def drive_sync_values(
    source: RAGDriveSource, tree: DriveTree, supported_count: int, synced: int, *, failed: int = 0
) -> dict[str, object]:
    complete_listing = not tree.truncated and tree.unreadable_folders == 0
    complete = complete_listing and failed == 0
    folders = (
        list(tree.folder_ids)
        if complete_listing
        else list(dict.fromkeys([source.folder_id, *(source.folder_ids or ()), *tree.folder_ids]))
    )
    return {
        "sync_status": RAGDriveSyncStatus.COMPLETED if complete else RAGDriveSyncStatus.ERROR,
        "last_sync_at": datetime.now(UTC) if complete else source.last_sync_at,
        "file_count": supported_count,
        "synced_file_count": synced,
        "folder_ids": folders,
        "error_message": (
            None
            if complete
            else (
                "Synchronization incomplete; previous usable versions were retained."
                if complete_listing
                else "Source listing incomplete; unseen documents and previously known folders were retained. Counts cover the observed subset."
            )
        ),
        "lease_expires_at": None,
        "worker_id": None,
        "attempts": 0,
        "heartbeat_at": None,
    }


async def sync_result_values(
    db: AsyncSession,
    source: RAGDriveSource,
    tree: DriveTree,
    supported_count: int,
    synced: int,
    *,
    failed: int = 0,
) -> dict[str, object]:
    values = drive_sync_values(source, tree, supported_count, synced, failed=failed)
    scope = current_source_worker()
    if scope is None:
        return values
    await require_source_worker(db)
    total, ready = (
        await db.execute(
            select(
                func.count(RAGDocument.id),
                func.count(RAGDocument.id).filter(RAGDocument.status == RAGDocumentStatus.READY),
            ).where(
                RAGDocument.drive_source_id == source.id,
                RAGDocument.user_id == scope.actor_id,
                RAGDocument.space_id == scope.space_id,
            )
        )
    ).one()
    values["synced_file_count"] = ready
    complete_listing = not tree.truncated and tree.unreadable_folders == 0
    if not complete_listing:
        values["file_count"] = total
    if ready != supported_count or not complete_listing:
        values.update(
            sync_status=RAGDriveSyncStatus.ERROR,
            last_sync_at=source.last_sync_at,
            error_message="Synchronization incomplete; retained-document counts are current. Consult document states and confirm a new synchronization to retry.",
        )
    return values
