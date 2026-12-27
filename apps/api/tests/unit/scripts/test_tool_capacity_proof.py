"""The tool-capacity proof asks what the loop asks, and names what a model did not call (ADR-404).

Its first paid run on the Claude 5.6 pair (2026-12-22) answered « 1/2 found » about a request
the loop never sends: the groups Anthropic's tools are searched by were not announced, and
neither the date nor the person's time zone was said, so both models went to read the time zone
before the reminder. Which question had failed, it did not say either.
"""

from __future__ import annotations

from collections.abc import AsyncIterator, Sequence
from typing import Any

import pytest
from langchain_core.callbacks import AsyncCallbackManagerForLLMRun, CallbackManagerForLLMRun
from langchain_core.language_models import BaseChatModel, LanguageModelInput
from langchain_core.messages import AIMessage, AIMessageChunk, BaseMessage, SystemMessage
from langchain_core.outputs import ChatGenerationChunk, ChatResult
from langchain_core.runnables import Runnable
from langchain_core.tools import BaseTool, StructuredTool

from scripts.llm import tool_capacity_proof as proof
from scripts.llm_families import Family
from src.core.constants import DEFAULT_USER_DISPLAY_TIMEZONE, DYNAMIC_CONTEXT_MARKER
from src.core.llm_agent_config import LLMAgentConfig
from src.domains.agents.memory.catalogue_manifests import (
    search_conversations_catalogue_manifest,
)
from src.domains.agents.reminders.catalogue_manifests import create_reminder_catalogue_manifest
from src.domains.agents.weather.catalogue_manifests import get_current_weather_catalogue_manifest

pytestmark = pytest.mark.unit

WEATHER, REMINDER, SAID = (question for question, _expected in proof.DEFERRED_CASES)
RIGHT_CALLS = {
    WEATHER: "get_current_weather_tool",
    REMINDER: "create_reminder_tool",
    SAID: "search_conversations_tool",
}

#: The tools' real contracts: the loop's prompt reads them.
_MANIFESTS = [
    get_current_weather_catalogue_manifest,
    create_reminder_catalogue_manifest,
    search_conversations_catalogue_manifest,
]


class _Model(BaseChatModel):
    """Calls the tool it is told to for each question, and keeps what it was sent."""

    calls: dict[str, str]
    #: Every request is declined for this category (Anthropic's shape), the bill kept.
    declined: str | None = None
    sent: list[list[BaseMessage]] = []
    bound: list[list[Any]] = []

    @property
    def _llm_type(self) -> str:
        return "capacity-double"

    def bind_tools(
        self, tools: Sequence[Any], **_kwargs: Any
    ) -> Runnable[LanguageModelInput, AIMessage]:
        self.bound.append(list(tools))
        return self

    def _generate(
        self,
        messages: list[BaseMessage],
        stop: list[str] | None = None,
        run_manager: CallbackManagerForLLMRun | None = None,
        **kwargs: Any,
    ) -> ChatResult:
        raise AssertionError("the proof streams, as the loop does")

    async def _astream(
        self,
        messages: list[BaseMessage],
        stop: list[str] | None = None,
        run_manager: AsyncCallbackManagerForLLMRun | None = None,
        **kwargs: Any,
    ) -> AsyncIterator[ChatGenerationChunk]:
        self.sent.append(messages)
        if self.declined is not None:
            details = {"type": "refusal", "category": self.declined}
            yield ChatGenerationChunk(
                message=AIMessageChunk(
                    content="",
                    usage_metadata={"input_tokens": 10, "output_tokens": 0, "total_tokens": 10},
                    response_metadata={"stop_reason": "refusal", "stop_details": details},
                )
            )
            return
        name = self.calls.get(str(messages[-1].content))
        yield ChatGenerationChunk(
            message=AIMessageChunk(
                content="" if name else "What time zone are you in?",
                tool_call_chunks=(
                    [{"name": name, "args": "{}", "id": "call_1", "index": 0}] if name else []
                ),
                usage_metadata={"input_tokens": 10, "output_tokens": 5, "total_tokens": 15},
                response_metadata={"stop_reason": "tool_use" if name else "end_turn"},
            )
        )


def _tools() -> list[BaseTool]:
    def run(query: str = "") -> str:
        return query

    return [
        StructuredTool.from_function(func=run, name=manifest.name, description=manifest.description)
        for manifest in _MANIFESTS
    ]


@pytest.fixture
def ask(monkeypatch: pytest.MonkeyPatch) -> Any:
    """Measure one provider against a model that makes the given calls."""

    async def measure(
        provider: str,
        calls: dict[str, str],
        *,
        deferred_only: bool = False,
        declined: str | None = None,
    ) -> tuple[proof.Verdict, _Model]:
        model = _Model(calls=calls, declined=declined)
        config = LLMAgentConfig(
            provider=provider,
            model="m",
            temperature=0.2,
            top_p=1.0,
            frequency_penalty=0.0,
            presence_penalty=0.0,
            max_tokens=512,
        )
        monkeypatch.setattr(proof, "family_llm", lambda _slot, _family: ("m", model, config))
        family: Family = (provider, "m", "provider_default")
        verdict = await proof._measure(family, _tools(), _MANIFESTS, deferred_only=deferred_only)
        return verdict, model

    return measure


async def test_the_groups_are_announced_where_the_provider_has_no_grouping(ask: Any) -> None:
    verdict, model = await ask("anthropic", RIGHT_CALLS)

    for messages in model.sent[-3:]:
        static, _marker, _dynamic = str(messages[0].content).partition(DYNAMIC_CONTEXT_MARKER)
        assert "<ToolGroups>" in static
        assert all(f"- {group}: " in static for group in ("weather", "reminder", "memory"))
    assert all(tool.get("defer_loading") for tool in model.bound[-1][1:])
    assert verdict.deferred == "3/3 found and called"
    assert verdict.notes == []


async def test_a_provider_that_groups_by_itself_is_told_no_group(ask: Any) -> None:
    _verdict, model = await ask("openai", RIGHT_CALLS)

    assert "ToolGroups" not in str(model.sent[-1][0].content)
    assert [tool["type"] for tool in model.bound[-1]].count("namespace") == 3


@pytest.mark.parametrize("provider", ["anthropic", "openai"])
async def test_the_model_is_told_what_the_loop_tells_it(ask: Any, provider: str) -> None:
    """The loop's own prompt, its facts included: « tomorrow at 9:00 » needs them."""
    _verdict, model = await ask(provider, RIGHT_CALLS)

    for messages in model.sent[-3:]:
        assert isinstance(messages[0], SystemMessage)
        system = str(messages[0].content)
        assert "operating in ReAct mode" in system
        assert "\nDate: " in system
        assert f"\nTimezone: {DEFAULT_USER_DISPLAY_TIMEZONE}\n" in system
        assert "\nLanguage: English\n" in system


async def test_a_question_missed_is_named_with_what_was_called_instead(ask: Any) -> None:
    verdict, _model = await ask("anthropic", {WEATHER: "create_reminder_tool"})

    assert verdict.deferred == "0/3 found and called"
    assert verdict.notes == [
        "get_current_weather_tool not called: create_reminder_tool instead (tool_use)",
        "create_reminder_tool or list_reminders_tool not called: no tool instead (end_turn)",
        "search_conversations_tool not called: no tool instead (end_turn)",
    ]


async def test_reading_the_reminders_first_is_finding_them(ask: Any) -> None:
    """A model that looks at what is already set found the group the search had to find."""
    calls = {**RIGHT_CALLS, REMINDER: "list_reminders_tool"}
    verdict, _model = await ask("anthropic", calls)

    assert (verdict.deferred, verdict.notes) == ("3/3 found and called", [])


async def test_reading_the_memories_is_not_finding_what_was_said(ask: Any) -> None:
    """The turn of 2026-12-25: five searches of the memories, and « no trace of it »."""
    calls = {**RIGHT_CALLS, SAID: "search_memories_tool"}
    verdict, _model = await ask("anthropic", calls)

    assert verdict.deferred == "2/3 found and called"
    assert verdict.notes == [
        "search_conversations_tool not called: search_memories_tool instead (tool_use)"
    ]


@pytest.mark.parametrize(("provider", "asked"), [("anthropic", False), ("openai", True)])
async def test_the_prompt_is_the_one_the_loop_sends_that_family(
    ask: Any, provider: str, asked: bool
) -> None:
    """The run of 2026-12-22 asked Opus 5.6 to write its reasoning, which it declines."""
    _verdict, model = await ask(provider, RIGHT_CALLS, deferred_only=True)

    assert ("<thought>" in str(model.sent[-1][0].content)) is asked


async def test_a_declined_request_is_said_with_its_reason(ask: Any) -> None:
    """It said « no tool instead (refusal) », as if the search had found nothing."""
    verdict, _model = await ask("anthropic", {}, declined="reasoning_extraction")

    assert verdict.deferred == "0/3 found and called"
    assert verdict.notes == ["deferred request declined: reasoning_extraction"] * 3


async def test_a_declined_request_says_nothing_of_the_volume(ask: Any) -> None:
    """The provider read every tool and declined the request: no ceiling comes of it."""
    verdict, model = await ask("openai", {}, declined="cyber")

    assert verdict.whole_catalogue == "not settled: declined (cyber)"
    assert verdict.suggested_max_tools is None
    assert len(model.sent) == 4, "one question for the catalogue, three deferred"


async def test_the_deferred_half_can_be_asked_alone(ask: Any) -> None:
    """The whole catalogue is the dear half: asking the other one again must not pay for it."""
    verdict, model = await ask("anthropic", RIGHT_CALLS, deferred_only=True)

    assert len(model.sent) == 3
    assert verdict.whole_catalogue == "not_asked"
    assert verdict.deferred == "3/3 found and called"


def test_the_deferred_half_alone_is_sized_without_the_catalogue(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    sized: list[tuple[int, int]] = []

    def price(_model: str, tokens_in: int, tokens_out: int) -> tuple[float, float]:
        sized.append((tokens_in, tokens_out))
        return 0.0, float(tokens_in)

    monkeypatch.setattr(proof, "get_cached_cost_usd_eur", price)
    whole = proof._estimate_eur("m", 100_000)
    alone = proof._estimate_eur("m", 100_000, deferred_only=True)

    assert whole - alone == 300_000
    assert alone == 3 * proof.DEFERRED_INPUT_TOKENS
    assert sized[0][1] > sized[1][1]
