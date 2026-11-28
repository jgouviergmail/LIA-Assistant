"""A partial incremental pass preserves the cursor needed to retry its missing work."""

from unittest.mock import AsyncMock, MagicMock
from uuid import uuid4

import pytest

from src.core.exceptions import ConnectorAPIError
from src.domains.rag_spaces import mail_sync
from src.domains.rag_spaces.drive_ingest import IngestResult
from src.domains.rag_spaces.models import RAGMailSource
from tests.helpers.source_worker_sql import source_worker_sql_stub as source_worker_sql_stub

pytestmark = pytest.mark.unit


@pytest.mark.usefixtures("source_worker_sql_stub")
@pytest.mark.parametrize("failure", ["read", "ingest", "embedding"])
async def test_a_partial_pass_keeps_its_anchor_and_does_not_claim_completion(
    monkeypatch: pytest.MonkeyPatch, failure: str
) -> None:
    source = RAGMailSource(
        id=uuid4(),
        user_id=uuid4(),
        space_id=uuid4(),
        label_id="kept",
        label_name="Kept",
        last_history_id=10,
        sync_status="syncing",
    )
    records = [
        {
            "labelsAdded": [
                {"message": {"threadId": key}, "labelIds": ["kept"]}
                for key in ("a-failed", "b-good")
            ]
        }
    ]
    monkeypatch.setattr(mail_sync, "_history_pages", AsyncMock(return_value=(records, 20)))
    documents = MagicMock()
    documents.get_mail_thread_ids_for_source = AsyncMock(return_value=set())
    documents.count_ready_mail_documents = AsyncMock(return_value=1)
    sources = MagicMock()
    sources.update = AsyncMock()
    jobs = MagicMock()
    jobs.heartbeat_source = AsyncMock(return_value=True)
    monkeypatch.setattr(mail_sync, "RAGDocumentRepository", lambda db: documents)
    monkeypatch.setattr(mail_sync, "RAGMailSourceRepository", lambda db: sources)
    monkeypatch.setattr(mail_sync, "RAGJobsRepository", lambda db: jobs)
    thread = {"messages": [{"labelIds": ["kept"]}]}
    client = MagicMock()
    client.get_thread = AsyncMock(
        side_effect=[
            OSError("controlled read refusal") if failure == "read" else thread,
            thread,
        ]
    )
    queued = IngestResult("queued", {"document_id": uuid4()})
    ingest = AsyncMock(
        side_effect=([IngestResult("failed"), queued] if failure == "ingest" else [queued, queued])
    )
    process = AsyncMock(return_value=(1, int(failure == "embedding")))
    monkeypatch.setattr(mail_sync, "ingest_thread", ingest)
    monkeypatch.setattr(mail_sync, "process_queued", process)

    outcome = await mail_sync.apply_history(AsyncMock(), client, source, user_id=source.user_id)

    assert outcome == "error"
    assert client.get_thread.await_count == 2
    process.assert_awaited_once()
    update = sources.update.await_args
    assert update is not None
    assert update.args[1]["sync_status"] == "error"
    assert "last_history_id" not in update.args[1]
    assert source.last_history_id == 10


@pytest.mark.parametrize("status", [401, 403, 429, 500, 503])
async def test_only_an_expired_history_anchor_allows_a_full_mailbox_resync(
    monkeypatch: pytest.MonkeyPatch, status: int
) -> None:
    source = RAGMailSource(id=uuid4(), user_id=uuid4(), last_history_id=10)
    error = ConnectorAPIError(connector_type="google_gmail", status_code=status, detail="refused")
    monkeypatch.setattr(mail_sync, "_history_pages", AsyncMock(side_effect=error))

    with pytest.raises(ConnectorAPIError) as caught:
        await mail_sync.apply_history(AsyncMock(), MagicMock(), source, user_id=source.user_id)

    assert caught.value is error
