"""The replies a reader of a model's words must tell apart, as their providers return them.

Real messages, never a double: the door (``infrastructure/llm/answer_text``) reads the
provider's own verdict in the metadata and the blocks of the content, and a double that only
carries a text states neither.
"""

from __future__ import annotations

from typing import Any

import pytest
from langchain_core.messages import AIMessage

#: What a provider signs its reasoning with: opaque, long, and no part of the answer.
SIGNATURE = "EqoBCkgIBRABGAIiQL8" * 20
#: What a reasoning leaves in the content when its provider withholds its text.
REASONING: dict[str, Any] = {"type": "thinking", "thinking": "", "signature": SIGNATURE}


def in_blocks(words: str) -> AIMessage:
    """The answer of a model that always thinks: its reasoning first, then its words."""
    return AIMessage(
        content=[REASONING, {"type": "text", "text": words}],
        response_metadata={"stop_reason": "end_turn"},
    )


def declined(words: str = "Here is the first half") -> AIMessage:
    """Declined by its provider after it had written ``words``."""
    return AIMessage(
        content=words,
        response_metadata={"stop_reason": "refusal", "stop_details": {"category": "cyber"}},
    )


def cut(words: str = "Here is the first half") -> AIMessage:
    """Stopped at the output limit in the middle of ``words``."""
    return AIMessage(content=words, response_metadata={"stop_reason": "max_tokens"})


def wordless() -> AIMessage:
    """Finished without a word: the reasoning is all it produced."""
    return AIMessage(content=[REASONING], response_metadata={"stop_reason": "end_turn"})


#: One reply per way of being no answer, for the readers that treat them alike.
NO_ANSWER = [
    pytest.param(declined(), id="declined"),
    pytest.param(cut(), id="cut"),
    pytest.param(wordless(), id="wordless"),
]


__all__ = ["NO_ANSWER", "REASONING", "SIGNATURE", "cut", "declined", "in_blocks", "wordless"]
