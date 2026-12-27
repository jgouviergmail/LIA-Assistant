"""
Repository for Memories domain database operations.

Provides optimized queries for:
- Memory CRUD operations

- Semantic relevance search via pgvector cosine distance
- Temporal recency queries for fallback injection
- Category-based filtering (relationships for name enrichment)
- Phase 6 usage tracking (bulk increment)
- Retention-based cleanup (scheduled purge)
- GDPR export and bulk delete

Replaces LangGraph AsyncPostgresStore operations for the memories namespace.
Same pgvector search pattern as JournalEntryRepository.

Phase: v1.14.0 — Memory migration to PostgreSQL custom
Created: 2026-03-30
"""

from __future__ import annotations

from collections.abc import Collection
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Any
from uuid import UUID

from sqlalchemy import Select, and_, delete, distinct, func, select, update
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import aliased, defer
from sqlalchemy.sql.elements import ColumnElement

from src.core.sql_search import containing, containing_every_word
from src.domains.memories.models import Memory, MemoryCategory, MemoryPart
from src.infrastructure.database.keyset import Keyset, older_than
from src.infrastructure.observability.logging import get_logger


@dataclass(frozen=True, slots=True)
class MemoryCounts:
    """The exact counts of an account's live memories (ADR-185).

    Attributes:
        total: Every live memory.
        by_category: The count of each category that holds one.
        directives: The person's rules and directives.
        lasting: The facts that last (pinned), directives apart.
        passing: The facts that pass (unpinned).
    """

    total: int
    by_category: dict[str, int]
    directives: int
    lasting: int
    passing: int


# Active-set predicate (Lot 2-B1): every retrieval serves live facts only —
# invalidated rows are the supersession trail, not searchable content.
def _active() -> ColumnElement[bool]:
    """SQLAlchemy predicate selecting live facts only."""
    return Memory.invalidated_at.is_(None)


def _without_vectors[T: tuple[Any, ...]](stmt: Select[T]) -> Select[T]:
    """The statement with both vector columns left in the database (latency lot 5).

    pgvector hands each vector to Python as text parsed float by float on the
    event loop: 84.5 ms for 75 rows on the production host, 8.9 ms without them.
    ``raiseload`` makes a read the caller forgot raise instead of reloading.
    """
    return stmt.options(
        defer(Memory.embedding, raiseload=True),
        defer(Memory.keyword_embedding, raiseload=True),
    )


def _mentions(name: str) -> ColumnElement[bool] | None:
    """A memory mentions ``name``: case- and accent-insensitive substring; None when blank.

    ONE match for the 360° card and the relationship timeline, so the two can
    never disagree about which memories are this person's. A name is ONE string,
    never its words apart as a search reads them (``containing_every_word``): two
    other people sharing its two words are not this person.
    """
    needle = name.strip()
    if not needle:
        return None
    return containing(Memory.content, needle)


def part_of_screen(part: MemoryPart) -> ColumnElement[bool]:
    """The memories of one part of the memory screen (ADR-415).

    A directive is always kept, whatever its row's pin says; a fact lasts when pinned
    and passes otherwise — the partition :meth:`MemoryRepository.count_live` counts.

    Args:
        part: The part of the screen.

    Returns:
        The SQL condition selecting its memories.
    """
    directive = Memory.category == MemoryCategory.PROCEDURAL.value
    if part == "directives":
        return directive
    if part == "lasting":
        return and_(~directive, Memory.pinned.is_(True))
    return and_(~directive, Memory.pinned.is_(False))


logger = get_logger(__name__)


class MemoryRepository:
    """Repository for Memory database operations.

    Provides CRUD operations and specialized queries for:
    - Semantic relevance search (pgvector cosine distance)
    - Category-based filtering (relationships for name enrichment)
    - Phase 6 usage tracking (bulk UPDATE)
    - Retention scoring for automatic cleanup
    """

    def __init__(self, db: AsyncSession) -> None:
        """Initialize repository with database session.

        Args:
            db: AsyncSession for database operations.
        """
        self.db = db

    # =========================================================================
    # CRUD Operations
    # =========================================================================

    async def create(self, memory: Memory) -> Memory:
        """Persist a new memory.

        Args:
            memory: Memory instance (pre-populated with all fields).

        Returns:
            Created Memory with generated ID.
        """
        self.db.add(memory)
        await self.db.flush()
        return memory

    async def update(self, memory: Memory) -> Memory:
        """Update an existing memory.

        The caller should modify the memory fields before calling this.
        TimestampMixin handles updated_at automatically on commit.

        Args:
            memory: Memory instance with updated fields.

        Returns:
            Updated Memory.
        """
        await self.db.flush()
        return memory

    async def delete(self, memory: Memory) -> None:
        """Delete a memory.

        Args:
            memory: Memory instance to delete.
        """
        await self.db.delete(memory)
        await self.db.flush()

    async def get_by_id(self, memory_id: UUID) -> Memory | None:
        """Get a memory by its UUID.

        Args:
            memory_id: Memory UUID.

        Returns:
            Memory instance or None if not found.
        """
        result = await self.db.execute(select(Memory).where(Memory.id == memory_id))
        return result.scalar_one_or_none()

    async def get_by_id_for_user(self, memory_id: UUID, user_id: UUID) -> Memory | None:
        """Get a memory by ID with ownership check.

        Args:
            memory_id: Memory UUID.
            user_id: Owner user UUID.

        Returns:
            Memory instance or None if not found or wrong owner.
        """
        result = await self.db.execute(
            select(Memory).where(
                and_(
                    Memory.id == memory_id,
                    Memory.user_id == user_id,
                )
            )
        )
        return result.scalar_one_or_none()

    # =========================================================================
    # Semantic Search (pgvector cosine distance)
    # =========================================================================

    async def search_by_relevance(
        self,
        user_id: UUID,
        query_embedding: list[float],
        limit: int = 10,
        min_score: float = 0.5,
        categories: Collection[str] | None = None,
        *,
        with_vectors: bool = True,
    ) -> list[tuple[Memory, float]]:
        """Search memories by multi-vector semantic relevance.

        Uses dual-vector strategy: computes cosine distance against both
        the content embedding and the keyword embedding, taking the best
        match (minimum distance). This restores the multi-field search
        behavior from the old LangGraph store.

        Falls back to content-only distance when keyword_embedding is NULL.

        Args:
            user_id: User UUID.
            query_embedding: Pre-computed query embedding vector (1536 dims).
            limit: Max results to return.
            min_score: Minimum similarity score to include (0.0-1.0).
            categories: Families to keep (ADR-313, the memory search tool);
                None or empty keeps every family — never « none allowed ».
            with_vectors: False for a read door that ranks and reads text: the
                vector columns stay in the database and reading one raises.

        Returns:
            List of (memory, score) tuples sorted by score descending,
            filtered by min_score.
        """
        if not query_embedding:
            return []

        dist_content = Memory.embedding.cosine_distance(query_embedding)
        dist_keyword = Memory.keyword_embedding.cosine_distance(query_embedding)

        # Best match = minimum distance across both vectors.
        # COALESCE handles NULL keyword_embedding (fallback to content distance).
        best_distance = func.least(
            dist_content,
            func.coalesce(dist_keyword, dist_content),
        )

        conditions = [Memory.user_id == user_id, Memory.embedding.isnot(None), _active()]
        if categories:
            conditions.append(Memory.category.in_(list(categories)))
        stmt = (
            select(Memory, best_distance.label("distance"))
            .where(and_(*conditions))
            .order_by(best_distance)
            .limit(limit)
        )
        if not with_vectors:
            stmt = _without_vectors(stmt)
        result = await self.db.execute(stmt)
        all_rows = result.all()

        scored: list[tuple[Memory, float]] = []
        for row in all_rows:
            similarity = max(0.0, 1.0 - float(row[1]))
            memory: Memory = row[0]
            if similarity >= min_score:
                scored.append((memory, similarity))

        logger.info(
            "memory_semantic_search_results",
            user_id=str(user_id),
            total_candidates=len(all_rows),
            passed_filter=len(scored),
            min_score=min_score,
        )

        return scored

    async def get_relationships_for_user(
        self,
        user_id: UUID,
        query_embedding: list[float],
        limit: int = 20,
        min_score: float = 0.3,
        *,
        with_vectors: bool = True,
    ) -> list[tuple[Memory, float]]:
        """Search relationship memories for name enrichment.

        Combines multi-vector semantic search with category filter for
        'relationship'. Used by memory extraction to enrich "my son"
        with "My son John Smith".

        Args:
            user_id: User UUID.
            query_embedding: Pre-computed query embedding vector.
            limit: Max results to return.
            min_score: Minimum similarity score.
            with_vectors: False for a read door that ranks and reads text: the
                vector columns stay in the database and reading one raises.

        Returns:
            List of (memory, score) tuples for relationship category only.
        """
        if not query_embedding:
            return []

        dist_content = Memory.embedding.cosine_distance(query_embedding)
        dist_keyword = Memory.keyword_embedding.cosine_distance(query_embedding)
        best_distance = func.least(
            dist_content,
            func.coalesce(dist_keyword, dist_content),
        )

        stmt = (
            select(Memory, best_distance.label("distance"))
            .where(
                and_(
                    Memory.user_id == user_id,
                    Memory.category == MemoryCategory.RELATIONSHIP.value,
                    Memory.embedding.isnot(None),
                    _active(),
                )
            )
            .order_by(best_distance)
            .limit(limit)
        )
        if not with_vectors:
            stmt = _without_vectors(stmt)
        result = await self.db.execute(stmt)

        scored: list[tuple[Memory, float]] = []
        for row in result.all():
            similarity = max(0.0, 1.0 - float(row[1]))
            memory: Memory = row[0]
            if similarity >= min_score:
                scored.append((memory, similarity))

        return scored

    # =========================================================================
    # List & Filter Queries
    # =========================================================================

    async def get_all_for_user(
        self,
        user_id: UUID,
        limit: int = 1000,
    ) -> list[Memory]:
        """Get all memories for a user.

        Used by export, cleanup, and delete-all operations.

        Args:
            user_id: User UUID.
            limit: Max results.

        Returns:
            List of memories ordered by created_at descending.
        """
        stmt = (
            select(Memory)
            .where(Memory.user_id == user_id, _active())
            .order_by(Memory.created_at.desc(), Memory.id.desc())
            .limit(limit)
        )
        result = await self.db.execute(stmt)
        return list(result.scalars().all())

    async def list_strongest_first(self, user_id: UUID, *, limit: int) -> list[Memory]:
        """A page of an account's live memories, the strongest first.

        The memory screen's own read: the directives, then the facts that last, then
        the passing ones, each newest first. What a page too short leaves out is then
        the oldest passing facts, never a rule the person set (ADR-415). The vectors
        stay in the database: the screen shows none.

        Args:
            user_id: User UUID.
            limit: The page size.

        Returns:
            The page, in the order the screen lists its parts.
        """
        stmt = (
            select(Memory)
            .where(Memory.user_id == user_id, _active())
            .order_by(
                (Memory.category == MemoryCategory.PROCEDURAL.value).desc(),
                Memory.pinned.desc(),
                Memory.created_at.desc(),
                Memory.id.desc(),
            )
            .limit(limit)
        )
        result = await self.db.execute(_without_vectors(stmt))
        return list(result.scalars().all())

    async def list_mentioning_name(
        self,
        user_id: UUID,
        name: str,
        limit: int,
    ) -> tuple[list[Memory], int]:
        """Memories whose content mentions a name, newest first, plus the total.

        Replaces a load-everything-then-filter-in-Python pass: the personal
        CRM used to pull the 500 most recent memories and NFKD-normalize each
        one's full text on every card open, which was both the dominant cost
        of the request and a silent ceiling (a mention older than those 500
        was simply invisible). The predicate moves to PostgreSQL —
        case-insensitive AND accent-insensitive via ``unaccent`` on both
        sides, the same pair the conversation search uses — so the scan is
        the database's and the recall covers the whole memory set.

        The match stays a best-effort SUBSTRING, exactly as before: a common
        first name over-matches, which is why the panel states the caveat.
        Two documented divergences from the Python folding it replaces, both
        confined to names this product's locales do not produce: ``unaccent``
        does not expand ligatures the way NFKD does, and SQL ``lower()`` does
        not expand ``ß`` the way ``casefold()`` does.

        Args:
            user_id: Owner.
            name: Name to look for, as displayed.
            limit: Cap on returned rows (the count is NOT capped).

        Returns:
            Tuple of (page of memories, exact total number of matches).
        """
        mention = _mentions(name)
        if mention is None:
            return [], 0
        # ONE pass, not two: ``count(*) OVER ()`` is evaluated over every
        # matching row BEFORE the LIMIT truncates, so the total stays exact
        # while the ``unaccent`` predicate — the expensive part — runs once. A
        # separate COUNT query would double the scan for nothing.
        stmt = (
            select(Memory, func.count().over().label("total"))
            .where(Memory.user_id == user_id, _active(), mention)
            .order_by(Memory.created_at.desc())
            .limit(limit)
        )
        rows = (await self.db.execute(stmt)).all()
        if not rows:
            return [], 0
        return [row[0] for row in rows], int(rows[0].total)

    async def list_mentioning_name_page(
        self,
        user_id: UUID,
        name: str,
        *,
        limit: int,
        before: Keyset | None = None,
    ) -> list[Memory]:
        """Memories mentioning a name, newest first, after a timeline cursor.

        The relationship timeline's read: the SAME match as
        :meth:`list_mentioning_name` (``_mentions``), the ordering ending on
        the primary key so a keyset neither skips nor repeats one.

        Args:
            user_id: Owner.
            name: Name to look for, as displayed.
            limit: Page size.
            before: Where the page resumes; None for the newest.

        Returns:
            The page.
        """
        mention = _mentions(name)
        if mention is None:
            return []
        stmt = select(Memory).where(Memory.user_id == user_id, _active(), mention)
        if before is not None:
            stmt = stmt.where(older_than(Memory.created_at, Memory.id, before))
        stmt = stmt.order_by(Memory.created_at.desc(), Memory.id.desc()).limit(limit)
        return list((await self.db.scalars(stmt)).all())

    async def get_recent_for_user(
        self,
        user_id: UUID,
        limit: int = 5,
        *,
        categories: Collection[str] | None = None,
        with_vectors: bool = True,
    ) -> list[Memory]:
        """Get most recent memories for fallback injection.

        Used when embedding is None (trivial message or embedding failure)
        to still provide some memory context.

        Args:
            user_id: User UUID.
            limit: Number of recent memories.
            categories: Families to keep; None or empty keeps every family.
            with_vectors: False for a read door that reads text: the vector
                columns stay in the database and reading one raises.

        Returns:
            List of memories ordered by created_at descending.
        """
        conditions = [Memory.user_id == user_id, _active()]
        if categories:
            conditions.append(Memory.category.in_(list(categories)))
        stmt = (
            select(Memory).where(and_(*conditions)).order_by(Memory.created_at.desc()).limit(limit)
        )
        if not with_vectors:
            stmt = _without_vectors(stmt)
        result = await self.db.execute(stmt)
        return list(result.scalars().all())

    async def read_directives(self, user_id: UUID, *, limit: int) -> tuple[list[Memory], int, int]:
        """The account's active directives, oldest first, with their exact count and size.

        The rules the person dictated are read whole (ADR-415): no ranking and no
        usage write. Both aggregates are computed over EVERY directive before the
        page is cut, so a caller can tell a complete read from a cut one. The vectors
        stay in the database.

        Args:
            user_id: Owner.
            limit: Most rows read; the caller derives it from the budget it enforces.

        Returns:
            ``(rows, count, total_chars)``: the page, the exact number of active
            directives and the exact number of characters their texts total.
        """
        total_chars = func.coalesce(func.sum(func.char_length(Memory.content)).over(), 0)
        stmt = (
            select(
                Memory,
                # Never labelled ``count``: a row already has a method of that name.
                func.count().over().label("directive_count"),
                total_chars.label("total_chars"),
            )
            .where(
                Memory.user_id == user_id,
                Memory.category == MemoryCategory.PROCEDURAL.value,
                _active(),
            )
            .order_by(Memory.created_at.asc(), Memory.id.asc())
            .limit(limit)
        )
        rows = (await self.db.execute(_without_vectors(stmt))).all()
        if not rows:
            return [], 0, 0
        return (
            [row[0] for row in rows],
            int(rows[0].directive_count),
            int(rows[0].total_chars),
        )

    async def get_by_category(
        self,
        user_id: UUID,
        category: str,
        limit: int = 200,
    ) -> list[Memory]:
        """Get memories filtered by category.

        Args:
            user_id: User UUID.
            category: Category string value.
            limit: Max results.

        Returns:
            List of memories in the given category.
        """
        stmt = (
            select(Memory)
            .where(
                and_(
                    Memory.user_id == user_id,
                    Memory.category == category,
                    _active(),
                )
            )
            .order_by(Memory.created_at.desc(), Memory.id.desc())
            .limit(limit)
        )
        result = await self.db.execute(stmt)
        return list(result.scalars().all())

    # =========================================================================
    # Aggregation & Stats
    # =========================================================================

    async def search_part(
        self, user_id: UUID, part: MemoryPart, words: str, *, limit: int, offset: int
    ) -> tuple[list[Memory], int]:
        """A page of one part's live memories that contain the words, and their exact count.

        Every word, in any order, read where the memory's row shows them — its text, its
        nuance, its topic, as one text — as every search over the person's records reads
        them (``core.sql_search.containing_every_word``). The page is the newest first,
        its order ending on the primary key; the count is an aggregate over the part's
        whole set (ADR-185). The vectors stay in the database.

        Args:
            user_id: User UUID.
            part: The part of the memory screen.
            words: What the person typed.
            limit: The page size.
            offset: How many matches the page skips.

        Returns:
            The page and the count of every match of the part.

        Raises:
            ValueError: ``words`` is blank.
        """
        if not words.strip():
            raise ValueError("a blank search would match every memory")
        matched = and_(
            Memory.user_id == user_id,
            _active(),
            part_of_screen(part),
            containing_every_word(words, Memory.content, Memory.usage_nuance, Memory.trigger_topic),
        )
        total = await self.db.scalar(select(func.count(Memory.id)).where(matched))
        page = await self.db.scalars(
            _without_vectors(
                select(Memory)
                .where(matched)
                .order_by(Memory.created_at.desc(), Memory.id.desc())
                .offset(offset)
                .limit(limit)
            )
        )
        return list(page.all()), int(total or 0)

    async def count_live(self, user_id: UUID) -> MemoryCounts:
        """The exact counts of an account's live memories, by one aggregate statement.

        What the memory screen states beside the page it reads: a count shown is an
        aggregate over the whole set, never the size of a page (ADR-185).

        Args:
            user_id: User UUID.

        Returns:
            The total, the count per category, and the count of each part of the
            screen: the directives, the facts that last, the facts that pass.
        """
        rows = (
            await self.db.execute(
                select(Memory.category, Memory.pinned, func.count(Memory.id))
                .where(Memory.user_id == user_id, _active())
                .group_by(Memory.category, Memory.pinned)
            )
        ).all()
        by_category: dict[str, int] = {}
        directives = lasting = passing = 0
        for category, pinned, held in rows:
            by_category[category] = by_category.get(category, 0) + held
            if category == MemoryCategory.PROCEDURAL.value:
                # A directive is always kept, whatever its row's pin says (ADR-415).
                directives += held
            elif pinned:
                lasting += held
            else:
                passing += held
        return MemoryCounts(
            total=directives + lasting + passing,
            by_category=by_category,
            directives=directives,
            lasting=lasting,
            passing=passing,
        )

    async def list_for_portrait(self, user_id: UUID, *, limit: int) -> list[Memory]:
        """The live facts the portrait reads: pinned first, then the most important.

        Ordered over the WHOLE set in SQL — a page of the most recent, re-sorted
        in Python, would show the strongest of a window rather than the
        strongest the person has (ADR-185 pointed at ordering).

        Args:
            user_id: Owner.
            limit: Page bound.

        Returns:
            The memories, pinned then important then most used then newest.
        """
        stmt = (
            select(Memory)
            .where(Memory.user_id == user_id, _active())
            .order_by(
                Memory.pinned.desc(),
                Memory.importance.desc(),
                Memory.usage_count.desc(),
                Memory.created_at.desc(),
                Memory.id.desc(),
            )
            .limit(limit)
        )
        result = await self.db.execute(stmt)
        return list(result.scalars().all())

    async def get_count_for_user(self, user_id: UUID) -> int:
        """Get total memory count for a user.

        Used by admin dashboard and user stats views.

        Args:
            user_id: User UUID.

        Returns:
            Number of memories.
        """
        stmt = select(func.count(Memory.id)).where(Memory.user_id == user_id, _active())
        result = await self.db.execute(stmt)
        return result.scalar() or 0

    # =========================================================================
    # Recalls (ADR-415)
    # =========================================================================

    async def increment_usage(self, memory_ids: list[UUID]) -> None:
        """Count a recall: bulk increment ``usage_count`` and stamp ``last_accessed_at``.

        Called by the recall tracking of memory injection (fire-and-forget) for the
        memories a search gave to the model. The stamp is what a passing fact's count
        of days starts again from.

        Args:
            memory_ids: UUIDs of memories to update.
        """
        if not memory_ids:
            return

        now = datetime.now(UTC)
        stmt = (
            update(Memory)
            .where(Memory.id.in_(memory_ids))
            .values(
                usage_count=Memory.usage_count + 1,
                last_accessed_at=now,
            )
        )
        await self.db.execute(stmt)
        await self.db.flush()

        logger.debug(
            "memory_usage_incremented",
            count=len(memory_ids),
        )

    async def get_user_ids_with_memories(self) -> list[UUID]:
        """Get all distinct user IDs that have at least one memory.

        Used by the consolidation scheduler to iterate over users.

        Returns:
            List of unique user UUIDs.
        """
        stmt = select(distinct(Memory.user_id))
        result = await self.db.execute(stmt)
        return [row[0] for row in result.all()]

    # =========================================================================
    # Consolidation (daily semantic deduplication)
    # =========================================================================

    async def get_unchecked_for_consolidation(self, user_id: UUID) -> list[Memory]:
        """The account's live memories the consolidation has not compared yet (ADR-405).

        Created, imported, a successor, or edited since its last comparison. Oldest
        first, so a backlog drains in order. A memory without a vector cannot be
        compared and is left out. The vectors stay in the database: the comparison
        reads them in SQL.

        Args:
            user_id: Target user UUID.

        Returns:
            The unchecked live memories, oldest first, then by id.
        """
        stmt = (
            select(Memory)
            .where(
                Memory.user_id == user_id,
                Memory.consolidation_checked_at.is_(None),
                Memory.embedding.is_not(None),
                _active(),
            )
            .order_by(Memory.created_at.asc(), Memory.id.asc())
        )
        result = await self.db.execute(_without_vectors(stmt))
        return list(result.scalars().all())

    async def find_near_duplicates(
        self,
        memory_id: UUID,
        user_id: UUID,
        similarity_threshold: float,
        limit: int,
    ) -> list[tuple[Memory, float]]:
        """The account's live memories near enough to one memory to duplicate it.

        The cosine similarity is EXACT: computed in SQL against the memory's own
        vector through a join on its row, never in the HNSW index's order, whose
        approximate scan could miss a pair and filters the account after the fact.

        Args:
            memory_id: The memory compared; it must still be live.
            user_id: Its owner, the only account searched.
            similarity_threshold: Minimum cosine similarity (0.0 to 1.0).
            limit: Most pairs returned.

        Returns:
            (memory, similarity) pairs, most similar first, then by id.
        """
        target = aliased(Memory, name="target")
        similarity = 1.0 - Memory.embedding.cosine_distance(target.embedding)
        stmt = (
            select(Memory, similarity.label("similarity"))
            .join(
                target,
                and_(
                    target.id == memory_id,
                    target.user_id == user_id,
                    target.invalidated_at.is_(None),
                ),
            )
            .where(
                Memory.user_id == user_id,
                Memory.id != memory_id,
                Memory.embedding.is_not(None),
                _active(),
                similarity >= similarity_threshold,
            )
            .order_by(similarity.desc(), Memory.id.asc())
            .limit(limit)
        )
        result = await self.db.execute(_without_vectors(stmt))
        return [(row[0], float(row[1])) for row in result.all()]

    async def mark_consolidation_checked(
        self, memory_id: UUID, user_id: UUID, seen_updated_at: datetime
    ) -> bool:
        """Stamp a memory compared, unless it changed since the pass read it.

        A memory edited, used, merged or retired after the read keeps no stamp: the
        next pass compares it again rather than trusting the comparison of another
        version. ``updated_at`` is written back as it was, so a stamp never reads as
        a change of the memory.

        Args:
            memory_id: The memory compared.
            user_id: Its owner.
            seen_updated_at: ``updated_at`` as the pass read it.

        Returns:
            True when the stamp was written.
        """
        stamped: UUID | None = await self.db.scalar(
            update(Memory)
            .where(
                Memory.id == memory_id,
                Memory.user_id == user_id,
                Memory.updated_at == seen_updated_at,
                _active(),
            )
            .values(consolidation_checked_at=func.now(), updated_at=Memory.updated_at)
            .returning(Memory.id)
            .execution_options(synchronize_session=False)
        )
        return stamped is not None

    # =========================================================================
    # GDPR / Bulk Operations
    # =========================================================================

    async def delete_invalidated_older_than(self, days: int) -> int:
        """Purge invalidated rows older than the retention window (Lot 2-B1).

        The supersession trail is a TRAIL, not an archive: successors carry
        the live facts, so stale invalidated rows purge like any expired
        audit data.

        Args:
            days: Retention window in days (settings-driven by the caller).

        Returns:
            Number of rows purged.
        """
        cutoff = datetime.now(UTC) - timedelta(days=days)
        stmt = delete(Memory).where(
            Memory.invalidated_at.is_not(None),
            Memory.invalidated_at < cutoff,
        )
        result = await self.db.execute(stmt)
        await self.db.commit()
        # AsyncSession.execute is typed Result[Any]; rowcount lives on the
        # CursorResult a DELETE actually returns (conversations precedent).
        count: int = getattr(result, "rowcount", 0) or 0
        return count

    async def delete_all_for_user(
        self,
        user_id: UUID,
        preserve_pinned: bool = False,
    ) -> int:
        """Delete all memories for a user (GDPR right to erasure).

        Args:
            user_id: User UUID.
            preserve_pinned: If True, keep pinned memories.

        Returns:
            Number of memories deleted.
        """
        conditions = [Memory.user_id == user_id]
        if preserve_pinned:
            conditions.append(Memory.pinned.is_(False))

        stmt = delete(Memory).where(and_(*conditions))
        result = await self.db.execute(stmt)
        await self.db.flush()
        return result.rowcount or 0  # type: ignore[attr-defined]
