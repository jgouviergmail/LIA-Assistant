"""Optional memory facts: bounded factories, separate from learning and prompt assembly."""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from typing import TYPE_CHECKING

from src.core.constants import DEBUG_OBSERVATION_PROJECTION_NODES
from src.core.debug_observation import observe

if TYPE_CHECKING:
    from src.domains.memories.models import Memory


def observe_memory_result(
    run_id: str | None,
    *,
    reason: str | None = None,
    enabled: bool = True,
    outcomes: Sequence[Mapping[str, object]] = (),
    error: Exception | None = None,
) -> None:
    """Offer applied results; a missing parent run is not guessed from another caller."""
    if run_id is None:
        return
    observe(
        "extraction",
        "memory_extraction",
        lambda: {
            "enabled": enabled,
            "extracted_memories": outcomes,
            "skipped_reason": reason,
            "error_type": type(error).__name__ if error else None,
        },
        run_id=run_id,
        status="error" if error else "not_used" if reason or not enabled else "completed",
    )


def existing_memory_facts(results: Sequence[tuple[Memory, float]]) -> dict[str, object]:
    """Read attached rows only while the producer's accepted factory runs."""
    return {
        "existing_count": len(results),
        "existing_similar": [
            {
                "content": memory.content or "",
                "category": memory.category or "unknown",
                "score": round(score, 3),
            }
            for memory, score in results[:DEBUG_OBSERVATION_PROJECTION_NODES]
        ],
        "truncated": len(results) > DEBUG_OBSERVATION_PROJECTION_NODES,
    }


def memory_context_facts(
    results: Sequence[tuple[Memory, float]],
    emotion: str,
    limit: int,
    min_score: float,
    *,
    directive_count: int = 0,
) -> dict[str, object]:
    """The injection's observed selections and bounds; no second search."""
    return {
        "memory_count": len(results),
        "directive_count": directive_count,
        "emotional_state": emotion,
        "max_results": limit,
        "min_score": min_score,
        "memories": [
            {
                "content": (memory.content or "")[:200],
                "category": memory.category or "unknown",
                "score": round(score, 4),
                "emotional_weight": memory.emotional_weight,
            }
            for memory, score in results[:DEBUG_OBSERVATION_PROJECTION_NODES]
        ],
        "truncated": len(results) > DEBUG_OBSERVATION_PROJECTION_NODES,
    }
