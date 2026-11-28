"""An updated Drive file is not discarded while its replacement download is uncertain."""

from datetime import UTC, datetime
from unittest.mock import AsyncMock, MagicMock, patch
from uuid import uuid4

import pytest

from src.domains.rag_spaces import drive_ingest

pytestmark = pytest.mark.unit


@pytest.mark.parametrize("download", ["failed", "empty"])
async def test_replacement_download_does_not_remove_the_old_indexed_document(download):
    existing = MagicMock(drive_modified_time=datetime(2026, 9, 1, tzinfo=UTC))
    repository = MagicMock()
    repository.get_by_drive_file_id = AsyncMock(return_value=existing)
    repository.count_for_space = AsyncMock(return_value=0)
    fetch = (
        AsyncMock(side_effect=OSError("controlled provider failure"))
        if download == "failed"
        else AsyncMock(return_value=(b"", ".pdf", "application/pdf"))
    )
    with (
        patch.object(drive_ingest, "RAGDocumentRepository", return_value=repository),
        patch.object(drive_ingest, "_download", fetch),
        patch.object(drive_ingest, "discard_document", AsyncMock()) as discard,
        patch.object(drive_ingest, "create_pending_document", AsyncMock()) as create,
    ):
        result = await drive_ingest.ingest_drive_file(
            AsyncMock(),
            object(),
            space_id=uuid4(),
            source_id=uuid4(),
            user_id=uuid4(),
            drive_file={
                "id": "existing",
                "name": "Current.pdf",
                "mimeType": "application/pdf",
                "modifiedTime": "2026-10-01T00:00:00Z",
            },
        )
    assert result.outcome == ("failed" if download == "failed" else "skipped")
    discard.assert_not_awaited()
    create.assert_not_awaited()


def _current_file() -> dict[str, str]:
    return {
        "id": "existing",
        "name": "Current.pdf",
        "mimeType": "application/pdf",
        "modifiedTime": "2026-10-01T00:00:00Z",
    }


def _existing(stamp: datetime, content_type: str = "application/pdf") -> MagicMock:
    existing = MagicMock(status="ready", drive_modified_time=stamp, content_type=content_type)
    existing.id = uuid4()
    return existing


@pytest.mark.parametrize("present", [True, False])
async def test_a_current_file_whose_original_was_lost_gets_it_back_in_place(present):
    """ADR-395: same stamps, the stored file gone — written back under its own name.

    The row and its passages are what the search serves: no new document, nothing
    embedded again, no moment when the file's document is not there.
    """
    existing = _existing(datetime(2026, 10, 1, tzinfo=UTC))
    repository = MagicMock()
    repository.get_by_drive_file_id = AsyncMock(return_value=existing)
    repository.count_for_space = AsyncMock(return_value=0)

    async def presence(documents):
        return {document.id: present for document in documents}

    with (
        patch.object(drive_ingest, "RAGDocumentRepository", return_value=repository),
        patch.object(drive_ingest, "originals_present", presence),
        patch.object(
            drive_ingest, "_download", AsyncMock(return_value=(b"%PDF", ".pdf", "application/pdf"))
        ) as fetch,
        patch.object(drive_ingest, "restore_in_place", AsyncMock()) as restore,
        patch.object(drive_ingest, "discard_document", AsyncMock()) as discard,
        patch.object(drive_ingest, "create_pending_document", AsyncMock()) as create,
    ):
        result = await drive_ingest.ingest_drive_file(
            AsyncMock(),
            object(),
            space_id=uuid4(),
            source_id=uuid4(),
            user_id=uuid4(),
            drive_file=_current_file(),
        )

    assert result.outcome == ("skipped" if present else "restored")
    assert fetch.await_count == (0 if present else 1)
    assert restore.await_count == (0 if present else 1)
    if not present:
        assert restore.await_args.args[1] is existing
        assert restore.await_args.args[2] == b"%PDF"
    discard.assert_not_awaited()
    create.assert_not_awaited()


async def test_a_changed_file_stages_a_revision_without_retiring_the_serving_copy() -> None:
    existing = _existing(datetime(2026, 9, 1, tzinfo=UTC))  # older than Drive's stamp
    repository = MagicMock()
    repository.get_by_drive_file_id = AsyncMock(return_value=existing)
    repository.count_for_space = AsyncMock(return_value=0)
    create = AsyncMock(return_value={"document_id": existing.id})
    discard = AsyncMock()

    with (
        patch.object(drive_ingest, "RAGDocumentRepository", return_value=repository),
        patch.object(
            drive_ingest, "_download", AsyncMock(return_value=(b"%PDF", ".pdf", "application/pdf"))
        ),
        patch.object(drive_ingest, "create_pending_document", create),
        patch.object(drive_ingest, "discard_document", discard),
    ):
        result = await drive_ingest.ingest_drive_file(
            AsyncMock(),
            object(),
            space_id=uuid4(),
            source_id=uuid4(),
            user_id=uuid4(),
            drive_file=_current_file(),
        )

    assert result.outcome == "queued"
    create.assert_awaited_once()
    assert create.await_args.kwargs["replaces"] is existing
    assert create.await_args.kwargs["content"] == b"%PDF"
    discard.assert_not_awaited()


async def test_a_replacement_that_cannot_be_created_keeps_the_old_document():
    """Retiring first left a changed file with no document at all, its passages gone."""
    existing = _existing(datetime(2026, 9, 1, tzinfo=UTC))
    repository = MagicMock()
    repository.get_by_drive_file_id = AsyncMock(return_value=existing)
    repository.count_for_space = AsyncMock(return_value=0)
    with (
        patch.object(drive_ingest, "RAGDocumentRepository", return_value=repository),
        patch.object(
            drive_ingest, "_download", AsyncMock(return_value=(b"%PDF", ".pdf", "application/pdf"))
        ),
        patch.object(
            drive_ingest,
            "create_pending_document",
            AsyncMock(side_effect=OSError("controlled disk failure")),
        ),
        patch.object(drive_ingest, "discard_document", AsyncMock()) as discard,
    ):
        result = await drive_ingest.ingest_drive_file(
            AsyncMock(),
            object(),
            space_id=uuid4(),
            source_id=uuid4(),
            user_id=uuid4(),
            drive_file=_current_file(),
        )

    assert result.outcome == "failed"
    discard.assert_not_awaited()


async def test_a_lost_original_exported_in_another_format_is_replaced_not_overwritten():
    """An export rule that moved between releases: never PDF bytes under a .docx name."""
    existing = _existing(
        datetime(2026, 10, 1, tzinfo=UTC),
        content_type="application/vnd.openxmlformats-officedocument.wordprocessingml.document",
    )
    repository = MagicMock()
    repository.get_by_drive_file_id = AsyncMock(return_value=existing)
    repository.count_for_space = AsyncMock(return_value=0)

    async def lost(documents):
        return {document.id: False for document in documents}

    with (
        patch.object(drive_ingest, "RAGDocumentRepository", return_value=repository),
        patch.object(drive_ingest, "originals_present", lost),
        patch.object(
            drive_ingest, "_download", AsyncMock(return_value=(b"%PDF", ".pdf", "application/pdf"))
        ),
        patch.object(drive_ingest, "restore_in_place", AsyncMock()) as restore,
        patch.object(drive_ingest, "discard_document", AsyncMock()) as discard,
        patch.object(
            drive_ingest,
            "create_pending_document",
            AsyncMock(return_value={"document_id": uuid4()}),
        ) as create,
    ):
        result = await drive_ingest.ingest_drive_file(
            AsyncMock(),
            object(),
            space_id=uuid4(),
            source_id=uuid4(),
            user_id=uuid4(),
            drive_file=_current_file(),
        )

    assert result.outcome == "queued"
    restore.assert_not_awaited()
    create.assert_awaited_once()
    assert create.await_args.kwargs["replaces"] is existing
    assert create.await_args.kwargs["content_type"] == "application/pdf"
    discard.assert_not_awaited()
