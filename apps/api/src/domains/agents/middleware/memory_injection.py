"""
Memory Injection Middleware for Psychological Profile Building.

Constructs and injects a PSYCHOLOGICAL PROFILE ACTIF into the system prompt
based on semantically relevant memories from the user's long-term memory store.

Key features:
- Every directive the person dictated, read whole at every turn (ADR-415)
- Semantic search for contextually relevant facts (pgvector cosine distance)
- Emotional state computation (comfort/danger/neutral)
- Formatted profile with visual indicators and usage nuances
- Priority ordering (sensitivities first, then relationships, etc.)
- Recall counting: what restarts a passing fact's count of days (ADR-415)
- A turn's memory judge adds the facts the message calls for (ADR-313, plan 2026-12-22)
- Accepts pre-computed embedding from centralized UserMessageEmbeddingService

Architecture:
    This middleware runs before the planner/response nodes to enrich
    the context with user-specific knowledge. It transforms raw memory
    items into actionable briefings for the assistant.

The output includes a DIRECTIVE PRIORITAIRE that prevents the assistant
from becoming a "Drama Queen" - emotional context is subtext, not the focus.

Example:
    >>> profile = await build_psychological_profile(
    ...     user_id="user-123", query="meeting tomorrow",
    ...     query_embedding=precomputed_vector,
    ... )
    >>> if profile:
    ...     system_prompt += profile

Phase: v1.14.0 — Migrated from LangGraph store to PostgreSQL custom
"""

from __future__ import annotations

import asyncio
from collections.abc import Sequence
from functools import lru_cache, partial
from typing import TYPE_CHECKING
from uuid import UUID

from src.core.config import settings
from src.core.debug_observation import observe
from src.core.prompt_store import parse_prompt_sections
from src.domains.agents.prompts import load_prompt
from src.domains.agents.services.memory_observation import memory_context_facts
from src.domains.agents.services.memory_selection import judged_for_profile
from src.domains.memories.directives import read_standing_directives
from src.domains.memories.emotional_state import (
    EmotionalState,
    compute_emotional_state,
    emotional_label,
)
from src.domains.memories.models import Memory, MemoryCategory
from src.domains.memories.protection import FACT_CATEGORIES, is_directive
from src.infrastructure.async_utils import safe_fire_and_forget
from src.infrastructure.observability.logging import get_logger

if TYPE_CHECKING:
    from sqlalchemy.ext.asyncio import AsyncSession

    from src.domains.agents.context.memory_judgement import JudgedFact

logger = get_logger(__name__)

#: The score of a memory no search ranked: with no vector for the message, the profile
#: shows the most recent memories. Nothing chose them, so nothing recalled them.
UNRANKED_SCORE = 0.0


# The profile wrapper and its section headers are prompt TEXT: they are injected
# verbatim into the system prompt, so they live in versioned files under
# prompts/v1/ like every other prompt fragment — never inline in Python.
#
# Behavioral directives (DANGER vs NEUTRAL/COMFORT emotional state) are two
# further files: memory_danger_directive.txt / memory_normal_directive.txt. The
# danger directive's header is a SENTINEL matched literally by
# response_system_prompt_base.txt ("DIRECTIVE DE SÉCURITÉ ÉMOTIONNELLE") —
# a dedicated test keeps the two files in sync.


@lru_cache(maxsize=1)
def _load_section_headers() -> tuple[tuple[str, str], ...]:
    """Load the profile section headers, in injection order.

    The file is the single source of truth for BOTH the labels and their
    order. They used to live in two parallel Python structures
    (``SECTION_TEMPLATES`` + ``CATEGORY_PRIORITY``) that could drift apart, and
    an unused icon column that only survived because nothing read it.

    Returns:
        ``(category, header)`` pairs, sensitivities first.
    """
    rows = parse_prompt_sections(load_prompt("memory_profile_section_headers"), 2)
    return tuple((category, header) for category, header in rows)


def _date_anchor(memory: Memory) -> str:
    """The day a memory was noted, as a bare ISO date in parentheses.

    Language-neutral by design (D1, evolution program): the words explaining it
    live in memory_continuity_directive.

    Args:
        memory: Memory ORM object.

    Returns:
        `` (YYYY-MM-DD)``, or an empty string for a row with no date.
    """
    recorded = getattr(memory, "created_at", None)
    return f" ({recorded:%Y-%m-%d})" if recorded else ""


def _format_directive(memory: Memory) -> str:
    """A directive as the model reads it: its text and the day it was given.

    A directive carries no qualification (ADR-415): no emotional label and no
    nuance of the extraction's own. The date tells which of two rules is the latest.

    Args:
        memory: A ``procedural`` memory.

    Returns:
        Formatted line for the profile.
    """
    return f"- {memory.content or ''}{_date_anchor(memory)}"


def _format_memory_item(memory: Memory, score: float) -> str:
    """Format a single fact for the profile briefing.

    For sensitivity-category or negative-weight memories, the usage_nuance is
    formatted as an imperative obligation rather than an informational hint,
    ensuring the LLM treats it as a binding instruction.

    Args:
        memory: Memory ORM object.
        score: Semantic similarity score.

    Returns:
        Formatted line for the profile.
    """
    content = memory.content or ""
    emotional = memory.emotional_weight
    nuance = memory.usage_nuance or ""
    category = memory.category or "personal"

    label = emotional_label(emotional)
    line = f"- {label} {content}{_date_anchor(memory)}"

    if nuance:
        # Sensitive or negative memories: format nuance as imperative obligation
        if category == "sensitivity" or emotional <= -3:
            line += f"\n  **⚠ OBLIGATION :** {nuance}"
        else:
            line += f" → *{nuance}*"

    return line


async def _matching_memories(
    db: AsyncSession,
    user_id: str,
    query_embedding: list[float] | None,
    *,
    limit: int,
    min_score: float,
    categories: Sequence[str] | None,
    session_id: str | None,
    conversation_id: str | None,
) -> list[tuple[Memory, float]]:
    """The memories close to the message, or the most recent ones without a vector.

    Args:
        db: The profile's session.
        user_id: Whose memories.
        query_embedding: The message's vector, or None for the recency fallback.
        limit: Most memories returned.
        min_score: Similarity floor of the semantic search.
        categories: Families to choose among; None chooses among every family.
        session_id: Session for embedding cost tracking, when any.
        conversation_id: Conversation for cost linking, when any.

    Returns:
        ``(memory, score)`` pairs, best first; a recent memory scores 0.0.
    """
    from src.domains.memories.repository import MemoryRepository
    from src.infrastructure.adaptive.threshold_controller import record_candidate_score
    from src.infrastructure.llm.embedding_context import (
        clear_embedding_context,
        set_embedding_context,
    )

    repo = MemoryRepository(db)
    if query_embedding is None:
        # Fallback: no embedding → load recent memories for continuity
        recent = await repo.get_recent_for_user(
            UUID(user_id), limit=min(limit, 10), categories=categories, with_vectors=False
        )
        return [(memory, UNRANKED_SCORE) for memory in recent]

    # Set embedding context for any additional embedding calls
    # (e.g., if the repo needs to embed for some reason)
    if session_id:
        set_embedding_context(
            user_id=user_id, session_id=session_id, conversation_id=conversation_id
        )
    try:
        results: list[tuple[Memory, float]] = await repo.search_by_relevance(
            user_id=UUID(user_id),
            query_embedding=query_embedding,
            limit=limit,
            min_score=min_score,
            categories=categories,
            with_vectors=False,
        )
        # Lot 7-B4: calibration evidence for the CANDIDATE
        # perimeter — aggregate only, no threshold effect.
        if results:
            record_candidate_score("memory_injection", max(score for _, score in results))
        return results
    finally:
        if session_id:
            clear_embedding_context()


async def _subject_memories(
    user_id: str,
    subjects: Sequence[str],
    *,
    limit: int,
    min_score: float,
    categories: Sequence[str] | None,
) -> list[tuple[Memory, float]]:
    """The memories about each person the turn designates, all subjects at once.

    Each subject goes through the lookup door (ADR-313), which embeds it before
    opening a short session of its own, under the profile's own bounds: the
    similarity floor decides which memories are about the person, the per-search
    maximum (``MEMORY_MAX_RESULTS``) only bounds the tokens. A lookup that cannot
    run adds nothing and never removes the rest of the profile.

    Args:
        user_id: Whose memories.
        subjects: Who the turn designates (``memory_subjects``).
        limit: The profile's per-search maximum.
        min_score: The profile's similarity floor.
        categories: Families to choose among; None chooses among every family.

    Returns:
        ``(memory, score)`` pairs, possibly holding one memory more than once.
    """
    if not subjects:
        return []
    from src.domains.memories.search import search_memories

    owner = UUID(user_id)

    async def lookup(subject: str) -> list[tuple[Memory, float]]:
        try:
            found = await search_memories(
                owner, subject, limit=limit, min_score=min_score, categories=categories
            )
        except Exception as exc:
            logger.warning(
                "memory_subject_lookup_failed", user_id=user_id, error_type=type(exc).__name__
            )
            return []
        return found or []

    found_per_subject = await asyncio.gather(*(lookup(subject) for subject in subjects))
    return [hit for hits in found_per_subject for hit in hits]


def _merged(
    results: list[tuple[Memory, float]], extra: list[tuple[Memory, float]]
) -> list[tuple[Memory, float]]:
    """Each memory once, with its best score, in the order it was first found.

    Args:
        results: The memories close to the message.
        extra: The memories found for the designated people.

    Returns:
        The union.
    """
    best: dict[UUID, tuple[Memory, float]] = {}
    for memory, score in (*results, *extra):
        kept = best.get(memory.id)
        if kept is None or score > kept[1]:
            best[memory.id] = (memory, score)
    return list(best.values())


async def _standing_directives(db: AsyncSession, user_id: str) -> tuple[Memory, ...] | None:
    """Every directive of the account, or None when they are not read whole.

    Args:
        db: The profile's session.
        user_id: Whose directives.

    Returns:
        The directives, oldest first (possibly none); None when their texts pass the
        budget together, and the search then chooses among them like any memory.
    """
    standing = await read_standing_directives(db, UUID(user_id))
    return standing.rows if standing.read_whole else None


async def _directives_and_matches(
    db: AsyncSession,
    user_id: str,
    query_embedding: list[float] | None,
    *,
    limit: int,
    min_score: float,
    all_directives: bool,
    session_id: str | None,
    conversation_id: str | None,
) -> tuple[tuple[Memory, ...], Sequence[str] | None, list[tuple[Memory, float]]]:
    """What the profile's session reads: the directives, then what the search chooses.

    While the directives are read whole the search chooses among facts alone;
    otherwise (a lookup, or a set past its budget) it chooses among every family.

    Args:
        db: The profile's session.
        user_id: Whose memories.
        query_embedding: The message's vector, or None for the recency fallback.
        limit: Most memories the search returns.
        min_score: Similarity floor of the search.
        all_directives: Whether the caller reads every directive whatever the message.
        session_id: Session for embedding cost tracking, when any.
        conversation_id: Conversation for cost linking, when any.

    Returns:
        The directives read whole (none when they are not), the families the search
        chose among (None for every family), and the ``(memory, score)`` pairs found.
    """
    standing = await _standing_directives(db, user_id) if all_directives else None
    categories = FACT_CATEGORIES if standing is not None else None
    results = await _matching_memories(
        db,
        user_id,
        query_embedding,
        limit=limit,
        min_score=min_score,
        categories=categories,
        session_id=session_id,
        conversation_id=conversation_id,
    )
    return standing or (), categories, results


async def _judged_facts(
    user_id: str,
    message: str,
    embedding: list[float] | None,
    served: list[tuple[Memory, float]],
    limit: int,
) -> list[JudgedFact]:
    """The facts the turn's memory judge adds to what the searches serve.

    Nothing without a vector: a trivial message is not judged. And nothing on any
    failure: the builder turns an exception into an EMPTY profile, so nothing of the
    judge's may raise through it — a fact the search serves would vanish with it.

    Args:
        user_id: Whose memories.
        message: The person's message.
        embedding: Its vector, or None.
        served: What the searches serve, as ``(memory, score)`` pairs.
        limit: The most memories one search serves.

    Returns:
        The facts to add, each with the judge's probability; possibly none.
    """
    if not embedding:
        return []
    try:
        return await judged_for_profile(
            user_id=user_id, message=message, embedding=embedding, served=served, limit=limit
        )
    except Exception as exc:
        logger.warning("memory_judge_failed", user_id=user_id, error_type=type(exc).__name__)
        return []


def _facts(results: list[tuple[Memory, float]]) -> list[tuple[Memory, float]]:
    """The pairs that are facts: a directive the search found is not one.

    Args:
        results: ``(memory, score)`` pairs.

    Returns:
        The pairs whose memory is no directive, in order.
    """
    return [(memory, score) for memory, score in results if not is_directive(memory.category)]


def _render_profile(
    results: list[tuple[Memory, float]],
    emotional_state: EmotionalState,
    directives: Sequence[Memory] = (),
) -> tuple[str | None, list[str]]:
    """The profile text: one section per category, in priority order, then the directive.

    Args:
        results: The memories the search chose.
        emotional_state: Decides the behavioral directive.
        directives: The directives read whole, shown whatever the search chose.

    Returns:
        The text (None when no memory falls in a known section) and the categories met.
    """
    by_category: dict[str, list[str]] = {}
    for directive in directives:
        by_category.setdefault(MemoryCategory.PROCEDURAL.value, []).append(
            _format_directive(directive)
        )
    for memory, score in results:
        category = memory.category or "personal"
        line = (
            _format_directive(memory)
            if is_directive(category)
            else _format_memory_item(memory, score)
        )
        by_category.setdefault(category, []).append(line)

    sections = [
        f"{header}\n" + "\n".join(by_category[category])
        for category, header in _load_section_headers()
        if by_category.get(category)
    ]
    if not sections:
        return None, list(by_category)

    # Select behavioral directive based on emotional state
    if emotional_state == EmotionalState.DANGER:
        behavioral_directive = str(load_prompt("memory_danger_directive"))
    else:
        # D1: the continuity invitation joins the NORMAL directive
        # only — a DANGER state never invites reminiscence.
        behavioral_directive = (
            str(load_prompt("memory_normal_directive"))
            + "\n\n"
            + str(load_prompt("memory_continuity_directive"))
        )

    profile_text = load_prompt("memory_profile_template").format(
        profile_sections="\n\n".join(sections),
        behavioral_directive=behavioral_directive,
    )
    return profile_text, list(by_category)


async def build_psychological_profile(
    user_id: str,
    query: str,
    query_embedding: list[float] | None = None,
    limit: int | None = None,
    min_score: float | None = None,
    session_id: str | None = None,
    conversation_id: str | None = None,
    include_debug: bool = False,
    subjects: Sequence[str] = (),
    all_directives: bool = True,
    judged: bool = False,
) -> tuple[str | None, EmotionalState, list[dict] | None]:
    """Build the psychological profile for injection into system prompt.

    Reads every directive the person dictated (ADR-415), searches for the facts
    close to the message, and formats both into an actionable briefing. While the
    directives are read whole, the search chooses among facts alone; a directive is
    never counted as a recalled memory and never drives the emotional state.

    Accepts a pre-computed embedding from the centralized
    UserMessageEmbeddingService to avoid redundant API calls.
    Falls back to recent memories if embedding is None.

    The memories about the people the turn designates join those close to the
    message: a long message about something else rarely comes close to them,
    and the lookup that resolved who « my brother » is used to drop them before
    the answer (2026-12-07).

    For a turn's answer (``judged``), a memory judge then ADDS the facts the message
    calls for and no search served (plan 2026-12-22): it never removes one, an added
    fact is recalled and weighs on the emotional state like any other, and whatever
    fails the profile is the one the searches built.

    Args:
        user_id: Target user ID for memory retrieval.
        query: Current user query (used for logging, not embedding).
        query_embedding: Pre-computed embedding vector (1536 dims), or None for fallback.
        limit: Maximum number of memories to include.
        min_score: Minimum similarity score threshold.
        session_id: Optional session ID for embedding cost tracking.
        conversation_id: Optional conversation UUID for cost linking.
        include_debug: If True, return debug details for debug panel.
        subjects: Who the turn designates (``memory_subjects``); each is looked up.
        all_directives: False for a lookup, which answers its question: directives
            are then chosen by the search like any memory, as they are when their
            texts pass their budget together.
        judged: True for the profile a turn's answer reads, in both engines: the
            turn's memory judge may add facts (``memory_selection``). A lookup and
            every other reader of the memory keep the searches' profile.

    Returns:
        Tuple of (profile_text, emotional_state, debug_details).
    """
    from src.infrastructure.database.session import get_db_context

    # Use settings defaults if not provided
    if limit is None:
        limit = settings.memory_max_results
    if min_score is None:
        min_score = settings.memory_min_search_score

    try:
        async with get_db_context() as db:
            from src.domains.users.extraction_consent import (
                ExtractionKind,
                snapshot_extraction_consent,
            )

            if await snapshot_extraction_consent(db, UUID(user_id), ExtractionKind.MEMORY) is None:
                return None, EmotionalState.NEUTRAL, None

            directives, categories_searched, results = await _directives_and_matches(
                db,
                user_id,
                query_embedding,
                limit=limit,
                min_score=min_score,
                all_directives=all_directives,
                session_id=session_id,
                conversation_id=conversation_id,
            )
        # Looked up once the session is closed: each lookup embeds its subject
        # first, then opens a short session of its own (ADR-304).
        subject_hits = await _subject_memories(
            user_id, subjects, limit=limit, min_score=min_score, categories=categories_searched
        )
        results = _merged(results, subject_hits)
        # Before the early return: the searches serving nothing is the most frequent
        # case, and the one where the judge brings the most.
        judged_facts = (
            await _judged_facts(user_id, query, query_embedding, results, limit) if judged else []
        )
        results = [*results, *((fact.memory, fact.similarity) for fact in judged_facts)]
        if not (results or directives):
            return None, EmotionalState.NEUTRAL, None

        # A directive is read, never recalled: only facts are counted and weighed.
        facts = _facts(results)
        await track_memory_usage(user_id, facts)

        # Compute emotional state for UI indicator
        emotional_state = compute_emotional_state(facts)
        profile_text, categories = _render_profile(results, emotional_state, directives)
        if profile_text is None:
            return None, EmotionalState.NEUTRAL, None

        # Observation is lazy and detached; no diagnostic list enters the checkpoint.
        debug_details: list[dict] | None = None
        if include_debug:
            observe(
                "snapshot",
                "memory_context",
                partial(
                    memory_context_facts,
                    results,
                    emotional_state.value,
                    limit,
                    min_score,
                    directive_count=len(directives),
                    judged={str(fact.memory.id): fact.probability for fact in judged_facts},
                ),
            )

        logger.info(
            "psychological_profile_built",
            user_id=user_id,
            memory_count=len(results),
            directive_count=len(directives),
            subject_count=len(subjects),
            subject_memory_count=len(subject_hits),
            judged_count=len(judged_facts),
            categories=categories,
            emotional_state=emotional_state.value,
            used_embedding=query_embedding is not None,
        )

        return profile_text, emotional_state, debug_details

    except Exception as e:
        logger.error(
            "psychological_profile_build_failed",
            user_id=user_id,
            error=str(e),
        )
        return None, EmotionalState.NEUTRAL, None


async def build_profile_for_lookup(
    user_id: str, query: str
) -> tuple[str | None, EmotionalState, list[dict] | None]:
    """The chat's profile briefing, ranked on a LOOKUP rather than a chat line.

    ``build_psychological_profile`` ranks on the vector it is handed and falls
    back to the most RECENT memories without one — the right degradation for a
    trivial chat line (« ok »), the wrong answer to a question: the phone's
    ``recall_memories`` lookup and the owner call's context passed their query
    with no vector, and were served the ten newest memories whatever was asked
    (ADR-313). A lookup key is embedded as such; without a vector (provider
    down) the recency fallback still answers, as it always did.

    A lookup answers its question: it reads no standing directive (ADR-415), and a
    directive reaches it only when the search finds it, like any memory.

    Args:
        user_id: Whose memories.
        query: What is looked up.

    Returns:
        ``(profile, emotional_state, debug)``, as ``build_psychological_profile``.
    """
    from src.domains.memories.search import embed_lookup

    embedding = await embed_lookup(query, user_id=user_id)
    return await build_psychological_profile(
        user_id, query, query_embedding=embedding, all_directives=False
    )


# =============================================================================
# Recalls: what restarts a passing fact's count of days (ADR-415)
# =============================================================================


async def _update_usage_stats_db(
    memory_ids: list[UUID],
) -> int:
    """Increment usage_count and update last_accessed_at for memories.

    Uses the repository's bulk UPDATE instead of the store's aput pattern.

    Args:
        memory_ids: UUIDs of memories to update.

    Returns:
        Number of memories updated (always equals len(memory_ids) on success).
    """
    from src.infrastructure.database.session import get_db_context

    try:
        async with get_db_context() as db:
            from src.domains.memories.repository import MemoryRepository

            repo = MemoryRepository(db)
            await repo.increment_usage(memory_ids)
            await db.commit()

        logger.debug(
            "memory_usage_stats_updated",
            count=len(memory_ids),
        )
        return len(memory_ids)

    except Exception as e:
        logger.warning(
            "memory_usage_update_failed",
            count=len(memory_ids),
            error=str(e),
        )
        return 0


def _not_yet_counted(memory_ids: list[UUID]) -> list[UUID]:
    """The memories whose use the current turn has not counted yet, now counted.

    The count is shown beside each memory; a turn showing one several times
    (router-entry prefetch, ReAct setup, the response's completion, a lookup)
    used it once. Outside a turn, every use counts.

    Args:
        memory_ids: The memories about to be counted.

    Returns:
        Those the turn had not counted, in order.
    """
    from src.domains.agents.context.runtime_context import runtime_context_if_running

    context = runtime_context_if_running()
    if context is None:
        return memory_ids
    fresh = [memory_id for memory_id in memory_ids if memory_id not in context.counted_memory_ids]
    context.counted_memory_ids.update(fresh)
    return fresh


async def track_memory_usage(
    user_id: str,
    results: list[tuple[Memory, float]],
) -> None:
    """Count a recall for every memory a search found and gave to the model (ADR-415).

    A passing fact's count of days starts again at each recall, so a recall is what
    the model was given: every memory a search found, at the floor that search ran
    with, with no second and higher bar. A memory the recency fallback shows was
    chosen by nothing and is no recall. A turn counts a memory once.

    Called by the profile builder and by the memory search tool (ADR-313); the write
    is scheduled, never awaited.

    Args:
        user_id: Target user ID.
        results: ``(memory, score)`` pairs given to the model.
    """
    recalled_ids = _not_yet_counted(
        [memory.id for memory, score in results if score > UNRANKED_SCORE]
    )

    if not recalled_ids:
        return

    # Fire and forget - don't block the response
    safe_fire_and_forget(
        _update_usage_stats_db(recalled_ids),
        name=f"memory_usage_update_{user_id}",
    )

    logger.debug(
        "memory_usage_tracking_scheduled",
        user_id=user_id,
        total_memories=len(results),
        recalled=len(recalled_ids),
    )


# =============================================================================
# Pre-Planner Memory Facts Extraction
# =============================================================================


async def get_memory_facts_for_query(
    user_id: str,
    query: str,
    limit: int = 5,
    min_score: float | None = None,
) -> list[str] | None:
    """Get memory facts for pre-planner reference resolution.

    Extracts memory content as a list for use by QueryAnalyzerService
    and MemoryReferenceResolutionService to resolve personal references
    like "my wife", "my brother" before planning.

    The query differs from the user message (a clarification response, an
    initiative context, a resolver query), so it is a LOOKUP: it goes through
    the one lookup door (``memories.search``, ADR-313), embedded as a key.

    Results are sorted by (score, importance, usage_count) descending: the
    semantic similarity is the primary signal for a specific query.

    Args:
        user_id: Target user ID.
        query: Current query for semantic matching.
        limit: Maximum memories to retrieve (default: 5).
        min_score: Minimum similarity threshold.

    Returns:
        List of memory content strings, or None if empty/error.
    """
    from src.domains.memories.search import search_memories

    if not user_id:
        return None

    try:
        results = await search_memories(
            UUID(user_id),
            query,
            # Fetch more than needed, then sort by relevance/importance/usage.
            limit=max(limit * 3, 30),
            min_score=settings.memory_min_search_score if min_score is None else min_score,
        )
    except Exception as e:
        logger.warning(
            "memory_facts_extraction_failed",
            user_id=user_id,
            error_type=type(e).__name__,
        )
        return None

    if not results:
        logger.debug("memory_facts_no_results", user_id=user_id)
        return None

    # Semantic similarity is the most critical signal when retrieving facts for
    # a specific query — usage_count as primary key caused targeted reference
    # resolution to miss specific facts (e.g., "my son") in favor of more
    # frequently used but less relevant memories.
    sorted_results = sorted(
        results,
        key=lambda x: (x[1] or 0.0, x[0].importance or 0.5, x[0].usage_count or 0),
        reverse=True,
    )
    facts = [memory.content for memory, _score in sorted_results[:limit] if memory.content]
    if not facts:
        return None

    # Counts only at INFO: the query and the facts are the person's words.
    logger.info(
        "memory_facts_extracted",
        user_id=user_id,
        facts_count=len(facts),
        total_length=sum(len(f) for f in facts),
        fetched_count=len(results),
    )
    return facts
