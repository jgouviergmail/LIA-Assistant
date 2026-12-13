"""
SQLAlchemy models for the Memories domain.

Models:
- Memory: Long-term user memory with pgvector semantic embedding

Enums:
- MemoryCategory: Memory classification categories (6 types)

Replaces LangGraph AsyncPostgresStore for memory storage. The store
remains in use for tool context, heartbeat context, and future documents.

Phase: v1.14.0 — Memory migration to PostgreSQL custom
Created: 2026-03-30
"""

from __future__ import annotations

import uuid
from datetime import datetime
from enum import Enum
from typing import TYPE_CHECKING, Any, Literal

from pgvector.sqlalchemy import Vector
from sqlalchemy import Boolean, DateTime, Float, ForeignKey, Index, Integer, String, Text
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from src.core.constants import MEMORY_TRIGGER_TOPIC_MAX_CHARS, MEMORY_USAGE_NUANCE_MAX_CHARS
from src.infrastructure.database.models import BaseModel

if TYPE_CHECKING:
    from src.domains.users.models import User


# Embedding dimensions: Gemini gemini-embedding-001
MEMORY_EMBEDDING_DIMENSIONS = 1536


class MemoryCategory(str, Enum):
    """Classification categories for user memories.

    Categories determine how memories are prioritized in the psychological
    profile and influence the emotional state computation:
    - sensitivity: Highest priority (trauma, pain, conflicts)
    - relationship: People and connections
    - preference: Likes, dislikes, tastes
    - personal: Identity, job, location
    - pattern: Recurring behaviors, habits
    - event: Significant past or future events
    """

    PREFERENCE = "preference"
    PERSONAL = "personal"
    RELATIONSHIP = "relationship"
    EVENT = "event"
    PATTERN = "pattern"
    SENSITIVITY = "sensitivity"
    # Lot 3-B2 (evolution program): rules about HOW the assistant should
    # work for this user (explicit corrections, standing instructions) —
    # procedural memory, injected as binding directives.
    PROCEDURAL = "procedural"


#: The parts of the memory screen that are memories, from the strongest to the weakest
#: (ADR-415): the person's rules and directives, the facts that last, the facts that pass.
MemoryPart = Literal["directives", "lasting", "passing"]


class Memory(BaseModel):
    """Long-term user memory with semantic embedding.

    Stores factual information about the user extracted from conversations
    by the memory extraction pipeline. Memories are formulated in first
    person (user's perspective) for optimal semantic search matching.

    Semantic search via pgvector cosine distance enables:
    - Injection: relevant memories added to response/planner prompts
    - Extraction dedup: avoid creating duplicate memories
    - Reference resolution: "my wife" → "Jane Smith" via relationship memories

    Attributes:
        user_id: Owner user (memories are per-user, isolated by FK)
        content: Memory text in first person (atomic fact, MEMORY_CONTENT_MAX_CHARS at most)
        category: Classification type (preference, personal, relationship, etc.)
        emotional_weight: Emotional intensity (-10 trauma to +10 joy)
        trigger_topic: Keyword that activates this memory in search
        usage_nuance: Guidance for how the assistant should use this info
        importance: Absolute importance score (0.0 to 1.0)
        usage_count: Times recalled: given to the model by a search (ADR-415)
        last_accessed_at: The instant a passing fact's count of days starts from
        pinned: The memory lasts: protected from forgetting and from nothing else,
            maintenance still corrects, retires and merges it (ADR-405). Decided at
            birth, always True for a directive, and the person changes a fact's
            (ADR-415)
        consolidation_checked_at: When the daily consolidation last compared it with
            its near-duplicates; NULL = to compare
        forgotten: It left the active set because nothing recalled it in time
        embedding: pgvector 1536-dim for cosine distance search
        char_count: Content length for statistics
    """

    __tablename__ = "memories"

    # Foreign key
    user_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("users.id", ondelete="CASCADE"),
        nullable=False,
    )

    # Content (atomic fact, first-person formulation). The column is unbounded on
    # purpose: MEMORY_CONTENT_MAX_CHARS is a setting, enforced by the write schemas.
    content: Mapped[str] = mapped_column(
        Text(),
        nullable=False,
    )
    category: Mapped[str] = mapped_column(
        String(20),
        nullable=False,
    )

    # Qualification
    emotional_weight: Mapped[int] = mapped_column(
        Integer(),
        nullable=False,
        default=0,
        server_default="0",
    )
    trigger_topic: Mapped[str] = mapped_column(
        String(MEMORY_TRIGGER_TOPIC_MAX_CHARS),
        nullable=False,
        default="",
        server_default="",
    )
    usage_nuance: Mapped[str] = mapped_column(
        String(MEMORY_USAGE_NUANCE_MAX_CHARS),
        nullable=False,
        default="",
        server_default="",
    )
    importance: Mapped[float] = mapped_column(
        Float(),
        nullable=False,
        default=0.7,
        server_default="0.7",
    )

    # Phase 6: Lifecycle tracking
    usage_count: Mapped[int] = mapped_column(
        Integer(),
        nullable=False,
        default=0,
        server_default="0",
    )
    # ADR-415: the instant a passing fact's count of days starts from — its last
    # recall, its restore from the trail, or its owner switching memory back on.
    # NULL = never recalled: the count then starts at ``created_at``.
    last_accessed_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
    )
    pinned: Mapped[bool] = mapped_column(
        Boolean(),
        nullable=False,
        default=False,
        server_default="false",
    )
    # ADR-405: when the daily consolidation last compared this memory with its
    # near-duplicates; NULL = to compare (created, imported, a successor, or edited
    # since). A run reads only the rows not yet compared, so its cost follows what
    # changed, never the square of a store that no longer shrinks by itself.
    consolidation_checked_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
        comment=(
            "When the daily consolidation last compared this memory with its neighbours; "
            "NULL = to compare."
        ),
    )

    # Semantic embeddings (Gemini gemini-embedding-001: 1536 dims)
    # embedding: content text only (main semantic match)
    # keyword_embedding: trigger_topic keywords only (keyword-level match)
    # Search uses LEAST(dist_content, dist_keyword) for best match,
    # restoring the multi-vector strategy from the old LangGraph store.
    embedding: Mapped[list[float] | None] = mapped_column(
        Vector(MEMORY_EMBEDDING_DIMENSIONS),
        nullable=True,
    )
    keyword_embedding: Mapped[list[float] | None] = mapped_column(
        Vector(MEMORY_EMBEDDING_DIMENSIONS),
        nullable=True,
    )

    # Size tracking
    char_count: Mapped[int] = mapped_column(
        Integer(),
        nullable=False,
        default=0,
        server_default="0",
    )

    # Health Metrics biometric context (v1.17.2) — optional JSONB blob
    # attached at extraction time when the user has opted into Health
    # Metrics assistant integrations AND the extracted memory carries a
    # significant emotional weight. Only stores deltas/trends/events —
    # never raw sensor values (privacy + right-to-be-forgotten friendly).
    context_biometric: Mapped[dict[str, Any] | None] = mapped_column(
        JSONB(none_as_null=True),
        nullable=True,
    )

    # Temporal supersession trail (Lot 2-B1, ADR-235): an AUTOMATED
    # correction (extraction update/delete, consolidation merge) never
    # destroys history — the old fact leaves the active set and, when a
    # successor exists, points at it. Manual API edits stay in-place: a
    # user correction is an authority, not an evolution.
    invalidated_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
        comment="When the fact left the active set; NULL = active.",
    )
    superseded_by_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("memories.id", ondelete="SET NULL"),
        nullable=True,
        comment="Successor row when the fact was replaced (NULL on plain invalidation).",
    )
    # ADR-415: the fact left the active set because nothing recalled it in time, not
    # because a correction retired it. Its owner restores it from the trail, and the
    # trail's purge takes it like any invalidated row.
    forgotten: Mapped[bool] = mapped_column(
        Boolean(),
        nullable=False,
        default=False,
        server_default="false",
        comment=(
            "Left the active set because nothing recalled it in time; "
            "restorable while the trail keeps it."
        ),
    )

    # Relationships
    user: Mapped[User] = relationship(back_populates="memories")

    # Indexes for efficient queries
    __table_args__ = (
        Index(
            "ix_memories_user_created",
            "user_id",
            "created_at",
        ),
        Index(
            "ix_memories_user_category",
            "user_id",
            "category",
        ),
        # Active-set scans (every retrieval filters invalidated_at IS NULL).
        # Declared HERE as well as in the migration: an index living only in
        # the migration makes autogenerate propose its DROP (ADR-228 trap).
        Index(
            "ix_memories_user_invalidated",
            "user_id",
            "invalidated_at",
        ),
    )

    def __repr__(self) -> str:
        content_preview = self.content[:40] if self.content else ""
        return (
            f"<Memory(id={self.id}, category='{self.category}', "
            f"content='{content_preview}...', importance={self.importance})>"
        )
