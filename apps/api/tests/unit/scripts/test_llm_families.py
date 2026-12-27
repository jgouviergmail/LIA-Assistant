"""The model families a measurement asks, named one way for every bench."""

from __future__ import annotations

import pytest
from langchain_core.messages import AIMessage
from langchain_core.outputs import ChatGeneration, Generation, LLMResult

from scripts.llm_families import (
    Family,
    Priced,
    UsageCapture,
    cold_cost_eur,
    family_llm,
    loop_model,
    named_families,
    not_kept,
    parse_families,
    price_response,
)
from src.core.config import settings
from src.core.llm_agent_config import LLMAgentConfig
from src.core.llm_config_helper import get_llm_config_for_agent
from tests.helpers.model_answers import cut, declined, in_blocks, wordless

pytestmark = pytest.mark.unit


def test_no_family_named_asks_the_instance_s_own_slot() -> None:
    assert parse_families(None) == [None]
    assert parse_families("") == [None]


def test_a_family_is_a_provider_a_model_and_a_reasoning_level() -> None:
    assert parse_families("deepseek:deepseek-flash@none, openai:gpt-4.1-mini") == [
        ("deepseek", "deepseek-flash", "none"),
        ("openai", "gpt-4.1-mini", "provider_default"),
    ]


def test_an_unknown_reasoning_level_is_refused() -> None:
    with pytest.raises(SystemExit):
        parse_families("deepseek:deepseek-flash@loud")


def test_a_bench_that_asks_no_configured_slot_wants_each_family_named() -> None:
    assert named_families("openai:gpt-4.1-mini@low") == [("openai", "gpt-4.1-mini", "low")]
    with pytest.raises(SystemExit):
        named_families("")


def test_another_family_keeps_every_setting_of_the_slot_but_its_model(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    built: dict[str, object] = {}

    def fake_get_llm(slot: str, config_override: object | None = None) -> str:
        built.update(slot=slot, config=config_override)
        return "llm"

    monkeypatch.setattr("scripts.llm_families.get_llm", fake_get_llm)

    name, llm, config = family_llm("query_analyzer", ("openai", "gpt-4.1-mini", "none"))

    slot = get_llm_config_for_agent(settings, "query_analyzer")
    assert (name, llm, built["slot"]) == ("gpt-4.1-mini", "llm", "query_analyzer")
    assert built["config"] is config
    assert (config.provider, config.model) == ("openai", "gpt-4.1-mini")
    assert config.reasoning_effort.level == "none"
    # Everything else is the slot's own.
    assert config.temperature == slot.temperature
    assert config.max_tokens == slot.max_tokens


@pytest.mark.parametrize(
    ("family", "asked"),
    [
        (("anthropic", "claude-haiku-5-5", "low"), False),
        (("anthropic", "claude-haiku-5-5", "none"), True),
        (("deepseek", "deepseek-flash", "low"), True),
    ],
    ids=["declines-and-thinks", "thinking-off", "declines-nothing"],
)
def test_the_loop_s_model_comes_with_what_its_prompt_may_ask(
    monkeypatch: pytest.MonkeyPatch, family: Family, asked: bool
) -> None:
    """A bench rendering the loop's prompt without this answer measures another text."""
    built: dict[str, object] = {}

    def fake_get_llm(slot: str, config_override: object | None = None) -> str:
        built.update(slot=slot, config=config_override)
        return "llm"

    monkeypatch.setattr("scripts.llm_families.get_llm", fake_get_llm)

    assert loop_model(family, temperature=0.2, max_tokens=4000) == ("llm", asked)

    config = built["config"]
    assert isinstance(config, LLMAgentConfig)
    assert (built["slot"], config.provider, config.model) == ("react_agent", *family[:2])
    assert (config.temperature, config.max_tokens) == (0.2, 4000)
    assert config.reasoning_effort is not None and config.reasoning_effort.level == family[2]


@pytest.mark.parametrize(
    ("reply", "why"),
    [
        (declined(), "declined: cyber"),
        (cut(), "cut at the output budget"),
        (in_blocks("Bonjour."), None),
        (wordless(), None),
    ],
    ids=["declined", "cut", "whole", "wordless"],
)
def test_a_bench_reads_only_the_replies_the_loop_keeps(reply: AIMessage, why: str | None) -> None:
    """The loop ends on the two first ones; it writes the last, which it answers for elsewhere."""
    assert not_kept(reply) == why


def test_a_judge_samples_greedily_on_the_slot_s_own_model(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A judge sampled at the slot's temperature read the same answer two ways
    (ADR-390 oracle, 2026-11-15): a bench may ask for temperature 0, and only that."""
    built: dict[str, object] = {}

    def fake_get_llm(slot: str, config_override: object | None = None) -> str:
        built.update(slot=slot, config=config_override)
        return "llm"

    monkeypatch.setattr("scripts.llm_families.get_llm", fake_get_llm)
    monkeypatch.setattr("scripts.llm_families.model_name_of", lambda _llm: "slot-model")

    name, _llm, config = family_llm("response", None, temperature=0.0)

    slot = get_llm_config_for_agent(settings, "response")
    assert name == "slot-model"
    assert built["config"] is config
    assert config.temperature == 0.0
    assert (config.provider, config.model) == (slot.provider, slot.model)


def test_a_response_is_priced_from_its_own_usage_and_its_own_model(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    asked: list[tuple[object, ...]] = []

    def tariff(*args: object, **kwargs: object) -> tuple[float, float]:
        asked.append((*args, kwargs))
        return 0.002, 0.0018

    monkeypatch.setattr("scripts.llm_families.get_cached_cost_usd_eur", tariff)
    response = AIMessage(
        content="ok",
        usage_metadata={"input_tokens": 120, "output_tokens": 30, "total_tokens": 150},
        response_metadata={"model_name": "served-model"},
    )

    priced = price_response(response, "asked-model")

    assert (priced.tokens_in, priced.tokens_out) == (120, 30)
    assert (priced.cost_usd, priced.cost_eur) == (0.002, 0.0018)
    # The model that ANSWERED is priced, the one asked only when it says nothing.
    assert asked[0][0] == "served-model"


@pytest.mark.asyncio
async def test_a_door_s_calls_are_priced_from_the_usage_each_response_reports(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A production door returns the parsed answer, never the message: the usage is read
    where LangChain hands it, every call of the door summed."""
    monkeypatch.setattr(
        "scripts.llm_families.get_cached_cost_usd_eur", lambda *args, **kwargs: (0.002, 0.0018)
    )
    capture = UsageCapture()
    for tokens in (1200, 300):
        message = AIMessage(
            content="{}",
            usage_metadata={
                "input_tokens": tokens,
                "output_tokens": 40,
                "total_tokens": tokens + 40,
            },
            response_metadata={"model_name": "served-model"},
        )
        await capture.on_llm_end(LLMResult(generations=[[ChatGeneration(message=message)]]))
    await capture.on_llm_end(LLMResult(generations=[[Generation(text="no message")]]))

    priced = capture.priced("asked-model")

    assert (priced.tokens_in, priced.tokens_out) == (1500, 80)
    assert priced.cost_eur == pytest.approx(0.0036)
    assert UsageCapture().priced("asked-model") == Priced(0, 0, 0.0, 0.0)


@pytest.mark.asyncio
async def test_a_call_that_read_the_cache_is_also_priced_as_if_it_had_left_alone(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A bench's calls follow each other and read the prompt's static part from the cache;
    one mail arriving alone does not: what was read is priced as input, and written, again."""
    asked: list[tuple[tuple[object, ...], dict[str, object]]] = []

    def tariff(*args: object, **kwargs: object) -> tuple[float, float]:
        asked.append((args, kwargs))
        return 0.004, 0.0036

    monkeypatch.setattr("scripts.llm_families.get_cached_cost_usd_eur", tariff)
    capture = UsageCapture()
    message = AIMessage(
        content="{}",
        usage_metadata={
            "input_tokens": 1100,
            "output_tokens": 60,
            "total_tokens": 1160,
            "input_token_details": {"cache_read": 800},
        },
        response_metadata={"model_name": "served-model"},
    )
    await capture.on_llm_end(LLMResult(generations=[[ChatGeneration(message=message)]]))

    assert capture.cached_tokens() == 800
    assert capture.cold_eur("asked-model") == 0.0036
    args, kwargs = asked[-1]
    # The whole prompt at the input price, nothing read, the static part written again.
    assert args == ("served-model", 1100, 60, 0)
    assert kwargs == {"cache_write_tokens": 800}
    assert cold_cost_eur(message, "asked-model") == 0.0036


def test_two_captures_can_join_a_set_of_callbacks() -> None:
    # Measured 2026-11-13: a provider's native structured output keeps its callbacks in a
    # set; an unhashable handler failed every one of its calls.
    assert len({UsageCapture(), UsageCapture()}) == 2
