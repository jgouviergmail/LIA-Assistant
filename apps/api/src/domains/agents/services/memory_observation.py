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
    judged: Mapping[str, float] | None = None,
) -> dict[str, object]:
    """The injection's observed selections and bounds; no second search.

    Each fact says where it comes from: the similarity search, or the turn's memory
    judge, which added it — with the probability the judge gave it (plan 2026-12-22).

    Args:
        results: The memories the profile serves, with their score.
        emotion: The emotional state they weigh to.
        limit: The search's maximum.
        min_score: The search's similarity floor.
        directive_count: How many directives were read whole beside them.
        judged: The facts the judge added, by id, with its probability.

    Returns:
        The facts the panel shows, bounded.
    """
    added = judged or {}

    def shown(memory: Memory, score: float) -> dict[str, object]:
        probability = added.get(str(memory.id))
        entry: dict[str, object] = {
            "content": (memory.content or "")[:200],
            "category": memory.category or "unknown",
            "score": round(score, 4),
            "emotional_weight": memory.emotional_weight,
            "origin": "search" if probability is None else "judge",
        }
        if probability is not None:
            entry["probability"] = round(probability, 4)
        return entry

    return {
        "memory_count": len(results),
        "directive_count": directive_count,
        "judged_count": len(added),
        "emotional_state": emotion,
        "max_results": limit,
        "min_score": min_score,
        "memories": [
            shown(memory, score) for memory, score in results[:DEBUG_OBSERVATION_PROJECTION_NODES]
        ],
        "truncated": len(results) > DEBUG_OBSERVATION_PROJECTION_NODES,
    }
