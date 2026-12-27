"""The RAG budget bounds the rendered words, including metadata and literal tokens."""

from unittest.mock import patch

import pytest
import tiktoken

from src.core.config import settings
from src.domains.rag_spaces.retrieved_context import RAGContext, RAGRetrievedChunk

pytestmark = pytest.mark.unit


def _chunk(content: str, *, index: int = 0) -> RAGRetrievedChunk:
    """A short fact in a space whose real metadata also consumes the budget."""
    return RAGRetrievedChunk(
        content=content,
        score=0.9,
        space_name="資料" * 60,
        original_filename="文書" * 60 + ".pdf",
        chunk_index=index,
    )


def _tokens(text: str) -> int:
    """Measure the rendered output through the configured byte-BPE tokenizer."""
    return len(
        tiktoken.get_encoding(settings.token_encoding_name).encode(text, disallowed_special=())
    )


@pytest.mark.parametrize("context_type", ["user", "system"])
def test_metadata_and_separators_are_inside_the_same_budget(context_type: str) -> None:
    first, second = _chunk("A fact. " * 200), _chunk("Another fact.", index=1)
    context = RAGContext([first, second], 1, 2, context_type)
    budget = _tokens(RAGContext([first], 1, 2, context_type).to_prompt_context())
    assert _tokens(context.to_prompt_context()) > budget

    result = context.truncate_to_token_budget(budget)

    assert result.chunks == [first]
    assert _tokens(result.to_prompt_context()) <= budget
    assert context.chunks == [first, second]
    assert (result.spaces_searched, result.total_results, result.context_type) == (
        1,
        2,
        context_type,
    )


@pytest.mark.parametrize("words", ["資料整理", "écriture", "研究🧪", "<|endoftext|>"])
def test_missing_tokenizer_uses_a_conservative_bound_on_the_whole_rendering(words: str) -> None:
    context = RAGContext([_chunk(words * 20)], 1, 1)
    rendered_bytes = len(context.to_prompt_context().encode("utf-8"))

    with patch("tiktoken.get_encoding", side_effect=OSError("Assets unavailable")):
        refused = context.truncate_to_token_budget(rendered_bytes - 1)
        accepted = context.truncate_to_token_budget(rendered_bytes)

    assert refused.chunks == []
    assert accepted.chunks == context.chunks
    assert len(accepted.to_prompt_context().encode("utf-8")) <= rendered_bytes


def test_special_token_looking_words_remain_literal_external_content() -> None:
    context = RAGContext([_chunk("Quoted document: <|endoftext|>")], 1, 1)
    budget = _tokens(context.to_prompt_context())

    result = context.truncate_to_token_budget(budget)

    assert result.chunks == context.chunks
    assert "<|endoftext|>" in result.to_prompt_context()
    assert _tokens(result.to_prompt_context()) <= budget
