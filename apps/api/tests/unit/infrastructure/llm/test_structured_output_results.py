"""How a door reads what a model wrote, before anything is repaired (ADR-275 amendment).

What every provider, door and way of asking makes of it is held on the wire
(``test_structured_output_wire_verdicts.py``); these are the readings no wire brings.
"""

from __future__ import annotations

import pytest
from langchain_core.messages import AIMessage
from langchain_core.messages.tool import ToolCall
from pydantic import BaseModel

from src.infrastructure.llm.structured_output_errors import StructuredOutputError
from src.infrastructure.llm.structured_output_results import (
    read_call,
    read_json,
    settle_native_result,
)

pytestmark = pytest.mark.unit


class _Verdict(BaseModel):
    decision: str


def _calling(*names: str) -> AIMessage:
    calls = [ToolCall(name=name, args={"decision": name}, id=name) for name in names]
    return AIMessage(content="", tool_calls=calls)


@pytest.mark.parametrize(
    ("names", "read"),
    [(("search", "_Verdict"), "_Verdict"), (("verdict",), "verdict")],
    ids=["the_one_asked_for", "the_only_one"],
)
def test_a_call_is_read_wherever_the_model_wrote_it(names: tuple[str, ...], read: str) -> None:
    whole, error = read_call(_calling(*names), _Verdict)

    assert whole == _Verdict(decision=read)
    assert error is None


def test_an_endless_opening_is_a_refusal_not_a_crash() -> None:
    """A small model that loops writes a bracket until its budget ends."""
    looping = AIMessage(content="[" * 100_000)

    whole, error = read_json(looping, _Verdict)
    assert whole is None
    assert error is not None
    with pytest.raises(StructuredOutputError, match="no parsable payload"):
        settle_native_result({"raw": looping}, _Verdict, "ollama", json_output=True)
