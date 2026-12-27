"""What a confirmation asks of a model is filed with the turn it belongs to (ADR-272).

A turn files a model call through the callbacks its config carries. A config made anew carries
none, and takes the place of those the graph would have lent it: two of these calls reached no
ledger until 2026-12-22, the reading of the person's reply and the choice of the items to leave
out, while their modules were declared on the turn's road. Development and production held no
row of either, in their whole history.
"""

from __future__ import annotations

import ast
from collections.abc import Awaitable, Callable, Iterator
from pathlib import Path
from types import MappingProxyType, SimpleNamespace
from typing import Final
from unittest.mock import AsyncMock, patch
from uuid import UUID

import pytest
from langchain_core.language_models import BaseChatModel
from langchain_core.runnables import RunnableConfig

from src.core.context import current_tracker
from src.domains.agents.services.hitl.draft_modifier import DraftModificationService
from src.domains.agents.services.hitl.interactions.draft_critique import DraftCritiqueInteraction
from src.domains.agents.services.hitl.item_filter import ItemFilterService
from src.domains.agents.services.hitl.question_generator import HitlQuestionGenerator
from src.domains.agents.services.hitl_classifier import HitlResponseClassifier
from src.domains.chat.service import TrackingContext
from src.infrastructure.llm import structured_output
from src.infrastructure.observability.callbacks import TokenTrackingCallback
from tests.helpers.billing_records import pending_calls
from tests.helpers.provider_wire import Wire, provider_answering
from tests.helpers.runtime_context import installed_runtime_context

pytestmark = pytest.mark.unit

_SRC = Path(__file__).resolve().parents[6] / "src"
_HITL = "src.domains.agents.services.hitl"
_CLASSIFIER = f"{_HITL}_classifier"
_ACCOUNT = UUID("00000000-0000-0000-0000-000000000029")


@pytest.fixture
def turn() -> Iterator[TrackingContext]:
    """The turn under way: its tracker is published, its books still open."""
    tracker = TrackingContext("run", _ACCOUNT, "chat", None, auto_commit=False)
    token = current_tracker.set(tracker)
    yield tracker
    current_tracker.reset(token)


def _in_the_graph(turn: TrackingContext) -> RunnableConfig:
    """What a node receives: the turn's callbacks, under the node's name."""
    return {
        "callbacks": [TokenTrackingCallback(turn, turn.run_id)],
        "metadata": {"langgraph_node": "the_node"},
    }


async def _read_a_reply(llm: BaseChatModel, turn: TrackingContext) -> None:
    """Before the graph runs: there is no config to receive."""
    configuration = SimpleNamespace(provider="perplexity", model="m", temperature=0.0)
    with (
        patch(f"{_CLASSIFIER}.get_llm", return_value=llm),
        patch(f"{_CLASSIFIER}.get_llm_config_for_agent", return_value=configuration),
        patch(f"{_HITL}.jev_rejection.try_reject_all", AsyncMock(return_value=(None, None))),
    ):
        await HitlResponseClassifier().classify(
            "well, later", [{"tool_name": "send_email_tool"}], "Europe/Paris"
        )


async def _leave_items_out(llm: BaseChatModel, turn: TrackingContext) -> None:
    with (
        patch(f"{_HITL}.item_filter.get_llm", return_value=llm),
        patch(f"{_HITL}.jev_item_filter.try_filter_items", AsyncMock(return_value=(None, {}))),
        installed_runtime_context(),
    ):
        await ItemFilterService().filter(
            [{"subject": "a"}, {"subject": "b"}], "not b", config=_in_the_graph(turn)
        )


async def _edit_a_draft(llm: BaseChatModel, turn: TrackingContext) -> None:
    with patch(f"{_HITL}.draft_modifier.get_llm", return_value=llm):
        await DraftModificationService().modify(
            {"title": "t", "description": "d"}, "shorter", "task", config=_in_the_graph(turn)
        )


async def _ask_about_a_tool(llm: BaseChatModel, turn: TrackingContext) -> None:
    with patch(f"{_HITL}.question_generator.get_llm", return_value=llm):
        question = HitlQuestionGenerator().generate_confirmation_question_stream(
            "send_email_tool", {}, "en", tracker=TokenTrackingCallback(turn, turn.run_id)
        )
        assert [words async for words in question]


async def _ask_about_a_draft(llm: BaseChatModel, turn: TrackingContext) -> None:
    with patch(f"{_HITL}.question_generator.get_llm", return_value=llm):
        question = DraftCritiqueInteraction(HitlQuestionGenerator()).generate_question_stream(
            {"draft_type": "email", "draft_content": {"to": "a@example.test", "subject": "s"}},
            "en",
            tracker=TokenTrackingCallback(turn, turn.run_id),
        )
        assert [words async for words in question]


#: Every module that makes a config of its own: the act it serves, and the name it is filed under.
_CONFIRMATIONS: Final = MappingProxyType(
    {
        "domains/agents/services/hitl_classifier.py": (_read_a_reply, "hitl_classifier"),
        "domains/agents/services/hitl/item_filter.py": (_leave_items_out, "item_filter"),
        "domains/agents/services/hitl/draft_modifier.py": (_edit_a_draft, "draft_modifier"),
        "domains/agents/services/hitl/question_generator.py": (
            _ask_about_a_tool,
            "hitl_question_generator",
        ),
        "domains/agents/services/hitl/interactions/draft_critique.py": (
            _ask_about_a_draft,
            "hitl_draft_critique",
        ),
    }
)
_ANSWERS: Final = MappingProxyType(
    {
        "hitl_classifier": '{"decision": "APPROVE", "confidence": 0.9, "reasoning": "it is"}',
        "item_filter": "[1]",
        "draft_modifier": '{"title": "t", "description": "shorter"}',
    }
)


@pytest.mark.parametrize("module", _CONFIRMATIONS)
async def test_the_turn_files_the_call_once_under_its_own_name(
    turn: TrackingContext, module: str
) -> None:
    ask: Callable[[BaseChatModel, TrackingContext], Awaitable[None]]
    ask, name = _CONFIRMATIONS[module]
    wire = Wire(_ANSWERS.get(name, "Shall I send it?"), "finished")
    with patch.object(structured_output, "enforce_usage_limit", AsyncMock()):
        async with provider_answering("perplexity", "sonar", wire) as exchange:
            await ask(exchange.llm, turn)

    assert len(exchange.requests) == 1
    assert [(call["node_name"], call["tokens_out"]) for call in pending_calls(turn)] == [(name, 20)]


async def test_reading_a_reply_answers_to_the_ceiling_of_its_account(
    turn: TrackingContext,
) -> None:
    """The door asks the ceiling of an account it is told of, and of none otherwise."""
    wire = Wire(_ANSWERS["hitl_classifier"], "finished")
    with patch.object(structured_output, "enforce_usage_limit", AsyncMock()) as asked:
        async with provider_answering("perplexity", "sonar", wire) as exchange:
            await _read_a_reply(exchange.llm, turn)

    assert asked.await_args is not None
    assert asked.await_args.args[0] == _ACCOUNT


def _makes_its_own_config(path: Path) -> bool:
    return any(
        isinstance(node, ast.Call)
        and isinstance(node.func, ast.Name)
        and node.func.id == "create_instrumented_config"
        for node in ast.walk(ast.parse(path.read_text(encoding="utf-8")))
    )


def test_every_module_that_makes_its_own_config_is_held_to_it() -> None:
    """A sixth one is added above with the act it serves, or its spend is anybody's guess."""
    makers = {
        path.relative_to(_SRC).as_posix()
        for path in (_SRC / "domains").rglob("*.py")
        if _makes_its_own_config(path)
    }

    assert makers == set(_CONFIRMATIONS)
