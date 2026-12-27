"""A skill's description is translated from the words of a finished answer.

The translations are written to disk and to the database, for every reader: a reply its
provider declined must not become them, and a reply in blocks must not be refused for its
shape (ADR-285 amendment 2026-12-22).
"""

from __future__ import annotations

import json
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

import pytest
from langchain_core.messages import AIMessage

from src.domains.skills.description_translation import _translate_description_all_langs
from src.domains.usage_limits import instance_spend
from tests.helpers.model_answers import cut, declined, in_blocks, wordless

pytestmark = pytest.mark.unit

_SIX = {code: f"A skill, in {code}" for code in ("en", "fr", "de", "es", "it", "zh")}


async def _translated(reply: AIMessage) -> dict[str, str]:
    model = SimpleNamespace(model_name="synthetic", ainvoke=AsyncMock(return_value=reply))
    with (
        patch("src.infrastructure.llm.factory.get_llm", return_value=model),
        patch.object(instance_spend, "is_instance_spend_blocked", AsyncMock(return_value=False)),
        patch.object(instance_spend, "record_instance_llm_call", AsyncMock()),
    ):
        return await _translate_description_all_langs("A skill", None)


@pytest.mark.parametrize("reply", [AIMessage(json.dumps(_SIX)), in_blocks(json.dumps(_SIX))])
async def test_the_six_languages_are_read_whatever_the_shape_of_the_reply(
    reply: AIMessage,
) -> None:
    assert await _translated(reply) == _SIX


@pytest.mark.parametrize("reply", [declined(json.dumps(_SIX)), cut(json.dumps(_SIX)), wordless()])
async def test_a_reply_its_provider_did_not_finish_translates_nothing(reply: AIMessage) -> None:
    """``ValueError`` is what both routes already answer with « invalid translation »."""
    with pytest.raises(ValueError, match="translation"):
        await _translated(reply)
