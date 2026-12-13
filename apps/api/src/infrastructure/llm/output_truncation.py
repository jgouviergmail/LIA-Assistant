"""One reading of « the provider stopped at its output budget » (ADR-275).

Five adapters spell it five ways, and until 2026-09-08 none of them was read:
a payload cut by ``max_tokens`` reached ``json_recovery``, which closes an open
structure mechanically, and the shortened object validated — a report missing
its last sections was rendered, stored and announced complete (measured: of 100
cuts of a valid document payload, 12 report cuts and 14 deck cuts validated as
SHORTER documents). When the repair did not validate, the call was retried
three times with the same prompt, which cannot complete what the budget cut.

The predicate reads the provider's own verdict, never the shape of the text.
Each shape was read in the installed adapter and is pinned by a fixture in
``tests/unit/infrastructure/llm/test_output_truncation.py``.

One verdict arrives without a message (LS-2 proof, 2026-11-25): langchain-openai
lets the OpenAI SDK parse a Pydantic schema itself, so a strict answer cut at the
budget fails that parse INSIDE the call, and the retry wrapper resent it three
times. :func:`is_failed_parse_truncated` reads the verdict there.

The other unfinished stop is a PAUSE (ADR-404 amendment, 2026-12-07): a provider
running a tool itself — deferred tool loading's search — may pause a long turn,
and the turn goes on when the reply is sent back as is. :func:`is_turn_paused`
reads that verdict, from the provider's own words as well.
"""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any, NoReturn

import httpx
import openai
import structlog

from src.infrastructure.llm.message_text import coerce_content_to_text
from src.infrastructure.llm.structured_output_errors import StructuredOutputTruncatedError

logger = structlog.get_logger(__name__)

#: ``finish_reason`` values meaning « output budget exhausted »: OpenAI chat
#: completions (and the OpenAI-compatible DeepSeek / Perplexity) say ``length``;
#: langchain-google-genai forwards the enum name ``MAX_TOKENS``.
_FINISH_REASONS_TRUNCATED: frozenset[str] = frozenset({"length", "MAX_TOKENS"})


def is_output_truncated(message: Any) -> bool:
    """Whether the provider itself reports the answer as cut at its output budget.

    Args:
        message: The raw ``AIMessage`` — anything carrying ``response_metadata``.

    Returns:
        True on a budget stop; False on every other stop, on missing or
        unusable metadata, and on anything that is not a message. Doubt never
        invents a refusal: only an explicit provider verdict counts.
    """
    metadata = getattr(message, "response_metadata", None)
    if not isinstance(metadata, dict):
        return False
    if metadata.get("finish_reason") in _FINISH_REASONS_TRUNCATED:
        return True
    if metadata.get("stop_reason") == "max_tokens":  # Anthropic
        return True
    if metadata.get("done_reason") == "length":  # Ollama
        return True
    return _responses_api_says_truncated(metadata)


def is_turn_paused(message: Any) -> bool:
    """Whether the provider itself paused the turn this reply belongs to.

    Anthropic says ``stop_reason: "pause_turn"`` when a server-side tool's run
    took long: the reply is unfinished, and the turn continues once it is sent
    back as is. No other provider pauses a turn.

    Args:
        message: The raw ``AIMessage`` — anything carrying ``response_metadata``.

    Returns:
        True on that explicit verdict only; False on every other stop, on
        missing metadata, and on anything that is not a message.
    """
    metadata = getattr(message, "response_metadata", None)
    return isinstance(metadata, dict) and metadata.get("stop_reason") == "pause_turn"


def _responses_api_says_truncated(response: Mapping[str, Any]) -> bool:
    """The OpenAI Responses API's verdict, in its response object or the metadata copying it."""
    details = response.get("incomplete_details")
    return (
        response.get("status") == "incomplete"
        and isinstance(details, dict)
        and details.get("reason") == "max_output_tokens"
    )


def is_failed_parse_truncated(error: BaseException) -> bool:
    """Whether a parse that failed INSIDE the provider call met an answer cut at its budget.

    The OpenAI SDK parses a Pydantic schema itself on the two paths langchain-openai
    hands it one: the Responses API (outside streaming) fails on the cut JSON before
    any message exists, and the adapter attaches the HTTP response to the exception —
    its body is the provider's response object, verdict included; the Chat
    Completions parse says it with its own type.

    Args:
        error: What the model call raised.

    Returns:
        True only on an explicit budget verdict; False on any other failure, on no
        response, and on a body that cannot be read. Doubt never invents a refusal.
    """
    if isinstance(error, openai.LengthFinishReasonError):
        return True
    response = getattr(error, "response", None)
    if not isinstance(response, httpx.Response):
        return False
    try:
        body = response.json()
    except ValueError, httpx.ResponseNotRead:  # not JSON, or never read: no verdict to read
        return False
    return isinstance(body, dict) and _responses_api_says_truncated(body)


def raise_truncated(raw_message: Any, provider: str, schema_name: str) -> NoReturn:
    """Refuse a payload the provider reports as cut — before any rescue shortens it.

    Args:
        raw_message: The raw ``AIMessage`` the provider returned.
        provider: Provider name (logging and error payload).
        schema_name: Target schema name.

    Raises:
        StructuredOutputTruncatedError: Always.
    """
    raw_text = coerce_content_to_text(getattr(raw_message, "content", None) or "")
    # A refusal, not a failure of the model: the provider cut its own output at
    # the budget. The panel of THIS exchange must say so, because the caller
    # sees only an exception (B8).
    from src.core.turn_verdicts import note_verdict

    note_verdict("output_truncated", schema_name[:40])
    logger.warning(
        "structured_output_truncated",
        provider=provider,
        schema=schema_name,
        raw_chars=len(raw_text),
    )
    raise StructuredOutputTruncatedError(
        f"Structured output for {schema_name} was cut at the provider's output budget",
        provider=provider,
        schema_name=schema_name,
        raw_output=raw_text[:2000] or None,
    )
