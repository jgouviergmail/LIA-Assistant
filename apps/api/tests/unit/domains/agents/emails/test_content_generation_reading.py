"""The e-mail LIA is about to send is read from an answer its provider stands by.

The model writes it as a JSON by hand: declined, it looked like any other letter, subject and
body, and went out (ADR-285 amendment 2026-12-22).
"""

from __future__ import annotations

from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from langchain_core.messages import AIMessage

from src.domains.agents.emails.content_generation import (
    NOTE_TO_SELF_RECIPIENT,
    ContentGenerationError,
    generate_email_content,
)
from tests.helpers.model_answers import cut, declined, in_blocks, wordless

pytestmark = pytest.mark.unit
_LETTER = '{"subject": "Vendredi", "body": "On se voit à 10 h."}'


async def _written_from(reply: AIMessage) -> dict[str, str]:
    llm = MagicMock()
    llm.ainvoke = AsyncMock(return_value=reply)
    with patch("src.domains.agents.emails.content_generation.get_llm", return_value=llm):
        return dict(await generate_email_content("propose vendredi", NOTE_TO_SELF_RECIPIENT, "fr"))


@pytest.mark.parametrize(
    "reply",
    [in_blocks(_LETTER), in_blocks(f"```json\n{_LETTER}\n```"), cut(_LETTER)],
    ids=["finished", "fenced", "whole-at-the-edge-of-its-budget"],
)
async def test_a_whole_letter_is_the_letter(reply: AIMessage) -> None:
    assert await _written_from(reply) == {"subject": "Vendredi", "body": "On se voit à 10 h."}


@pytest.mark.parametrize(
    "reply",
    [declined(_LETTER), cut(_LETTER[:-9]), wordless()],
    ids=["declined", "cut", "wordless"],
)
async def test_what_is_no_letter_is_a_failure_never_a_text_to_send(reply: AIMessage) -> None:
    with pytest.raises(ContentGenerationError):
        await _written_from(reply)
