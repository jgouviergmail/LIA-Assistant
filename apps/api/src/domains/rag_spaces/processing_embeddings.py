"""Owned embedding batches: validate source authority, release SQL, then await the provider."""

from collections.abc import Awaitable, Callable
from functools import partial
from uuid import UUID

from sqlalchemy.ext.asyncio import AsyncSession

from src.domains.rag_spaces.bookmark_processing_guard import require_bookmark_processing
from src.domains.rag_spaces.models import RAGDocument, RAGDocumentSourceType
from src.domains.rag_spaces.publication import DocumentPublication
from src.domains.rag_spaces.source_worker_runtime import source_worker_external
from src.infrastructure.llm.gemini_embeddings import GeminiRetrievalEmbeddings


async def embed_passages(
    db: AsyncSession,
    document: RAGDocument,
    user_id: UUID,
    texts: list[str],
    embeddings: GeminiRetrievalEmbeddings,
    *,
    batch_size: int,
    worker_id: str | None,
    renewal: Callable[[], Awaitable[None]],
    publication: DocumentPublication | None,
) -> list[list[float]]:
    """Revalidate each paid batch, commit its reads, then wait under the live job lease."""
    vectors: list[list[float]] = []
    for start in range(0, len(texts), batch_size):
        if document.source_type == RAGDocumentSourceType.BOOKMARK:
            await require_bookmark_processing(
                db,
                document.id,
                user_id,
                document.space_id,
                worker_id=worker_id,
            )
        if publication is not None:
            await publication.validate(db)
        await db.commit()
        batch = texts[start : start + batch_size]
        vectors.extend(
            await source_worker_external(
                partial(embeddings.aembed_documents, batch), renewal=renewal
            )
        )
    return vectors
