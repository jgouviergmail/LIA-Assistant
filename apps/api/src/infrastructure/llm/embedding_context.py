"""
Context Variables for Embedding Token Tracking.

Provides a mechanism to propagate user context to GeminiRetrievalEmbeddings
for database persistence of embedding token costs.

Problem:
    LangGraph's AsyncPostgresStore calls embeddings "behind the scenes"
    during asearch() and aput() operations. The embeddings wrapper doesn't
    have access to user_id, conversation_id, etc. needed for DB persistence.

Solution:
    Use Python ContextVar to propagate context from the calling code
    (memory_extractor.py) to the embeddings wrapper. The wrapper reads
    the context and persists tokens to the database.

Architecture:
    memory_extractor.py                 GeminiRetrievalEmbeddings
         │                                      │
         ├─► set_embedding_context()            │
         │                                      │
         ├─► store.asearch()  ─────────────────►├─► embed_query()
         │                                      │     │
         │                                      │     ├─► get_embedding_context()
         │                                      │     │
         │                                      │     └─► _persist_embedding_tokens()
         │                                      │
         └─► clear_embedding_context()          │

Usage:
    >>> from src.infrastructure.llm.embedding_context import (
    ...     set_embedding_context,
    ...     clear_embedding_context,
    ... )
    >>>
    >>> # Set context before store operations
    >>> set_embedding_context(
    ...     user_id="user-123",
    ...     session_id="session-456",
    ...     conversation_id="conv-789",
    ... )
    >>>
    >>> # Store operations will now track embedding tokens to DB
    >>> await store.asearch(namespace, query="...")
    >>> await store.aput(namespace, key="...", value={...})
    >>>
    >>> # Clear context when done
    >>> clear_embedding_context()

References:
    - Python ContextVars: https://docs.python.org/3/library/contextvars.html
    - Similar pattern: LangChain callbacks use contextvars
"""

from contextvars import ContextVar
from dataclasses import dataclass
from uuid import UUID

from src.core.context import current_tracker
from src.domains.usage_limits.instance_spend import record_instance_llm_spend
from src.infrastructure.observability.debug_model import ObservedModel
from src.infrastructure.observability.logging import get_logger
from src.infrastructure.proactive.tracking import settle_known_billing

logger = get_logger(__name__)


@dataclass
class EmbeddingTrackingContext:
    """
    Context data for embedding token tracking.

    Contains all information needed to persist embedding tokens
    to the database for user statistics.

    Attributes:
        user_id: User ID for statistics attribution
        session_id: Session ID for logging/grouping
        conversation_id: Optional conversation UUID for linking
    """

    user_id: str
    session_id: str
    conversation_id: str | None = None
    run_id: str | None = None


# Global ContextVar for embedding tracking
# None means no account attribution; the instance still owns the spend.
_embedding_context: ContextVar[EmbeddingTrackingContext | None] = ContextVar(
    "embedding_tracking_context",
    default=None,
)


def set_embedding_context(
    user_id: str,
    session_id: str,
    conversation_id: str | None = None,
    run_id: str | None = None,
) -> None:
    """
    Set embedding tracking context for the current async context.

    Call this BEFORE any store operations (asearch, aput) that
    trigger embeddings. The GeminiRetrievalEmbeddings wrapper will
    read this context and persist tokens to the database.

    Args:
        user_id: User ID for statistics
        session_id: Session ID for logging
        conversation_id: Optional conversation UUID
        run_id: Optional run ID to merge costs into an existing
            TrackingContext (e.g. the main conversation run_id).
            If None, persist_embedding_tokens generates its own.
    """
    context = EmbeddingTrackingContext(
        user_id=user_id,
        session_id=session_id,
        conversation_id=conversation_id,
        run_id=run_id,
    )
    _embedding_context.set(context)

    logger.debug(
        "embedding_context_set",
        user_id=user_id,
        session_id=session_id,
        conversation_id=conversation_id,
        run_id=run_id,
    )


def get_embedding_context() -> EmbeddingTrackingContext | None:
    """
    Get current embedding tracking context.

    Returns None if no context is set.
    Used by GeminiRetrievalEmbeddings to resolve the account, if any.

    Returns:
        Current EmbeddingTrackingContext or None
    """
    return _embedding_context.get()


def clear_embedding_context() -> None:
    """
    Clear embedding tracking context.

    Call this after store operations are complete to prevent
    accidental token attribution to the wrong user.
    """
    _embedding_context.set(None)
    logger.debug("embedding_context_cleared")


def restore_embedding_context(previous: EmbeddingTrackingContext | None) -> None:
    """A nested source run restores the exact caller object, including future context fields."""
    _embedding_context.set(previous)


def embedding_owner() -> str | UUID | None:
    """Resolve the same attribution for admission and billing, tracker first."""
    tracker = current_tracker.get()
    if tracker is not None:
        return tracker.user_id
    context = get_embedding_context()
    return context.user_id if context is not None else None


async def persist_embedding_tokens(
    model_name: str,
    token_count: int,
    cost_usd: float,
    operation: str,
    duration_ms: float = 0.0,
    started_at: float | None = None,
    provider: str | None = None,
) -> None:
    """
    Record embedding tokens for tracking and billing.

    Three strategies (in priority order):
    1. If a conversation TrackingContext is active (via current_tracker ContextVar),
       record directly into it. This makes embedding calls visible in the debug panel
       and ensures they are persisted with the conversation's run_id.
    2. Fallback: if no conversation tracker exists (background operations like RAG
       indexing), create a standalone TrackingContext for separate DB persistence.
    3. Without an account, record the cost in the instance ledger alone.

    Called by GeminiRetrievalEmbeddings after successful embedding.
    Prometheus metrics are emitted independently by GeminiRetrievalEmbeddings.

    Args:
        model_name: Embedding model used (e.g., "gemini-embedding-001")
        token_count: Number of tokens consumed
        cost_usd: Cost in USD, for the log lines only. The persisted cost is
            recomputed by ``record_node_tokens`` from the pricing cache, so the
            two agree only because the caller prices the batch from that same
            cache (``_embedding_cost_usd``) — do not substitute another source.
        operation: Operation type (embed_query, embed_documents)
        duration_ms: Embedding API call duration in milliseconds
        started_at: Provider call's Unix start instant, for its UTC billing day.
        provider: The adapter that sent this model name, for visible diagnostics.
    """
    # Skip zero-token operations
    if token_count == 0:
        return

    # =========================================================================
    # Strategy 1: Record into conversation's main TrackingContext
    # Makes embedding calls visible in debug panel (LLM Calls, Pipeline, etc.)
    # =========================================================================
    conv_tracker = current_tracker.get()
    if conv_tracker is not None:
        try:
            try:
                await settle_known_billing(
                    conv_tracker.record_node_tokens(
                        node_name=f"embedding_{operation}",
                        model_name=model_name,
                        prompt_tokens=token_count,
                        completion_tokens=0,
                        cached_tokens=0,
                        cache_write_tokens=0,
                        duration_ms=duration_ms,
                        call_type="embedding",
                        observed_model=ObservedModel.from_embedding(provider, model_name),
                        started_at=started_at,
                    )
                )
            finally:
                # The cache's shielded task may finish after the initiating turn.
                # The tracker supports serialized incremental commits; filing here
                # leaves no late bill waiting for a scope that has already closed.
                await conv_tracker.commit()
            logger.info(
                "embedding_tokens_recorded_in_conversation_tracker",
                model_name=model_name,
                token_count=token_count,
                cost_usd=round(cost_usd, 6),
                operation=operation,
                duration_ms=round(duration_ms, 1),
                run_id=conv_tracker.run_id,
            )
        except Exception as e:
            # Graceful degradation - never break embeddings for tracking failure
            logger.error(
                "embedding_tokens_conversation_tracker_failed",
                model_name=model_name,
                token_count=token_count,
                operation=operation,
                error_type=type(e).__name__,
            )
            logger.debug("embedding_tracker_failure_details", exc_info=e)
        # Always return after Strategy 1 attempt (success or failure).
        # Do NOT fall through to Strategy 2: creating a new TrackingContext
        # would overwrite current_tracker ContextVar (the bug we're fixing).
        return

    # =========================================================================
    # Strategy 2: Standalone persistence (background ops without conversation)
    # e.g., RAG indexing, system space embedding, scheduled tasks
    # =========================================================================
    context = get_embedding_context()

    # No account is an instance expense, never an exemption from accounting.
    try:
        owner = UUID(context.user_id) if context is not None else None
    except ValueError, TypeError, AttributeError:
        owner = None
    if owner is None or context is None:
        await record_instance_llm_spend(
            surface="embedding",
            model_name=model_name,
            tokens_in=token_count,
            tokens_out=0,
            tokens_cache_write=0,
            started_at=started_at,
        )
        return

    try:
        # Import here to avoid circular dependencies
        from src.domains.chat.service import TrackingContext

        # Convert cost to EUR via pricing cache (dynamic ECB rate)
        from src.infrastructure.cache.pricing_cache import get_cached_usd_eur_rate

        cost_eur = cost_usd * get_cached_usd_eur_rate()

        # Use run_id from context if provided (merges into existing
        # conversation MessageTokenSummary), otherwise generate unique one
        import uuid

        run_id = context.run_id or f"embed_{uuid.uuid4().hex[:12]}"

        # Parse conversation_id if provided
        conv_uuid: UUID | None = None
        if context.conversation_id:
            try:
                conv_uuid = UUID(context.conversation_id)
            except ValueError:
                logger.warning(
                    "embedding_tokens_invalid_conversation_id",
                    conversation_id=context.conversation_id,
                )

        # Create TrackingContext for persistence
        async with TrackingContext(
            run_id=run_id,
            user_id=owner,
            session_id=context.session_id,
            conversation_id=conv_uuid,
            auto_commit=True,
        ) as tracker:
            # Record as embedding node (input tokens only, no output)
            await settle_known_billing(
                tracker.record_node_tokens(
                    node_name=f"embedding_{operation}",
                    model_name=model_name,
                    prompt_tokens=token_count,  # Embeddings use "input" tokens
                    completion_tokens=0,  # No output tokens for embeddings
                    cached_tokens=0,  # No caching for embeddings
                    cache_write_tokens=0,
                    call_type="embedding",
                    observed_model=ObservedModel.from_embedding(provider, model_name),
                    duration_ms=duration_ms,
                    started_at=started_at,
                )
            )

        logger.info(
            "embedding_tokens_persisted",
            user_id=context.user_id,
            session_id=context.session_id,
            conversation_id=context.conversation_id,
            model_name=model_name,
            token_count=token_count,
            cost_usd=round(cost_usd, 6),
            cost_eur=round(cost_eur, 6),
            operation=operation,
        )

    except Exception as e:
        # Graceful degradation - never break embeddings for persistence failure
        logger.error(
            "embedding_tokens_persistence_failed",
            user_id=context.user_id if context else "unknown",
            model_name=model_name,
            token_count=token_count,
            error_type=type(e).__name__,
        )
        logger.debug("embedding_persistence_failure_details", exc_info=e)
