"""One source-owned management projection for the UI and explicit assistant reads."""

from src.domains.memories.forgetting import fades_at
from src.domains.memories.models import Memory
from src.domains.memories.schemas import MemoryResponse


def memory_to_response(memory: Memory, fading_days: int | None) -> MemoryResponse:
    """Expose the same display fields without embeddings, usage writes or biometrics.

    Args:
        memory: The stored row.
        fading_days: The count its owner's passing facts fade by
            (``forgetting.fading_days_of``), which dates when it fades; None while
            nothing fades for that account.

    Returns:
        The projection every reader shows.
    """
    return MemoryResponse(
        id=str(memory.id),
        content=memory.content or "",
        category=memory.category or "personal",
        emotional_weight=memory.emotional_weight or 0,
        trigger_topic=memory.trigger_topic or "",
        usage_nuance=memory.usage_nuance or "",
        importance=0.7 if memory.importance is None else memory.importance,
        created_at=memory.created_at,
        updated_at=memory.updated_at,
        pinned=memory.pinned or False,
        usage_count=memory.usage_count or 0,
        last_accessed_at=memory.last_accessed_at,
        fades_at=fades_at(memory, fading_days),
    )
