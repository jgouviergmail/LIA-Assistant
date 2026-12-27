"""
Service layer for the Memories domain.

Handles CRUD operations with automatic embedding generation and
char_count computation. Used by:
- Memory extraction pipeline (background create/update/delete)
- Memory API router (manual CRUD)
- Memory cleanup scheduler (delete)

Follows the same pattern as JournalService:
- Constructor receives AsyncSession and creates repository
- Embedding auto-generated on create and re-generated on content change
- Structured logging on all operations

Phase: v1.14.0 — Memory migration to PostgreSQL custom
Created: 2026-03-30
"""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Any
from uuid import UUID

from sqlalchemy.ext.asyncio import AsyncSession

from src.domains.memories.models import Memory
from src.domains.memories.prepared_embeddings import MemoryEmbedder
from src.domains.memories.protection import PINNED_AT_CREATION, pin_after_correction, pin_for
from src.domains.memories.repository import MemoryRepository
from src.domains.memories.schemas import MemoryCreate, MemoryStored, MemoryUpdate
from src.infrastructure.observability.logging import get_logger

logger = get_logger(__name__)


def preview_memory_update(memory: Memory, changes: MemoryUpdate) -> MemoryStored:
    """Project a sparse UI delta without mutating the source or preparing vectors.

    The stored row is read, never judged: what the delta adds was held to the write
    bounds by ``MemoryUpdate``, and a row past them must stay correctable.
    """
    current = {
        "content": memory.content,
        "category": memory.category,
        "emotional_weight": memory.emotional_weight,
        "trigger_topic": memory.trigger_topic,
        "usage_nuance": memory.usage_nuance,
        "importance": memory.importance,
    }
    return MemoryStored.model_validate(current | changes.model_dump(exclude_none=True))


# =============================================================================
# Embedding Helpers
# =============================================================================


async def _generate_document_embedding(text: str) -> list[float] | None:
    """Generate embedding for document storage (task_type=RETRIEVAL_DOCUMENT).

    Uses GeminiRetrievalEmbeddings which automatically applies
    task_type=RETRIEVAL_DOCUMENT via aembed_documents.

    Returns None on failure (graceful degradation — memory works
    without embedding but won't appear in semantic search).

    Args:
        text: Text to embed for storage.

    Returns:
        1536-dim float vector, or None on error.
    """
    try:
        from src.infrastructure.llm.memory_embeddings import get_memory_embeddings

        embeddings = get_memory_embeddings()
        results = await embeddings.aembed_documents([text])
        return results[0] if results else None
    except Exception as e:
        logger.warning(
            "memory_embedding_generation_failed",
            error=str(e),
            error_type=type(e).__name__,
            text_length=len(text),
        )
        return None


async def generate_document_embeddings(texts: list[str]) -> list[list[float]]:
    """Embed several texts for storage in ONE provider call, or fail.

    The batch door of an import. Unlike :func:`_generate_document_embedding` it does not
    degrade: one memory stored without its vector is a memory search misses, several
    hundred are an import that looks done and is not. A failed call is raised, and the
    import writes nothing.

    Args:
        texts: The texts to embed, at most what one provider request carries.

    Returns:
        One vector per text, in the same order.

    Raises:
        ValueError: The provider answered another number of vectors than texts.
    """
    from src.infrastructure.llm.memory_embeddings import get_memory_embeddings

    vectors = await get_memory_embeddings().aembed_documents(texts)
    if len(vectors) != len(texts):
        raise ValueError(f"{len(vectors)} vectors answered for {len(texts)} texts")
    return vectors


async def _generate_dual_embeddings(
    content: str,
    trigger_topic: str,
) -> tuple[list[float] | None, list[float] | None]:
    """Generate separate embeddings for content and trigger_topic.

    Restores the multi-vector strategy from the old LangGraph store
    where content and trigger_topic were indexed as separate vectors.
    This prevents signal dilution when searching for keyword-level
    matches (e.g., "ma femme" matching trigger_topic "femme épouse famille").

    Both calls go through GeminiRetrievalEmbeddings which tracks tokens
    and costs automatically (Prometheus + DB persistence).

    Args:
        content: Memory content text (first-person formulation).
        trigger_topic: Keyword trigger for this memory.

    Returns:
        Tuple of (content_embedding, keyword_embedding).
        keyword_embedding is None if trigger_topic is empty.
    """
    content_embedding = await _generate_document_embedding(content)

    keyword_embedding: list[float] | None = None
    if trigger_topic and trigger_topic.strip():
        keyword_embedding = await _generate_document_embedding(trigger_topic)

    return content_embedding, keyword_embedding


def embedding_texts(
    memory: Memory, content: str | None, trigger_topic: str | None
) -> tuple[str, str] | None:
    """The texts an update embeds, or None when it keeps the row's vectors.

    A memory's vectors are computed from its content and its trigger topic: an update
    changing neither keeps them. ``None`` leaves a field as it is, as in a PATCH.

    Args:
        memory: The row before the update.
        content: The new content, or None.
        trigger_topic: The new trigger topic, or None.

    Returns:
        The content and the trigger topic to embed, or None.
    """
    texts = (
        memory.content if content is None else content,
        memory.trigger_topic if trigger_topic is None else trigger_topic,
    )
    return None if texts == (memory.content, memory.trigger_topic) else texts


# =============================================================================
# Memory Service
# =============================================================================


class MemoryService:
    """Business logic for memory management.

    Handles CRUD operations with automatic char_count computation
    and embedding generation. Same pattern as JournalService.
    """

    def __init__(self, db: AsyncSession, *, embedder: MemoryEmbedder | None = None) -> None:
        """Initialize service with database session.

        Args:
            db: AsyncSession for database operations.
        """
        self.db = db
        self._embedder = embedder
        self.repo = MemoryRepository(db)

    # =========================================================================
    # Create
    # =========================================================================

    async def create_from_management(
        self, user_id: UUID, data: MemoryCreate, *, memory_id: UUID | None = None
    ) -> Memory:
        """One mapping from UI configuration to the existing creation business rules."""
        return await self.create_memory(
            user_id=user_id,
            content=data.content,
            category=data.category,
            emotional_weight=data.emotional_weight,
            trigger_topic=data.trigger_topic,
            usage_nuance=data.usage_nuance,
            importance=data.importance,
            memory_id=memory_id,
        )

    async def create_memory(
        self,
        user_id: UUID,
        content: str,
        category: str,
        emotional_weight: int = 0,
        trigger_topic: str = "",
        usage_nuance: str = "",
        importance: float = 0.7,
        context_biometric: dict[str, Any] | None = None,
        *,
        memory_id: UUID | None = None,
        pinned: bool = PINNED_AT_CREATION,
    ) -> Memory:
        """Create a new memory with auto-generated embedding.

        The only constructor of a memory row: every creation is pinned unless its
        caller carries a pin of its own (a correction keeps its predecessor's or takes
        one, the extraction passes the lifetime it read), and a directive is pinned
        whatever the caller carries (ADR-415).

        Args:
            user_id: Owner user UUID.
            content: Memory text (first-person, bounded by the write schemas).
            category: Memory category (preference, personal, etc.).
            emotional_weight: Emotional intensity (-10 to +10).
            trigger_topic: Keyword trigger for search.
            usage_nuance: How the assistant should use this info.
            importance: Importance score (0.0 to 1.0).
            context_biometric: Optional Health Metrics snapshot (v1.17.2).
                Only supplied by the memory extractor when the user has
                opted into Health Metrics assistant integrations AND the
                memory carries a significant emotional weight.
            memory_id: The identity the caller decided, or None for a new one.
            pinned: The creation pin (ADR-405); a correction passes the one
                ``pin_after_correction`` reads.

        Returns:
            Created Memory with embedding.
        """
        char_count = len(content)

        # Generate dual embeddings: content + trigger_topic separately
        embedding, keyword_embedding = await (self._embedder or _generate_dual_embeddings)(
            content, trigger_topic
        )

        memory = Memory(
            id=memory_id,
            user_id=user_id,
            content=content,
            category=category,
            pinned=pin_for(category, pinned),
            emotional_weight=emotional_weight,
            trigger_topic=trigger_topic,
            usage_nuance=usage_nuance,
            importance=importance,
            embedding=embedding,
            keyword_embedding=keyword_embedding,
            char_count=char_count,
            context_biometric=context_biometric,
        )

        created = await self.repo.create(memory)

        logger.info(
            "memory_created",
            user_id=str(user_id),
            memory_id=str(created.id),
            category=category,
            char_count=char_count,
            pinned=created.pinned,
            has_embedding=embedding is not None,
        )

        return created

    # =========================================================================
    # Update
    # =========================================================================

    async def invalidate_memory(self, memory: Memory) -> Memory:
        """Soft-delete an obsolete fact without a successor (Lot 2-B1).

        The row leaves the active set (``invalidated_at``) but keeps
        existing — automated corrections never destroy history. Manual
        API deletion keeps its hard-delete semantics elsewhere. A pinned
        memory or a directive is retired like any other: the pin protects
        from forgetting only (ADR-405).

        Args:
            memory: The fact to invalidate.

        Returns:
            The invalidated memory.
        """
        memory.invalidated_at = datetime.now(UTC)
        updated = await self.repo.update(memory)
        logger.info(
            "memory_invalidated",
            memory_id=str(memory.id),
            user_id=str(memory.user_id),
            category=memory.category,
        )
        return updated

    async def supersede_with_update(
        self,
        memory: Memory,
        content: str | None = None,
        category: str | None = None,
        emotional_weight: int | None = None,
        trigger_topic: str | None = None,
        usage_nuance: str | None = None,
        importance: float | None = None,
        lasting: bool | None = None,
    ) -> Memory:
        """Replace a fact with a successor, preserving the old row (Lot 2-B1).

        A NEW row carries the updated fields (missing ones inherited from
        the superseded row, embeddings regenerated); the old row leaves
        the active set and points at its successor. This is the automated
        counterpart of ``update_memory`` (which stays in-place for manual
        API edits).

        Args:
            memory: The fact being replaced.
            content: New content (None inherits).
            category: New category (None inherits).
            emotional_weight: New emotional weight (None inherits).
            trigger_topic: New trigger topic (None inherits).
            usage_nuance: New usage nuance (None inherits).
            importance: New importance (None inherits).
            lasting: What was read of the new content (True lasting, False passing, None
                when nothing was): a lasting one pins a passing fact's successor.

        Returns:
            The successor memory, carrying the superseded row's pin or a new one, never
            less (``pin_after_correction``, ADR-415).

        Raises:
            ValueError: On an already invalidated memory (stale write) — a
                contract breach.
        """
        if memory.invalidated_at is not None:
            raise ValueError(f"memory {memory.id} is already invalidated (stale write)")
        successor = await self.create_memory(
            user_id=memory.user_id,
            content=content if content is not None else memory.content,
            category=category if category is not None else memory.category,
            emotional_weight=(
                emotional_weight if emotional_weight is not None else memory.emotional_weight
            ),
            trigger_topic=(trigger_topic if trigger_topic is not None else memory.trigger_topic),
            usage_nuance=usage_nuance if usage_nuance is not None else memory.usage_nuance,
            importance=importance if importance is not None else memory.importance,
            pinned=pin_after_correction(memory.pinned, lasting),
        )
        memory.invalidated_at = datetime.now(UTC)
        memory.superseded_by_id = successor.id
        await self.repo.update(memory)
        logger.info(
            "memory_superseded",
            memory_id=str(memory.id),
            successor_id=str(successor.id),
            user_id=str(memory.user_id),
            category=successor.category,
        )
        return successor

    async def update_from_management(self, memory: Memory, data: MemoryUpdate) -> Memory:
        """Keep UI and native sparse update semantics on the same typed source seam."""
        return await self.update_memory(
            memory,
            content=data.content,
            category=data.category,
            emotional_weight=data.emotional_weight,
            trigger_topic=data.trigger_topic,
            usage_nuance=data.usage_nuance,
            importance=data.importance,
        )

    async def update_memory(
        self,
        memory: Memory,
        content: str | None = None,
        category: str | None = None,
        emotional_weight: int | None = None,
        trigger_topic: str | None = None,
        usage_nuance: str | None = None,
        importance: float | None = None,
    ) -> Memory:
        """Update a memory. Re-embeds if content or trigger_topic changed.

        Only updates fields that are provided (not None). Mirrors the
        PATCH semantics of the API.

        Args:
            memory: Existing Memory instance to update.
            content: New content (triggers re-embedding).
            category: New category.
            emotional_weight: New emotional weight.
            trigger_topic: New trigger topic (triggers re-embedding).
            usage_nuance: New usage nuance.
            importance: New importance score.

        Returns:
            Updated Memory.
        """
        texts = embedding_texts(memory, content, trigger_topic)
        # What the consolidation compares: an edit of it is another candidate (ADR-405).
        compared = (memory.content, memory.category, memory.emotional_weight)

        if content is not None and content != memory.content:
            memory.content = content
            memory.char_count = len(content)

        if category is not None:
            memory.category = category
            # A fact edited into a directive takes the pin every directive holds.
            memory.pinned = pin_for(category, memory.pinned)

        if emotional_weight is not None:
            memory.emotional_weight = emotional_weight

        if trigger_topic is not None and trigger_topic != memory.trigger_topic:
            memory.trigger_topic = trigger_topic

        if usage_nuance is not None:
            memory.usage_nuance = usage_nuance

        if importance is not None:
            memory.importance = importance

        if texts is not None:
            memory.embedding, memory.keyword_embedding = await (
                self._embedder or _generate_dual_embeddings
            )(*texts)

        if (memory.content, memory.category, memory.emotional_weight) != compared:
            memory.consolidation_checked_at = None

        updated = await self.repo.update(memory)

        logger.info(
            "memory_updated",
            memory_id=str(memory.id),
            content_changed=texts is not None,
            re_embedded=texts is not None,
        )

        return updated

    # =========================================================================
    # Delete
    # =========================================================================

    async def delete_memory(self, memory: Memory) -> None:
        """Delete a memory.

        Args:
            memory: Memory instance to delete.
        """
        memory_id = str(memory.id)
        category = memory.category
        await self.repo.delete(memory)

        logger.info(
            "memory_deleted",
            memory_id=memory_id,
            category=category,
        )
