"""One reading of « the provider declined to answer » (ADR-303 amendment 2026-11-24).

A refusal reaches LIA as an answer with no text: Anthropic stops with
``stop_reason: refusal`` and says why in ``stop_details.category``, the OpenAI
family sets ``refusal`` beside an empty content or stops on ``content_filter``,
Gemini stops on a safety ``finish_reason``. Read as an answer, it was an empty
success: on 2026-11-24 six morning routines of ten « succeeded » with nothing in
the chat, every one a Claude refusal (``reasoning_extraction``).

The predicate reads the provider's own verdict, never the shape of the text,
like ``output_truncation`` beside it; each shape is pinned by a fixture in
``tests/unit/infrastructure/llm/test_output_refusal.py``. What it answers is a
bounded reason, fit for a metric label.
"""

from __future__ import annotations

from typing import Any, Final

#: The categories Anthropic names in ``stop_details`` (anthropic 0.122.0,
#: ``RefusalStopDetails``); any other value is read as the bare ``refusal``.
_ANTHROPIC_CATEGORIES: Final[frozenset[str]] = frozenset(
    {"cyber", "bio", "frontier_llm", "reasoning_extraction", "general_harms"}
)
#: ``finish_reason`` values langchain-google-genai forwards for a blocked answer.
_GEMINI_BLOCKED: Final[frozenset[str]] = frozenset(
    {"SAFETY", "PROHIBITED_CONTENT", "BLOCKLIST", "SPII", "IMAGE_SAFETY"}
)
#: Every reason :func:`provider_refusal` may answer.
REFUSAL_REASONS: Final[frozenset[str]] = _ANTHROPIC_CATEGORIES | {
    "refusal",
    "content_filter",
    "safety",
}


def _anthropic_reason(metadata: dict[str, Any]) -> str | None:
    if metadata.get("stop_reason") != "refusal":
        return None
    details = metadata.get("stop_details")
    category = details.get("category") if isinstance(details, dict) else None
    return category if category in _ANTHROPIC_CATEGORIES else "refusal"


def provider_refusal(message: Any) -> str | None:
    """The reason the provider itself gives for declining to answer, or None.

    Args:
        message: The raw ``AIMessage`` — anything carrying ``response_metadata``
            and ``additional_kwargs``.

    Returns:
        One of :data:`REFUSAL_REASONS` when the provider declares a refusal;
        None on every other answer, on missing or unusable metadata, and on
        anything that is not a message. Doubt never invents a refusal.
    """
    metadata = getattr(message, "response_metadata", None)
    if not isinstance(metadata, dict):
        return None
    anthropic = _anthropic_reason(metadata)
    if anthropic is not None:
        return anthropic
    extra = getattr(message, "additional_kwargs", None)
    if isinstance(extra, dict) and isinstance(extra.get("refusal"), str) and extra["refusal"]:
        return "refusal"  # OpenAI chat completions and the compatible families
    finish = metadata.get("finish_reason")
    if finish == "content_filter":
        return "content_filter"
    return "safety" if finish in _GEMINI_BLOCKED else None


__all__ = ["REFUSAL_REASONS", "provider_refusal"]
