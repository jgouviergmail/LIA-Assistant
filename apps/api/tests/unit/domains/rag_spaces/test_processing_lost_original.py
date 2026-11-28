"""A document whose original is gone is re-embedded from its stored passages (ADR-395).

Until 2026-11-19 a reindex re-read every original: a document whose file had
been erased with the container went to ``error`` (``file_missing``), and under a
same-dimension reindex its space could never flip to the new generation. The
passages the search reads are in PostgreSQL: encoding them again under the new
model keeps the document searchable — exactly the texts it already serves.
"""

from __future__ import annotations

from collections.abc import Iterator
from dataclasses import dataclass
from pathlib import Path
from unittest.mock import AsyncMock, MagicMock, patch
from uuid import uuid4

import pytest

from src.domains.rag_spaces.generations import EmbeddingGeneration
from src.domains.rag_spaces.models import RAGDocument, RAGDocumentErrorCode, RAGDocumentStatus
from src.domains.rag_spaces.processing import process_document

pytestmark = pytest.mark.unit

PASSAGES = ["The first passage the search already reads.", "And the second one."]


@dataclass(frozen=True)
class ProcessingHarness:
    """A real document and doubles at the database and provider boundaries."""

    document: RAGDocument
    doc_repo: AsyncMock
    chunk_repo: AsyncMock
    embeddings: AsyncMock
    mark_error: AsyncMock


@pytest.fixture
def harness(tmp_path: Path) -> Iterator[ProcessingHarness]:
    """Every collaborator of the pipeline, the storage root an EMPTY directory."""
    document = RAGDocument(
        id=uuid4(),
        user_id=uuid4(),
        space_id=uuid4(),
        status=RAGDocumentStatus.PENDING,
        filename="erased.pdf",
        original_filename="Prise de sang.PDF",
        content_type="application/pdf",
        source_type="upload",
        file_size=1024,
        embedding_model="old-generation-model",
    )
    db = AsyncMock()
    context = AsyncMock()
    context.__aenter__ = AsyncMock(return_value=db)
    context.__aexit__ = AsyncMock(return_value=False)
    doc_repo = AsyncMock()
    doc_repo.get_by_id.return_value = document
    chunk_repo = AsyncMock()
    chunk_repo.bulk_create_chunks.return_value = len(PASSAGES)
    chunk_repo.passages_of.return_value = list(PASSAGES)
    space_repo = AsyncMock()
    space_repo.get_serving_model.return_value = None
    embeddings = AsyncMock()
    embeddings.model_name = "new-generation-model"
    embeddings.output_dimensionality = 4
    generation_repo = AsyncMock()
    generation_repo.processing_target.return_value = (
        None,
        EmbeddingGeneration(model=embeddings.model_name, dimensions=4),
    )
    generation_repo.require_publication.return_value = None
    embeddings.aembed_documents.side_effect = lambda texts: [[0.5] * 4 for _ in texts]
    settings_double = MagicMock(
        rag_spaces_storage_path=str(tmp_path),
        rag_spaces_chunk_size=500,
        rag_spaces_chunk_overlap=50,
        rag_spaces_max_chunks_per_document=1000,
        rag_spaces_embedding_model="new-generation-model",
    )
    module = "src.domains.rag_spaces.processing"
    with (
        patch(f"{module}.get_db_context", return_value=context),
        patch("src.domains.rag_spaces.source_document_lease.get_db_context", return_value=context),
        patch("src.domains.rag_spaces.processing_admission.get_db_context", return_value=context),
        patch.multiple(
            "src.domains.rag_spaces.jobs_repository.RAGJobsRepository",
            claim_document=AsyncMock(return_value=True),
            heartbeat_document=AsyncMock(return_value=True),
            abandon_document=AsyncMock(return_value=None),
        ),
        patch(f"{module}.get_rag_embeddings", return_value=embeddings),
        patch(f"{module}.RAGGenerationRepository", return_value=generation_repo),
        patch(f"{module}.set_embedding_context"),
        patch(f"{module}.restore_embedding_context"),
        patch(f"{module}.settings", settings_double),
        patch("src.domains.rag_spaces.document_access.settings", settings_double),
        patch(f"{module}.rag_documents_processed_total"),
        patch(f"{module}.rag_document_processing_duration_seconds"),
        patch(f"{module}.rag_document_chunks_total"),
        patch(f"{module}.rag_document_upload_size_bytes"),
        patch(f"{module}.rag_embedding_tokens_total"),
        patch(f"{module}.billed_embedding_usage", return_value=(21, 0.0001)),
        patch(f"{module}.RAGDocumentRepository", return_value=doc_repo),
        patch(f"{module}.RAGChunkRepository", return_value=chunk_repo),
        patch(f"{module}.RAGSpaceRepository", return_value=space_repo),
        patch(f"{module}._mark_document_error", new_callable=AsyncMock) as mark_error,
    ):
        yield ProcessingHarness(document, doc_repo, chunk_repo, embeddings, mark_error)


async def _process(document: RAGDocument) -> bool:
    assert document.user_id is not None
    return await process_document(
        document_id=document.id,
        space_id=document.space_id,
        user_id=document.user_id,
        filename="erased.pdf",
        original_filename="Prise de sang.PDF",
        content_type="application/pdf",
    )


async def test_a_lost_original_is_reembedded_from_its_stored_passages(
    harness: ProcessingHarness,
) -> None:
    document = harness.document

    assert await _process(document) is True

    # The document's OWN generation is read, in reading order.
    harness.chunk_repo.passages_of.assert_awaited_once_with(document.id, "old-generation-model")
    harness.embeddings.aembed_documents.assert_awaited_once_with(PASSAGES)
    created = harness.chunk_repo.bulk_create_chunks.call_args[0][0]
    assert [chunk.content for chunk in created] == PASSAGES
    assert {chunk.embedding_model for chunk in created} == {"new-generation-model"}
    update = harness.doc_repo.update.call_args[0][1]
    assert update["status"] == RAGDocumentStatus.READY
    assert update["chunk_count"] == len(PASSAGES)
    harness.mark_error.assert_not_awaited()


async def test_a_lost_original_without_passages_is_said_missing(harness: ProcessingHarness) -> None:
    harness.chunk_repo.passages_of.return_value = []

    assert await _process(harness.document) is False

    harness.mark_error.assert_awaited_once()
    assert harness.mark_error.call_args.kwargs["code"] is RAGDocumentErrorCode.FILE_MISSING
    harness.embeddings.aembed_documents.assert_not_awaited()
