"""What a synchronisation WOULD index, counted by the code that indexes.

A count shown to the person is a claim: exact, or it does not exist
(ADR-185). The preflight walks the same tree the synchronisation walks and
classifies every file with the predicate ``ingest_drive_file`` applies —
unsupported, unchanged, modified, new — under the space's document cap; the
walk's bounds are published with the figures, and a cut walk says so.
"""

from __future__ import annotations

import uuid
from collections.abc import Iterator
from datetime import datetime
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from src.core.constants import (
    GOOGLE_DRIVE_FOLDER_MIME,
    RAG_DRIVE_MAX_FILES_PER_SYNC,
    RAG_DRIVE_MAX_FOLDERS_PER_WALK,
)
from src.domains.agents.effects.treatments import treatment_collector
from src.domains.rag_spaces import drive_ingest
from src.domains.rag_spaces.drive_sync import RAGDriveSyncService
from src.domains.rag_spaces.models import RAGDocumentStatus
from tests.unit.domains.rag_spaces.drive_fakes import FakeDriveClient, drive_file

pytestmark = pytest.mark.unit

FOLDER = GOOGLE_DRIVE_FOLDER_MIME
OLDER = "2026-09-01T00:00:00Z"
NEWER = "2026-09-17T10:00:00Z"


def _existing(modified: str | None) -> MagicMock:
    doc = MagicMock()
    doc.status = RAGDocumentStatus.READY
    doc.drive_modified_time = (
        datetime.fromisoformat(modified.replace("Z", "+00:00")) if modified else None
    )
    return doc


# ============================================================================
# The predicate, extracted so the preflight and the ingest cannot disagree
# ============================================================================


def _unchanged(existing: MagicMock, file: dict) -> bool:
    return drive_ingest.is_unchanged(existing, file)


def test_unchanged_when_the_stored_stamp_is_not_older() -> None:
    assert _unchanged(_existing(NEWER), drive_file("a", modifiedTime=NEWER)) is True
    assert _unchanged(_existing(NEWER), drive_file("a", modifiedTime=OLDER)) is True


def test_modified_when_drive_is_newer_or_a_stamp_is_missing() -> None:
    assert _unchanged(_existing(OLDER), drive_file("a", modifiedTime=NEWER)) is False
    assert _unchanged(_existing(None), drive_file("a", modifiedTime=NEWER)) is False
    assert _unchanged(_existing(NEWER), {"id": "a"}) is False


def test_the_stamps_alone_say_whether_the_document_still_says_what_drive_says() -> None:
    """ADR-395: whether the original is still STORED is the other half — the caller's."""
    assert _unchanged(_existing(NEWER), drive_file("a", modifiedTime=OLDER)) is True


# ============================================================================
# The preflight
# ============================================================================


@pytest.fixture
def service() -> Iterator[RAGDriveSyncService]:
    svc = RAGDriveSyncService(AsyncMock())
    svc.space_repo = AsyncMock()
    svc.doc_repo = AsyncMock()
    svc.source_repo = AsyncMock()
    with (
        patch(
            "src.domains.rag_spaces.drive_sync.active_drive_provider",
            AsyncMock(return_value="google_drive"),
        ),
        treatment_collector(run_id="drive-preflight-proof") as consultations,
    ):
        yield svc
    assert len(consultations) == 1
    assert consultations[0].tool_name == "space:drive"
    assert consultations[0].outcome == "ok"
    assert consultations[0].source == "scheduled"
    assert consultations[0].user_id == str(svc.space_repo.get_by_id.return_value.user_id)


def _source(space_id: uuid.UUID) -> MagicMock:
    source = MagicMock(provider="google_drive")
    source.id = uuid.uuid4()
    source.space_id = space_id
    source.folder_id = "root"
    return source


async def _run_preflight(
    service, client, existing_by_id, *, capacity_used=0, max_docs=100, lost=frozenset()
):
    space_id, user_id = uuid.uuid4(), uuid.uuid4()
    source = _source(space_id)
    service.space_repo.get_by_id = AsyncMock(return_value=MagicMock(user_id=user_id))
    service.source_repo.get_by_id_and_space = AsyncMock(return_value=source)
    service.doc_repo.get_by_drive_file_id = AsyncMock(
        side_effect=lambda _space, file_id: existing_by_id.get(file_id)
    )
    for file_id, existing in existing_by_id.items():
        existing.drive_file_id = file_id
    service.doc_repo.get_by_drive_file_ids = AsyncMock(return_value=existing_by_id)
    service.doc_repo.count_for_space = AsyncMock(return_value=capacity_used)
    settings_mock = MagicMock()
    settings_mock.rag_spaces_drive_sync_enabled = True
    settings_mock.rag_drive_sync_confirm_threshold = 10
    settings_mock.rag_spaces_max_docs_per_space = max_docs
    for existing in existing_by_id.values():
        existing.id = uuid.uuid4()

    async def presence(documents):
        return {doc.id: doc.drive_file_id not in lost for doc in documents}

    with (
        patch.object(service, "_get_drive_client", return_value=client),
        patch("src.domains.rag_spaces.drive_sync.settings", settings_mock),
        patch("src.domains.rag_spaces.drive_sync.originals_present", presence),
    ):
        return await service.preflight(space_id, source.id, user_id)


@pytest.mark.asyncio
async def test_preflight_classifies_every_file_of_the_tree(service) -> None:
    client = FakeDriveClient(
        {
            "root": [
                drive_file("new1", modifiedTime=NEWER),
                drive_file("same", modifiedTime=OLDER),
                drive_file("video", "video/mp4"),
                drive_file("sub", FOLDER),
            ],
            "sub": [
                drive_file("changed", modifiedTime=NEWER),
                drive_file("new2", modifiedTime=NEWER),
            ],
        }
    )
    existing = {"same": _existing(OLDER), "changed": _existing(OLDER)}
    report = await _run_preflight(service, client, existing)
    assert report.total_files == 5
    assert report.unsupported == 1
    assert report.unchanged == 1
    assert report.modified == 1
    assert report.new == 2
    assert report.to_index == 3
    assert report.over_capacity == 0
    assert report.folders == 2
    assert report.unreadable_folders == 0
    assert report.truncated is False
    assert report.threshold == 10
    assert report.max_files == RAG_DRIVE_MAX_FILES_PER_SYNC
    assert report.max_folders == RAG_DRIVE_MAX_FOLDERS_PER_WALK
    assert report.requires_confirmation is False


@pytest.mark.asyncio
async def test_a_lost_original_is_counted_as_modified(service) -> None:
    """The count shown before a sync is what the sync will do: re-read a lost original."""
    client = FakeDriveClient({"root": [drive_file("same", modifiedTime=OLDER)]})
    report = await _run_preflight(service, client, {"same": _existing(OLDER)}, lost={"same"})
    assert report.unchanged == 0
    assert report.modified == 1
    assert report.to_index == 1


@pytest.mark.asyncio
async def test_preflight_requires_confirmation_past_the_threshold(service) -> None:
    client = FakeDriveClient({"root": [drive_file(f"f{i}", modifiedTime=NEWER) for i in range(11)]})
    report = await _run_preflight(service, client, {})
    assert report.to_index == 11
    assert report.requires_confirmation is True


@pytest.mark.asyncio
async def test_preflight_counts_only_what_the_space_can_still_hold(service) -> None:
    client = FakeDriveClient(
        {
            "root": [drive_file("changed", modifiedTime=NEWER)]
            + [drive_file(f"n{i}", modifiedTime=NEWER) for i in range(4)]
        }
    )
    report = await _run_preflight(
        service, client, {"changed": _existing(OLDER)}, capacity_used=98, max_docs=100
    )
    # A modified file replaces its document (no new room needed); of the four
    # new ones only two fit.
    assert report.modified == 1
    assert report.new == 4
    assert report.to_index == 3
    assert report.over_capacity == 2


@pytest.mark.asyncio
async def test_preflight_says_when_the_walk_was_cut(service) -> None:
    client = FakeDriveClient(
        {"root": [drive_file(f"f{i}", modifiedTime=NEWER) for i in range(3)]},
        page_size=1,
    )
    with patch("src.domains.rag_spaces.drive_sync.RAG_DRIVE_MAX_FILES_PER_SYNC", 2):
        report = await _run_preflight(service, client, {})
    assert report.truncated is True
    assert report.to_index == 2
    assert report.max_files == 2


async def test_preflight_currentness_reads_are_batched_for_the_whole_tree(
    service,
) -> None:
    client = FakeDriveClient({"root": [drive_file(f"f{i}", modifiedTime=NEWER) for i in range(20)]})
    report = await _run_preflight(service, client, {})
    assert report.new == 20
    service.doc_repo.get_by_drive_file_id.assert_not_awaited()
    service.doc_repo.get_by_drive_file_ids.assert_awaited_once()


async def test_preflight_observes_capacity_after_the_remote_walk(service) -> None:
    from src.core.config import settings

    space_id, owner = uuid.uuid4(), uuid.uuid4()
    source = _source(space_id)
    client = FakeDriveClient({"root": [drive_file("new")]})
    service.space_repo.get_by_id.return_value = MagicMock(user_id=owner)
    service.source_repo.get_by_id_and_space.return_value = source
    service.doc_repo.get_by_drive_file_ids.return_value = {}

    async def current_capacity(identity):
        assert identity == space_id
        assert client.calls, "Capacity cannot come from before the provider wait"
        return settings.rag_spaces_max_docs_per_space

    service.doc_repo.count_for_space.side_effect = current_capacity
    with patch.object(service, "_get_drive_client", return_value=client):
        report = await service.preflight(space_id, source.id, owner)
    assert report.new == 1 and report.to_index == 0 and report.over_capacity == 1
