"""
Unit tests for fallback response service.

Tests for the graceful fallback response generation when the pipeline fails.
"""

from collections.abc import AsyncIterator
from unittest.mock import MagicMock, patch

import pytest
from langchain_core.messages import AIMessageChunk

from src.domains.agents.services.fallback_response import (
    generate_fallback_response,
    get_simple_fallback_message,
)
from tests.helpers.model_answers import REASONING


class TestSimpleFallbackMessage:
    """Tests for the localized last-resort message (audit wave 2, N-99)."""

    def test_fallback_message_is_french_with_accents(self):
        """French message carries proper diacritics (was accent-less)."""
        message = get_simple_fallback_message("fr")
        assert "Je n'ai pas trouvé les informations demandées" in message
        assert "reformuler" in message

    def test_fallback_message_localized_for_english_user(self):
        """An EN user gets English, not French (N-99 criterion)."""
        message = get_simple_fallback_message("en")
        assert "could not find" in message.lower()
        assert "Je n'ai pas" not in message

    @pytest.mark.parametrize("language", ["fr", "en", "es", "de", "it", "zh", "zh-CN"])
    def test_fallback_message_never_empty(self, language):
        """Every supported locale (including zh spelling) yields a message."""
        assert len(get_simple_fallback_message(language)) > 0

    def test_fallback_message_chinese_reachable_via_zh(self):
        """Frontend spelling 'zh' reaches the zh-CN message."""
        assert get_simple_fallback_message("zh") == get_simple_fallback_message("zh-CN")


class TestGenerateFallbackResponse:
    """Tests for generate_fallback_response async generator."""

    @pytest.mark.asyncio
    @patch("src.domains.agents.prompts.load_prompt")
    @patch("src.infrastructure.llm.get_llm")
    async def test_fallback_on_llm_error(self, mock_get_llm, mock_load_prompt):
        """Test that simple fallback message is used when LLM fails."""
        mock_load_prompt.return_value.format.return_value = "prompt text"

        # Mock LLM to raise exception
        mock_llm = MagicMock()
        mock_llm.astream.side_effect = Exception("LLM error")
        mock_get_llm.return_value = mock_llm

        format_fn = MagicMock(return_value={"type": "token"})

        results = []
        async for chunk, content in generate_fallback_response(
            user_query="test",
            run_id="run_error",
            format_chunk_fn=format_fn,
        ):
            results.append((chunk, content))

        assert len(results) == 1
        assert results[0][1] == get_simple_fallback_message()
        format_fn.assert_called_with(get_simple_fallback_message())

    @pytest.mark.asyncio
    @patch("src.domains.agents.prompts.load_prompt")
    @patch("src.infrastructure.llm.get_llm")
    async def test_handles_timeout_error(self, mock_get_llm, mock_load_prompt):
        """Test that timeout error falls back gracefully."""
        mock_load_prompt.return_value.format.return_value = "prompt text"

        mock_llm = MagicMock()
        mock_llm.astream.side_effect = TimeoutError("Request timed out")
        mock_get_llm.return_value = mock_llm

        format_fn = MagicMock(return_value={"type": "token"})

        results = []
        async for chunk, content in generate_fallback_response(
            user_query="test query",
            run_id="run_timeout",
            format_chunk_fn=format_fn,
        ):
            results.append((chunk, content))

        assert len(results) == 1
        assert results[0][1] == get_simple_fallback_message()

    @pytest.mark.asyncio
    @patch("src.domains.agents.prompts.load_prompt")
    @patch("src.infrastructure.llm.get_llm")
    async def test_handles_connection_error(self, mock_get_llm, mock_load_prompt):
        """Test that connection error falls back gracefully."""
        mock_load_prompt.return_value.format.return_value = "prompt text"

        mock_llm = MagicMock()
        mock_llm.astream.side_effect = ConnectionError("Connection refused")
        mock_get_llm.return_value = mock_llm

        format_fn = MagicMock(return_value={"type": "token"})

        results = []
        async for chunk, content in generate_fallback_response(
            user_query="query",
            run_id="run_conn",
            format_chunk_fn=format_fn,
        ):
            results.append((chunk, content))

        assert len(results) == 1
        assert results[0][1] == get_simple_fallback_message()

    @staticmethod
    async def _shown(*chunks: AIMessageChunk) -> list[str]:
        async def stream(*_args: object, **_kwargs: object) -> AsyncIterator[AIMessageChunk]:
            for chunk in chunks:
                yield chunk

        with (
            patch(
                "src.domains.agents.services.fallback_response.load_prompt", return_value="prompt"
            ),
            patch("src.infrastructure.llm.get_llm", return_value=MagicMock(astream=stream)),
        ):
            return [
                content
                async for _chunk, content in generate_fallback_response(
                    user_query="test", run_id="run_stream", format_chunk_fn=str, language="fr"
                )
            ]

    async def test_the_words_are_shown_as_they_come(self):
        shown = await self._shown(
            AIMessageChunk([REASONING]), AIMessageChunk("Bon"), AIMessageChunk("jour")
        )

        assert shown == ["Bon", "jour"]

    @pytest.mark.parametrize(
        "chunks",
        [
            [],
            [AIMessageChunk([REASONING])],
            [AIMessageChunk(" "), AIMessageChunk("\n")],
            [AIMessageChunk("", response_metadata={"stop_reason": "refusal"})],
        ],
        ids=["nothing", "reasoning-alone", "blanks", "declined"],
    )
    async def test_a_model_that_says_nothing_leaves_the_written_sentence(self, chunks):
        """This is the last resort of a turn: behind it, the person reads an empty bubble."""
        shown = await self._shown(*chunks)

        assert shown[-1] == get_simple_fallback_message("fr")
        assert not "".join(shown[:-1]).strip()

    async def test_words_that_stop_halfway_are_followed_by_the_written_sentence(self):
        """What is on the screen stays there; the person is told that it ends there."""
        shown = await self._shown(
            AIMessageChunk("Je n'ai trouvé"),
            AIMessageChunk("", response_metadata={"stop_reason": "max_tokens"}),
        )

        assert "".join(shown) == f"Je n'ai trouvé\n\n{get_simple_fallback_message('fr')}"
