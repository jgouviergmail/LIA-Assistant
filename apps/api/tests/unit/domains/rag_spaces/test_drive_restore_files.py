"""Lost Drive originals are asked again of the drive, by id (ADR-395 §7).

A full synchronisation walks at most ``RAG_DRIVE_MAX_FILES_PER_SYNC`` files: a lost
original past that bound would never come back from it. ``restore_files`` asks the
drive for each file by the id its document stored and applies it as a push window
applies a change — ingested again while it is there, removed once it is gone —
under the lease the caller took, then releases the source.
"""

from __future__ import annotations

import contextlib
import uuid
from collections.abc import AsyncIterator, Iterator
from typing import Any
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from structlog.testing import capture_logs

from src.core.exceptions import ConnectorAPIError
from src.domains.rag_spaces import drive_push
from src.domains.rag_spaces.drive_ingest import IngestResult
from src.domains.rag_spaces.models import RAGDriveSyncStatus
from tests.support.structlog_capture import fresh_module_logger

pytestmark = pytest.mark.unit


@pytest.fixture(autouse=True)
def _fresh_module_logger() -> Iterator[None]:
    """Keep `capture_logs` reliable under xdist — see `tests/support`."""
    yield from fresh_module_logger(drive_push)


def _file(file_id: str, *, trashed: bool = False) -> dict[str, Any]:
    return {
        "id": file_id,
        "name": f"{file_id}.pdf",
        "mimeType": "application/pdf",
        "modifiedTime": "2026-11-01T10:00:00Z",
        "trashed": trashed,
    }


def _not_found() -> ConnectorAPIError:
    return ConnectorAPIError("google_drive", 404, "google_drive API error: not found")


class _Harness:
    """Every boundary of ``restore_files``, faked at the module's seams."""

    def __init__(self, *, files: dict[str, Any], credentials: object | None = "creds") -> None:
        self.events: list[str] = []
        self.source = MagicMock()
        self.source.id = uuid.uuid4()
        self.source.space_id = uuid.uuid4()
        self.source.provider = "google_drive"
        self.source.folder_id = "root-folder"
        self.source.folder_ids = ["root-folder"]
        self.db = MagicMock()
        self.db.commit = AsyncMock()
        self.db.rollback = AsyncMock()
        self.db.refresh = AsyncMock()

        @contextlib.asynccontextmanager
        async def _session() -> AsyncIterator[MagicMock]:
            yield self.db

        self.session = _session
        self.source_repo = MagicMock()
        self.source_repo.get_by_id = AsyncMock(return_value=self.source)
        self.source_repo.update = AsyncMock()
        self.doc_repo = MagicMock()
        self.doc_repo.count_ready_drive_documents = AsyncMock(return_value=7)

        async def _metadata(file_id: str, fields: list[str] | None = None) -> dict[str, Any]:
            self.events.append(f"ask:{file_id}")
            answer = files[file_id]
            if isinstance(answer, BaseException):
                raise answer
            return answer

        self.client = MagicMock()
        self.client.get_file_metadata = AsyncMock(side_effect=_metadata)
        self.client.close = AsyncMock()
        service = MagicMock()
        service.get_connector_credentials = AsyncMock(return_value=credentials)

        class _Detached:
            @contextlib.asynccontextmanager
            async def unit_of_work(self) -> AsyncIterator[MagicMock]:
                yield service

        self.detached = _Detached

        async def _heartbeat(*_args: Any, **_kwargs: Any) -> bool:
            self.events.append("lease")
            return True

        self.jobs = MagicMock()
        self.jobs.heartbeat_source = AsyncMock(side_effect=_heartbeat)
        self.ingest = AsyncMock(
            side_effect=lambda *_a, **kw: IngestResult(
                "queued", {"document_id": kw["drive_file"]["id"]}
            )
        )
        self.remove = AsyncMock(return_value=True)
        self.process = AsyncMock(return_value=(1, 0))
        self.reads: list[str] = []

        @contextlib.asynccontextmanager
        async def _space_read(*, user_id: object, section: str) -> AsyncIterator[None]:
            self.reads.append(section)
            yield

        self.space_read = _space_read

    async def run(self, file_ids: tuple[str, ...]) -> bool:
        with (
            patch.object(drive_push, "get_db_context", self.session),
            patch.object(drive_push, "RAGDriveSourceRepository", return_value=self.source_repo),
            patch.object(drive_push, "RAGDocumentRepository", return_value=self.doc_repo),
            patch.object(drive_push, "DetachedConnectorService", self.detached),
            patch.object(drive_push, "drive_client_of", return_value=self.client),
            patch.object(drive_push, "RAGJobsRepository", return_value=self.jobs),
            patch.object(drive_push, "ingest_drive_file", self.ingest),
            patch.object(drive_push, "remove_drive_document", self.remove),
            patch.object(drive_push, "process_queued", self.process),
            patch.object(drive_push, "space_read", self.space_read),
        ):
            return await drive_push.restore_files(self.source.id, uuid.uuid4(), file_ids)

    def release(self) -> dict[str, Any]:
        """The values the source was released with."""
        return self.source_repo.update.await_args.args[1]


async def test_each_lost_file_is_asked_again_by_its_id_and_ingested() -> None:
    harness = _Harness(files={"f1": _file("f1"), "f2": _file("f2")})

    assert await harness.run(("f1", "f2")) is True

    asked = [call.args[0] for call in harness.client.get_file_metadata.await_args_list]
    assert asked == ["f1", "f2"]
    assert harness.client.get_file_metadata.await_args.kwargs["fields"] == [
        "id",
        "name",
        "mimeType",
        "modifiedTime",
        "size",
        "trashed",
    ]
    ingested = [call.kwargs["drive_file"]["id"] for call in harness.ingest.await_args_list]
    assert ingested == ["f1", "f2"]
    queued = harness.process.await_args.args[0]
    assert [kwargs["document_id"] for kwargs in queued] == ["f1", "f2"]
    release = harness.release()
    assert release["sync_status"] == RAGDriveSyncStatus.COMPLETED
    assert release["synced_file_count"] == 7  # read, never guessed
    assert release["lease_expires_at"] is None
    assert "folder_ids" not in release  # the routing set is not the restoration's
    assert harness.reads == ["drive"]  # ONE consultation for the act
    harness.client.close.assert_awaited_once()


async def test_a_file_the_drive_no_longer_has_is_removed() -> None:
    harness = _Harness(files={"gone": _not_found()})

    assert await harness.run(("gone",)) is True

    harness.ingest.assert_not_awaited()
    assert harness.remove.await_args.kwargs["file_id"] == "gone"


async def test_a_trashed_file_is_removed() -> None:
    harness = _Harness(files={"bin": _file("bin", trashed=True)})

    assert await harness.run(("bin",)) is True

    harness.ingest.assert_not_awaited()
    assert harness.remove.await_args.kwargs["file_id"] == "bin"


async def test_an_unreadable_file_never_stops_the_pass() -> None:
    harness = _Harness(
        files={
            "flaky": ConnectorAPIError("google_drive", 500, "google_drive API error: backend"),
            "fine": _file("fine"),
        }
    )

    with capture_logs() as logs:
        assert await harness.run(("flaky", "fine")) is False

    ingested = [call.kwargs["drive_file"]["id"] for call in harness.ingest.await_args_list]
    assert ingested == ["fine"]
    assert harness.release()["sync_status"] == RAGDriveSyncStatus.ERROR
    unreadable = [log for log in logs if log["event"] == "rag_drive_restore_file_unreadable"]
    assert [(log["file_id"], log["error_type"]) for log in unreadable] == [
        ("flaky", "ConnectorAPIError")
    ]


async def test_a_refused_embedding_keeps_restoration_in_error() -> None:
    harness = _Harness(files={"fine": _file("fine")})
    harness.process.return_value = (0, 1)
    assert await harness.run(("fine",)) is False
    assert harness.release()["sync_status"] == RAGDriveSyncStatus.ERROR


async def test_the_lease_is_renewed_before_each_question_to_the_drive() -> None:
    harness = _Harness(files={"f1": _file("f1"), "f2": _file("f2")})

    await harness.run(("f1", "f2"))

    # The heartbeat commits: no transaction waits on the drive's answer (ADR-304).
    asks = [i for i, event in enumerate(harness.events) if event.startswith("ask:")]
    assert all(harness.events[i - 1] == "lease" for i in asks)


async def test_a_source_unlinked_meanwhile_is_left_alone() -> None:
    harness = _Harness(files={})
    harness.source_repo.get_by_id.return_value = None

    assert await harness.run(("f1",)) is False

    harness.client.get_file_metadata.assert_not_awaited()
    harness.source_repo.update.assert_not_awaited()


async def test_a_drive_connector_turned_off_releases_the_source_and_says_why() -> None:
    harness = _Harness(files={"f1": _file("f1")}, credentials=None)

    assert await harness.run(("f1",)) is False

    harness.client.get_file_metadata.assert_not_awaited()
    release = harness.release()
    assert release["sync_status"] == RAGDriveSyncStatus.ERROR
    assert release["lease_expires_at"] is None
    assert "not active" in release["error_message"]


async def test_a_failure_releases_the_source_as_error_and_is_raised() -> None:
    harness = _Harness(files={"f1": _file("f1")})
    harness.process.side_effect = RuntimeError("embedding provider down")

    with pytest.raises(RuntimeError):
        await harness.run(("f1",))

    harness.db.rollback.assert_awaited_once()
    release = harness.release()
    assert release["sync_status"] == RAGDriveSyncStatus.ERROR
    assert release["lease_expires_at"] is None
    harness.client.close.assert_awaited_once()
