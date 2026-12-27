"""One reading of « the provider declined to answer » (ADR-303 amendment 2026-11-24).

A refusal reaches LIA as an answer with no text, or with the few words written
before it: Anthropic stops with ``stop_reason: refusal`` and says why in
``stop_details.category``, the OpenAI family sets ``refusal`` beside an empty
content or stops on ``content_filter``, Gemini stops on a ``finish_reason`` of its
own. Read as an answer, it was an empty success: on 2026-11-24 six morning routines
of ten « succeeded » with nothing in the chat, every one a Claude refusal
(``reasoning_extraction``).

Three more went unread until 2026-12-22, found in the installed adapters. The
Responses API writes its refusal as a BLOCK of the content, under a status
« completed », and says a filter in ``incomplete_details``. Gemini stops on what it
was writing (``RECITATION``, ``LANGUAGE``): half a sentence, read as a whole one.
And a question Gemini blocked has no candidate, hence no ``finish_reason``: streamed,
the adapter keeps the feedback on the prompt; buffered, it keeps nothing, and that
answer reads as an empty one.

The predicate reads the provider's own verdict, never the shape of the text,
like ``output_truncation`` beside it; each shape is pinned by a fixture in
``tests/unit/infrastructure/llm/test_output_refusal.py``. What it answers is a
bounded reason, fit for a metric label.

A refusal may come after the answer was written, whole to look at: until 2026-12-22 six
declined answers of six were read as valid ones by the structured output (ADR-275
amendment). :func:`discarded_reason` is what a reader asks BEFORE it reads anything, and
:func:`failed_parse_refusal` the same question where the call raised instead of answering.
"""

from __future__ import annotations

from collections.abc import Mapping
from types import MappingProxyType
from typing import Any, Final

import openai
from langchain_core.exceptions import ModelRefusalError

from src.infrastructure.llm.output_truncation import (
    failed_parse_body,
    is_schema_unmatched,
    responses_incomplete_reason,
)

#: The categories Anthropic names in ``stop_details`` (anthropic 0.122.0,
#: ``RefusalStopDetails``, and ``cryptanalysis``, which Opus 5.5 and the 5.6 pair add:
#: refusal categories page, 2026-12-21); any other value is read as the bare ``refusal``.
_ANTHROPIC_CATEGORIES: Final[frozenset[str]] = frozenset(
    {"cyber", "bio", "cryptanalysis", "frontier_llm", "reasoning_extraction", "general_harms"}
)
#: ``finish_reason`` values langchain-google-genai forwards when Gemini stopped the answer
#: itself, and the reason each is told as. ``OTHER`` (« all other reasons ») is not one:
#: Google does not say whether the text before it is whole.
_GEMINI_STOPPED: Final[Mapping[str, str]] = MappingProxyType(
    {
        "SAFETY": "safety",
        "PROHIBITED_CONTENT": "safety",
        "BLOCKLIST": "safety",
        "SPII": "safety",
        "IMAGE_SAFETY": "safety",
        "IMAGE_PROHIBITED_CONTENT": "safety",
        "RECITATION": "content_filter",
        "LANGUAGE": "content_filter",
        "IMAGE_RECITATION": "content_filter",
    }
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


def _openai_reason(message: Any, metadata: dict[str, Any]) -> str | None:
    """Chat completions and the compatible families, and the Responses API."""
    extra = getattr(message, "additional_kwargs", None)
    beside = extra.get("refusal") if isinstance(extra, dict) else None
    if (isinstance(beside, str) and beside) or _holds_refusal(getattr(message, "content", None)):
        return "refusal"
    filtered = metadata.get("finish_reason") == "content_filter"
    if filtered or responses_incomplete_reason(metadata) == "content_filter":
        return "content_filter"
    return None


def _holds_refusal(content: Any) -> bool:
    """Whether list-shaped content holds a refusal the provider wrote."""
    return isinstance(content, list) and any(
        isinstance(block, dict) and block.get("type") == "refusal" and bool(block.get("refusal"))
        for block in content
    )


def _gemini_reason(metadata: dict[str, Any]) -> str | None:
    """An answer Gemini stopped, or a question it blocked before any answer."""
    stopped = _GEMINI_STOPPED.get(metadata.get("finish_reason") or "")
    if stopped is not None:
        return stopped
    feedback = metadata.get("prompt_feedback")
    blocked = feedback.get("block_reason") if isinstance(feedback, dict) else None
    return "safety" if blocked and blocked != "BLOCKED_REASON_UNSPECIFIED" else None


def provider_refusal(message: Any) -> str | None:
    """The reason the provider itself gives for declining to answer, or None.

    Args:
        message: The raw ``AIMessage`` — anything carrying ``response_metadata``,
            ``additional_kwargs`` and ``content``.

    Returns:
        One of :data:`REFUSAL_REASONS` when the provider declares a refusal;
        None on every other answer, on missing or unusable metadata, and on
        anything that is not a message. Doubt never invents a refusal.
    """
    metadata = getattr(message, "response_metadata", None)
    if not isinstance(metadata, dict):
        return None
    return (
        _anthropic_reason(metadata) or _openai_reason(message, metadata) or _gemini_reason(metadata)
    )


def discarded_reason(message: Any) -> str | None:
    """Why nothing in a reply may be used, however whole it looks, or None.

    The provider declined it, or says it does not match the schema it was asked for: both
    vendors' words are to discard what came back. A CUT is not one of them — what was
    written before it is exact, and a whole answer at the edge of its budget is an answer.

    Args:
        message: The raw ``AIMessage`` — anything carrying ``response_metadata``.

    Returns:
        One of :data:`REFUSAL_REASONS`, ``schema_unmatched``, or None.
    """
    return provider_refusal(message) or (
        "schema_unmatched" if is_schema_unmatched(message) else None
    )


def failed_parse_refusal(error: BaseException | None) -> str | None:
    """The refusal behind a call that raised INSTEAD of answering, or None.

    Two libraries meet a refusal before LIA does. LangChain's structured output raises
    ``ModelRefusalError`` around the reply its provider declined, for every family
    (langchain-core 1.7.5; the OpenAI family raises its subclass on a filter too). And
    an answer its filter stopped fails the parse the OpenAI SDK makes itself, before
    any message exists (``output_truncation.failed_parse_body``).

    Args:
        error: What the model call raised.

    Returns:
        For LangChain's refusal, the reason the declined reply gives
        (:func:`provider_refusal`), ``refusal`` when it gives none or carries no
        reply; ``content_filter`` on the SDK's explicit verdict; None otherwise.
    """
    if isinstance(error, ModelRefusalError):
        return provider_refusal(error.raw_message) or "refusal"
    if isinstance(error, openai.ContentFilterFinishReasonError):
        return "content_filter"
    reason = responses_incomplete_reason(failed_parse_body(error) or {})
    return reason if reason == "content_filter" else None


__all__ = ["REFUSAL_REASONS", "discarded_reason", "failed_parse_refusal", "provider_refusal"]
