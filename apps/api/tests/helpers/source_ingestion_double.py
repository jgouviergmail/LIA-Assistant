"""A queued-document boundary for sync ordering tests; real storage is tested on PostgreSQL."""

from uuid import UUID, uuid4

import pytest
from sqlalchemy.ext.asyncio import AsyncSession

from src.domains.rag_spaces import drive_ingest
from src.domains.rag_spaces.drive_ingest import DocumentProcessingArgs
from src.domains.rag_spaces.models import RAGDocument
from src.domains.rag_spaces.repository import RAGDocumentRepository


@pytest.fixture
def queued_ingestion_double(monkeypatch: pytest.MonkeyPatch) -> None:
    """Keep provider traversal and processing ordering real, substituting only storage."""

    def repository(db: AsyncSession) -> RAGDocumentRepository:
        """Both existing-document reads and fake creation use the fixture's SQL boundary."""
        return RAGDocumentRepository(db)

    async def queue(
        db: AsyncSession,
        *,
        space_id: UUID,
        user_id: UUID,
        content: bytes,
        extension: str,
        original_name: str,
        content_type: str,
        source_fields: dict[str, object],
        replaces: RAGDocument | None = None,
    ) -> DocumentProcessingArgs:
        assert replaces is None, "Replacement continuity belongs to the database suite"
        filename = f"{uuid4().hex}{extension}"
        document = await RAGDocumentRepository(db).create(
            {
                "space_id": space_id,
                "user_id": user_id,
                "filename": filename,
                "original_filename": original_name,
                "file_size": len(content),
                "content_type": content_type,
                **source_fields,
            }
        )
        return DocumentProcessingArgs(
            document_id=document.id,
            space_id=space_id,
            user_id=user_id,
            filename=filename,
            original_filename=original_name,
            content_type=content_type,
        )

    monkeypatch.setattr(drive_ingest, "create_pending_document", queue)
    monkeypatch.setattr(drive_ingest, "RAGDocumentRepository", repository)
