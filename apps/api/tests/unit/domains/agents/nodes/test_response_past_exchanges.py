"""The response node hands its model what the turn recalls of earlier exchanges (ADR-417).

The node itself runs: only its I/O is substituted, and the oracle is the prompt its
model receives. A block the bundle carries and the prompt lacks is a recall that died
between two call sites, with nothing to say so.
"""

from importlib import import_module
from typing import Any
from unittest.mock import AsyncMock, Mock
from uuid import uuid4

import pytest
from langchain_core.messages import AIMessage, HumanMessage, SystemMessage
from langchain_core.runnables import RunnableLambda

from src.domains.agents.context import runtime_context
from src.domains.agents.context.runtime_context import LiaRuntimeContext
from src.domains.agents.models import MessagesState
from src.domains.agents.services import response_context
from src.domains.agents.services.response_context import ResponseContextBundle
from tests.fixtures.conversation_cases import conversation_target

pytestmark = pytest.mark.unit
node = import_module("src.domains.agents.nodes.response_node")

_SAID = (
    '<external_content source="conversation" type="past_exchanges">\n'
    "[Tue 03 Nov 2026, 18:42] The person: the quiz team is called Copper Lanterns\n"
    "[Tue 03 Nov 2026, 18:42] You: Noted.\n"
    "</external_content>"
)


async def _prompt_the_model_reads(
    monkeypatch: pytest.MonkeyPatch, bundle: ResponseContextBundle
) -> str:
    """Run the response node on a turn whose context is ``bundle``; its system prompt."""
    monkeypatch.setattr(node.settings, "skills_enabled", False)
    monkeypatch.setattr(response_context, "pop_response_context", AsyncMock(return_value=bundle))
    monkeypatch.setattr(node, "build_performed_actions_block", AsyncMock(return_value=""))
    monkeypatch.setattr(node, "_instrument_business_metrics", AsyncMock())
    monkeypatch.setattr(node, "_schedule_post_response_extractions", Mock())
    context = LiaRuntimeContext.for_conversation(
        target=conversation_target(uuid4(), uuid4()),
        display_mode="markdown",
        voice_enabled=False,
    )
    monkeypatch.setattr(runtime_context, "runtime_context_if_running", lambda: context)
    prompts: list[Any] = []

    def respond(prompt: Any) -> AIMessage:
        prompts.append(prompt)
        return AIMessage(content="Copper Lanterns.")

    monkeypatch.setattr(node, "get_llm", lambda *_args: RunnableLambda(respond))
    state = MessagesState(
        messages=[HumanMessage(content="What is the quiz team called?")],
        current_turn_id=1,
        query_intelligence={"route_to": "response"},
    )

    await node.response_node(state, {"metadata": {"run_id": "past-exchanges-test"}})

    assert len(prompts) == 1
    return "\n".join(
        str(message.content)
        for message in prompts[0].to_messages()
        if isinstance(message, SystemMessage)
    )


async def test_what_the_turn_recalls_reaches_the_model_in_its_own_section(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    prompt = await _prompt_the_model_reads(monkeypatch, ResponseContextBundle(past_exchanges=_SAID))

    assert prompt.count("<PastExchanges>") == 1 and prompt.count("</PastExchanges>") == 1
    section = prompt.split("<PastExchanges>")[1].split("</PastExchanges>")[0]
    # Who said it and when travel with the words, inside the section.
    assert "[Tue 03 Nov 2026, 18:42] The person: the quiz team is called Copper Lanterns" in section
    assert "[Tue 03 Nov 2026, 18:42] You: Noted." in section


async def test_a_turn_that_recalls_nothing_reads_no_section(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    prompt = await _prompt_the_model_reads(monkeypatch, ResponseContextBundle())

    assert "<PastExchanges>" not in prompt
