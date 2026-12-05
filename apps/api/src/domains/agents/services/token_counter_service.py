"""
TokenCounterService: count the tokens of a text or of messages.

Used where a size must be known before a model is called: the compaction
service (``compaction_service.py``) and the conversation usage reading
(``conversations/usage.py``).

Architecture:
- Uses tiktoken for accurate OpenAI-compatible counting
- Caches tokenizer instance for performance

The progressive catalogue fallback this module also carried (prompt
pre-count, four thresholds, five fallback levels) had no caller in
production and left on 2026-12-04 with the four ``TOKEN_THRESHOLD_*``
settings only it read (ADR-107, amendment of that day): the planner's
catalogue is filtered by ``SmartCatalogueService`` from the turn catalogue
(ADR-280).

Created: 2025-11-18
"""

from __future__ import annotations

from typing import TYPE_CHECKING

import structlog
import tiktoken
from langchain_core.messages import BaseMessage

from src.infrastructure.llm.message_view import stored_model_view

if TYPE_CHECKING:
    from src.core.config import Settings

logger = structlog.get_logger(__name__)


class TokenCounterService:
    """
    Service for counting tokens before a model is called.

    Thread Safety:
        Uses cached tiktoken encoder, safe for concurrent use.

    Example:
        counter = TokenCounterService()
        token_count = counter.count_messages_tokens(messages)
    """

    def __init__(self, model_name: str = "gpt-4", settings: Settings | None = None):
        """
        Initialize token counter service.

        Args:
            model_name: Model name for tokenizer selection.
                        Uses cl100k_base for GPT-4/Claude compatibility.
            settings: Optional Settings object naming the encoding.
                      If None, ``o200k_base`` is used.
        """
        # Use configurable encoding from settings, or default to o200k_base
        encoding_name = settings.token_encoding_name if settings else "o200k_base"
        try:
            self.encoder = tiktoken.get_encoding(encoding_name)
        except Exception as e:
            logger.warning("token_counter_encoding_fallback", error=str(e), fallback="o200k_base")
            self.encoder = tiktoken.get_encoding("o200k_base")

        self.model_name = model_name
        self._cache: dict[int, int] = {}

    def count_tokens(self, text: str) -> int:
        """
        Count tokens in a text string.

        Uses caching for repeated strings to improve performance.

        Args:
            text: Text to count tokens for

        Returns:
            Number of tokens
        """
        if not text:
            return 0

        # Check cache for common strings
        cache_key = hash(text) if len(text) < 10000 else None
        if cache_key and cache_key in self._cache:
            return self._cache[cache_key]

        try:
            token_count = len(self.encoder.encode(text))

            # Cache small strings
            if cache_key and len(self._cache) < 1000:
                self._cache[cache_key] = token_count

            return token_count
        except Exception as e:
            logger.warning("token_counter_encode_error", error=str(e), text_length=len(text))
            # Fallback: rough estimate (4 chars per token)
            return len(text) // 4

    def count_message_tokens(self, message: BaseMessage) -> int:
        """
        Count tokens in a LangChain message.

        Accounts for message overhead (role, formatting).

        Args:
            message: LangChain message object

        Returns:
            Number of tokens including overhead
        """
        view = stored_model_view(message)
        content = view if view is not None else message.text
        base_tokens = self.count_tokens(content)

        # Add overhead for message formatting (role, etc.)
        # Approximately 4 tokens per message
        return base_tokens + 4

    def count_messages_tokens(self, messages: list[BaseMessage]) -> int:
        """
        Count tokens in a list of messages.

        Args:
            messages: List of LangChain messages

        Returns:
            Total token count
        """
        return sum(self.count_message_tokens(msg) for msg in messages)


# =============================================================================
# SINGLETON INSTANCE
# =============================================================================

_token_counter_instance: TokenCounterService | None = None


def get_token_counter(settings: Settings | None = None) -> TokenCounterService:
    """
    Get singleton TokenCounterService instance.

    Args:
        settings: Optional Settings object naming the encoding.
                  Only used on first call (singleton creation).

    Returns:
        Shared TokenCounterService instance
    """
    global _token_counter_instance
    if _token_counter_instance is None:
        _token_counter_instance = TokenCounterService(settings=settings)
    return _token_counter_instance


# =============================================================================
# EXPORTS
# =============================================================================

__all__ = [
    "TokenCounterService",
    "get_token_counter",
]
