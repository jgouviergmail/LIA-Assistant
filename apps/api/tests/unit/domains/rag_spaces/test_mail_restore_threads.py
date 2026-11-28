"""Lost Gmail originals are asked again of Gmail, thread by thread (ADR-395 §7).

A full label sync lists the newest ``rag_mail_max_threads_per_sync`` threads, from the
first page every time — measured, one account's label held 2 563 threads. The
restoration reads each lost thread by the id its document stored, through the same
revisit the incremental pass uses, under the lease the caller took.
"""

from __future__ import annotations

import contextlib
import uuid
from collections.abc import AsyncIterator, Iterator
from typing import Any
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from structlog.testing import capture_logs

from src.domains.rag_spaces import mail_sync
from src.domains.rag_spaces.drive_ingest import IngestResult
from src.domains.rag_spaces.models import RAGSourceSyncStatus
from tests.support.structlog_capture import fresh_module_logger

pytestmark = pytest.mark.unit

LABEL = "Label_42"


@pytest.fixture(autouse=True)
def _fresh_module_logger() -> Iterator[None]:
    """Keep `capture_logs` reliable under xdist — see `tests/support`."""
    yield from fresh_module_logger(mail_sync)


class _Harness:
    """Every boundary of ``restore_threads``, faked at the module's seams."""

    def __init__(self, *, threads: dict[str, Any], client_available: bool = True) -> None:
        self.source = MagicMock()
        self.source.id = uuid.uuid4()
        self.source.space_id = uuid.uuid4()
        self.source.label_id = LABEL
        self.source.last_history_id = 1234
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
        self.doc_repo.count_ready_mail_documents = AsyncMock(return_value=2563)

        async def _thread(thread_id: str) -> dict[str, Any]:
            answer = threads[thread_id]
            if isinstance(answer, BaseException):
                raise answer
            return answer

        self.client = MagicMock()
        self.client.get_thread = AsyncMock(side_effect=_thread)
        self.client.close = AsyncMock()
        self.client_available = client_available
        self.jobs = MagicMock()
        self.jobs.heartbeat_source = AsyncMock(return_value=True)
        self.ingest = AsyncMock(
            side_effect=lambda *_a, **kw: IngestResult("queued", {"document_id": kw["thread_id"]})
        )
        self.remove = AsyncMock(return_value=True)
        self.process = AsyncMock(return_value=(1, 0))
        self.failure = AsyncMock()
        self.reads: list[str] = []

        @contextlib.asynccontextmanager
        async def _space_read(*, user_id: object, section: str) -> AsyncIterator[None]:
            self.reads.append(section)
            yield

        self.space_read = _space_read

    async def run(self, thread_ids: tuple[str, ...]) -> bool:
        with (
            patch.object(mail_sync, "get_db_context", self.session),
            patch.object(mail_sync, "RAGMailSourceRepository", return_value=self.source_repo),
            patch.object(mail_sync, "RAGDocumentRepository", return_value=self.doc_repo),
            patch.object(
                mail_sync,
                "gmail_client_or_none",
                AsyncMock(return_value=self.client if self.client_available else None),
            ),
            patch.object(mail_sync, "RAGJobsRepository", return_value=self.jobs),
            patch.object(mail_sync, "ingest_thread", self.ingest),
            patch.object(mail_sync, "remove_thread_document", self.remove),
            patch.object(mail_sync, "process_queued", self.process),
            patch.object(mail_sync, "record_source_failure", self.failure),
            patch.object(mail_sync, "space_read", self.space_read),
        ):
            return await mail_sync.restore_threads(self.source.id, uuid.uuid4(), thread_ids)

    def release(self) -> dict[str, Any]:
        """The values the source was released with."""
        return self.source_repo.update.await_args.args[1]


def _carrying(label: str) -> dict[str, Any]:
    return {"messages": [{"labelIds": [label, "INBOX"]}]}


async def test_each_lost_thread_is_read_again_by_its_id_and_rendered() -> None:
    harness = _Harness(threads={"old": _carrying(LABEL), "older": _carrying(LABEL)})

    assert await harness.run(("old", "older")) is True

    read = [call.args[0] for call in harness.client.get_thread.await_args_list]
    assert read == ["old", "older"]
    rendered = [call.kwargs["thread_id"] for call in harness.ingest.await_args_list]
    assert rendered == ["old", "older"]
    queued = harness.process.await_args.args[0]
    assert [kwargs["document_id"] for kwargs in queued] == ["old", "older"]
    release = harness.release()
    assert release["sync_status"] == RAGSourceSyncStatus.COMPLETED
    assert release["synced_thread_count"] == 2563  # read, never guessed
    assert release["lease_expires_at"] is None
    # The incremental pass resumes where it was: the anchor is not the restoration's.
    assert "last_history_id" not in release
    assert harness.reads == ["mail"]  # ONE consultation for the act
    harness.client.close.assert_awaited_once()


async def test_a_thread_that_left_the_label_is_removed_as_a_sync_would() -> None:
    harness = _Harness(threads={"moved": _carrying("Label_other")})

    assert await harness.run(("moved",)) is True

    harness.ingest.assert_not_awaited()
    assert harness.remove.await_args.kwargs["thread_id"] == "moved"


async def test_an_unreadable_thread_never_stops_the_pass() -> None:
    harness = _Harness(threads={"flaky": RuntimeError("gmail 500"), "fine": _carrying(LABEL)})

    with capture_logs() as logs:
        assert await harness.run(("flaky", "fine")) is False

    rendered = [call.kwargs["thread_id"] for call in harness.ingest.await_args_list]
    assert rendered == ["fine"]
    assert harness.release()["sync_status"] == RAGSourceSyncStatus.ERROR
    assert "last_history_id" not in harness.release()
    failed = [log for log in logs if log["event"] == "rag_mail_history_thread_failed"]
    # A fact, never the provider's message (ADR-317).
    assert [(log["thread_id"], log["error_type"]) for log in failed] == [("flaky", "RuntimeError")]
    assert all("error" not in log for log in failed)


async def test_the_lease_is_renewed_before_each_read() -> None:
    harness = _Harness(threads={"a": _carrying(LABEL), "b": _carrying(LABEL)})

    await harness.run(("a", "b"))

    assert harness.jobs.heartbeat_source.await_count == 2


async def test_a_source_unlinked_meanwhile_is_left_alone() -> None:
    harness = _Harness(threads={})
    harness.source_repo.get_by_id.return_value = None

    assert await harness.run(("old",)) is False

    harness.client.get_thread.assert_not_awaited()
    harness.source_repo.update.assert_not_awaited()


async def test_a_gmail_connector_turned_off_releases_the_source_and_says_why() -> None:
    harness = _Harness(threads={"old": _carrying(LABEL)}, client_available=False)

    assert await harness.run(("old",)) is False

    release = harness.release()
    assert release["sync_status"] == RAGSourceSyncStatus.ERROR
    assert release["lease_expires_at"] is None
    assert release["error_message"] == "Gmail connector not active"


async def test_a_failure_is_recorded_on_the_source_and_raised() -> None:
    harness = _Harness(threads={"old": _carrying(LABEL)})
    harness.process.side_effect = RuntimeError("embedding provider down")

    with pytest.raises(RuntimeError):
        await harness.run(("old",))

    harness.db.rollback.assert_awaited_once()
    harness.failure.assert_awaited_once()
    assert harness.failure.await_args.args[1] is harness.source
    harness.client.close.assert_awaited_once()
