"""
Fallback Response Service - Elegant LLM-based fallback responses.

Provides graceful fallback responses when the pipeline fails to generate content.
Instead of hardcoded messages, generates contextual responses via LLM.

Usage:
    from src.domains.agents.services.fallback_response import generate_fallback_response

    async for chunk, content in generate_fallback_response(user_query, run_id):
        yield chunk
"""

from collections.abc import AsyncGenerator, Callable
from contextlib import suppress
from typing import TYPE_CHECKING, Any

from src.domains.agents.prompts import load_prompt
from src.infrastructure.llm.answer_text import streamed_answer
from src.infrastructure.observability.logging import get_logger

if TYPE_CHECKING:
    from src.domains.agents.api.schemas import ChatStreamChunk

logger = get_logger(__name__)


def get_simple_fallback_message(language: str | None = None) -> str:
    """Localized last-resort message when the fallback LLM also fails.

    Delegates to the central SSE error-message i18n mechanism (6 languages)
    — never an inline hardcoded string (audit wave 2, N-99).

    Args:
        language: Raw user locale; the declared language when absent (ADR-323).

    Returns:
        Localized fallback message.
    """
    from src.core.i18n import resolve_language
    from src.domains.agents.api.error_messages import SSEErrorMessages

    lang = resolve_language(language)
    return SSEErrorMessages.simple_fallback(lang)


async def generate_fallback_response(
    user_query: str,
    run_id: str,
    format_chunk_fn: Callable[..., Any],
    config: Any = None,
    user_id: str | None = None,
    language: str | None = None,
) -> AsyncGenerator[tuple[ChatStreamChunk, str]]:
    """
    Generate an elegant fallback response via LLM.

    When the pipeline fails to produce a response (e.g., wrong intent classification,
    no data found), this generates a contextual, helpful response that:
    - Acknowledges the user's query
    - Explains the situation naturally
    - Suggests next steps

    Args:
        user_query: The original user query
        run_id: For logging/tracing context
        format_chunk_fn: Function to format content into ChatStreamChunk (e.g., service.format_token_chunk)
        config: Optional RunnableConfig with TokenTrackingCallback for billing tracking
        user_id: User UUID string for psyche context.
        language: User's language for the localized last-resort message.

    Yields:
        tuple[ChatStreamChunk, str]: (formatted chunk, content fragment)

    Example:
        async for chunk, content in generate_fallback_response(
            user_query="where does John live?",
            run_id="abc123",
            format_chunk_fn=streaming_service.format_token_chunk,
            config=runnable_config,  # For token tracking
        ):
            yield chunk
            total_content += content
    """
    from src.infrastructure.llm import get_llm
    from src.infrastructure.llm.invoke_helpers import enrich_config_with_node_metadata

    logger.info(
        "fallback_response_generating",
        run_id=run_id,
        query_length=len(user_query) if user_query else 0,
    )

    # Resolve psyche context before template formatting
    psyche_block = ""
    user_model_block = ""
    if user_id:
        # Psyche injection is best-effort
        with suppress(Exception):
            from src.domains.psyche.service import build_psyche_prompt_block

            psyche_block = await build_psyche_prompt_block(user_id=user_id, user_timezone=None)
        # Journal portrait injection is best-effort
        with suppress(Exception):
            from src.domains.journals.portrait_builder import (
                build_journal_user_model_block,
            )

            user_model_block = await build_journal_user_model_block(
                user_id=user_id, format="brief", flow="fallback"
            )

    # Build the prompt
    prompt = load_prompt("fallback_response_prompt").format(
        user_query=user_query or "unavailable query",
        psyche_context=psyche_block,
    )
    if user_model_block:
        prompt += "\n\n" + user_model_block

    shown = ""
    try:
        # Use response LLM for consistency with main response generation
        llm = get_llm("response")

        # Enrich config with node metadata for token tracking
        enriched_config = (
            enrich_config_with_node_metadata(config, "fallback_response") if config else None
        )

        async for words in streamed_answer(llm.astream(prompt, config=enriched_config)):
            shown += words
            yield (format_chunk_fn(words), words)

        logger.info(
            "fallback_response_completed",
            run_id=run_id,
        )

    except Exception as e:
        # The model failed, said nothing or did not finish: nobody answers after this, so
        # the written sentence does, under the words already on the screen.
        logger.warning(
            "fallback_response_llm_failed",
            run_id=run_id,
            error=str(e),
            error_type=type(e).__name__,
        )
        simple_message = get_simple_fallback_message(language)
        if shown.strip():
            simple_message = f"\n\n{simple_message}"
        yield (format_chunk_fn(simple_message), simple_message)


__all__ = [
    "generate_fallback_response",
    "get_simple_fallback_message",
]
