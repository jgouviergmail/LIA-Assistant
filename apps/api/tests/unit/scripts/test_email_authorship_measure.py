"""The authorship bench classifies a first call by production's own dictation rule."""

from __future__ import annotations

import argparse
import json
from collections.abc import Callable
from typing import Any

import pytest
from langchain_core.messages import AIMessage, BaseMessage

from scripts import llm_families
from scripts.react import measure_email_authorship as bench
from scripts.react.measure_email_authorship import REQUESTS, WRITING_TOOL, verdict_of
from src.domains.agents.emails.authorship import WRITING_TOOLS
from tests.helpers.model_answers import cut, declined

pytestmark = pytest.mark.unit

INTENT = "Écris à paul@example.com pour lui dire que je serai en retard demain."
DICTATED = "Envoie à paul@example.com : « Salut Paul, je serai en retard ce soir. Jean »"


def _send(**args: Any) -> list[dict[str, Any]]:
    return [{"name": WRITING_TOOL, "args": args}]


@pytest.mark.parametrize(
    ("request_text", "calls", "verdict"),
    [
        (INTENT, [], "no_call"),
        (INTENT, [{"name": "create_mailbox_draft_tool", "args": {}}], "other_tool"),
        (INTENT, _send(content_instruction="say I'll be late"), "instruction"),
        (DICTATED, _send(body="Salut Paul, je serai en retard ce soir. Jean"), "dictated"),
        (INTENT, _send(body="Bonjour Paul,\n\nJe serai en retard demain.\n\nJean"), "agent_text"),
        (INTENT, _send(body="  ", content_instruction="late"), "instruction"),
    ],
)
def test_a_first_call_is_classified_by_the_production_rule(
    request_text: str, calls: list[dict[str, Any]], verdict: str
) -> None:
    assert verdict_of(request_text, calls) == verdict


class _Model:
    """Gives every request the same reply, and keeps the prompt it was sent."""

    def __init__(self, reply: AIMessage | None = None) -> None:
        self.prompts: set[str] = set()
        self.reply = reply or AIMessage(content="D'accord.")

    def bind_tools(self, _tools: Any) -> _Model:
        return self

    async def ainvoke(self, messages: list[BaseMessage]) -> AIMessage:
        self.prompts.add(str(messages[0].content))
        return self.reply


async def _nothing_to_load() -> None:
    return None


def _asked(models: str) -> argparse.Namespace:
    return argparse.Namespace(models=models, temperature=0.5, reps=1, budget=1.0)


async def test_each_family_reads_the_prompt_the_loop_sends_it(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Some generations decline a request to write their reasoning (ADR-310, amended)."""
    models: dict[str, _Model] = {}

    def model_of(_slot: str, *, config_override: Any) -> _Model:
        return models.setdefault(config_override.provider, _Model())

    monkeypatch.setattr(llm_families, "get_llm", model_of)
    monkeypatch.setattr(bench, "prepare_bench", _nothing_to_load)

    assert await bench._amain(_asked("anthropic:claude-haiku-5-5@low,openai:gpt-5.6@low")) == 0

    asked = {
        name: ["<thought>" in prompt for prompt in model.prompts] for name, model in models.items()
    }
    assert asked == {"anthropic": [False], "openai": [True]}


@pytest.mark.parametrize("ending", [declined, cut], ids=["declined", "cut"])
async def test_a_reply_the_loop_does_not_keep_writes_no_e_mail(
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    ending: Callable[[str], AIMessage],
) -> None:
    """Its call never runs in the loop: classified, it said who wrote an e-mail nobody sent."""
    reply = ending("J'écris le message.")
    reply.tool_calls = [{"name": WRITING_TOOL, "args": {"body": "Bonjour Paul,"}, "id": "1"}]
    monkeypatch.setattr(llm_families, "get_llm", lambda *_args, **_kwargs: _Model(reply))
    monkeypatch.setattr(bench, "prepare_bench", _nothing_to_load)

    assert await bench._amain(_asked("anthropic:claude-haiku-5-5@low")) == 0

    verdicts = {key.rsplit(" / ", 1)[1] for key in json.loads(capsys.readouterr().out)["summary"]}
    assert verdicts == {"not_kept"}


async def test_a_reply_is_charged_what_it_wrote_to_the_cache(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    """The bench stops on its spend: a surcharge left out lets it run past its budget."""
    reply = AIMessage(
        content="D'accord.",
        usage_metadata={
            "input_tokens": 1000,
            "output_tokens": 10,
            "total_tokens": 1010,
            "input_token_details": {"cache_creation": 900},
        },
    )
    written: list[object] = []

    def tariff(*_args: object, **kwargs: object) -> tuple[float, float]:
        written.append(kwargs.get("cache_write_tokens"))
        return 0.001, 0.0009

    monkeypatch.setattr(llm_families, "get_llm", lambda *_args, **_kwargs: _Model(reply))
    monkeypatch.setattr(llm_families, "get_cached_cost_usd_eur", tariff)
    monkeypatch.setattr(bench, "prepare_bench", _nothing_to_load)

    assert await bench._amain(_asked("anthropic:claude-haiku-5-5@low")) == 0

    assert written == [900] * len(REQUESTS)
    assert json.loads(capsys.readouterr().out)["spent_usd"] == round(0.001 * len(REQUESTS), 4)


def test_the_bench_watches_a_writing_tool_and_covers_both_kinds() -> None:
    assert WRITING_TOOL in WRITING_TOOLS
    assert {kind for kind, _request in REQUESTS} >= {"intent", "dictated"}
