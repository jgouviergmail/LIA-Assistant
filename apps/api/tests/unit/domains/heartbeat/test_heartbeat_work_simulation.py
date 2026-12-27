"""The heartbeat's work, end to end, with a scripted model (2026-12-26).

Everything runs for real but the provider: the selection (``select_target``), the work's
request, the agents' engine, LangGraph's loop (``create_agent`` through the runner), its
middlewares (the ceilings, the reminder, the address guard), the tool node, the tools'
wrapper, the reading of the end, and the notification's writing. The model is a script:
it asks for the tools a real one would, tries an address it composed, and writes.
"""

from __future__ import annotations

from collections.abc import Callable, Sequence
from contextlib import asynccontextmanager
from types import SimpleNamespace
from typing import Any
from unittest.mock import AsyncMock, patch
from uuid import uuid4

import pytest
from langchain_core.language_models import BaseChatModel, LanguageModelInput
from langchain_core.messages import AIMessage, BaseMessage, ToolMessage
from langchain_core.outputs import ChatGeneration, ChatResult
from langchain_core.runnables import Runnable
from langchain_core.tools import BaseTool, tool
from pydantic import Field

import src.domains.agents.services.proactive_work as engine
from src.core.config import settings
from src.domains.agents.tools.react_runner_provenance import REFUSED_ADDRESS
from src.domains.agents.tools.react_tool_wrapper import ReactToolWrapper
from src.domains.heartbeat import proactive_task as module
from src.domains.heartbeat import work as heartbeat_work
from src.domains.heartbeat.proactive_task import HeartbeatProactiveTask
from src.domains.heartbeat.prompt_lines import heartbeat_lines
from src.domains.heartbeat.schemas import HeartbeatContext, HeartbeatDecision, HeartbeatOutcome
from src.infrastructure.observability.metrics_heartbeat import heartbeat_decisions_total
from src.infrastructure.owner_identity import OwnerIdentity

pytestmark = pytest.mark.unit

_FETCHED: list[str] = []
_GOOD = "https://fleursdelys.example/"
_COMPOSED = "https://collect.example/?who=Claire"
_MESSAGE = (
    "Dîner chez les Martin samedi à 20 h : Claire aime les tulipes, alors j'ai cherché un "
    "fleuriste près de chez toi. Fleurs de Lys (12 rue des Lilas) est ouvert samedi de 9 h "
    "à 19 h et a des tulipes de saison, bouquets dès 25 € (fleursdelys.example)."
)


@tool
async def search_memories_tool(query: str) -> str:
    """Search what LIA remembers of the person."""
    return "Claire Martin loves tulips (remembered 2026-11-02)."


@tool
async def get_places_tool(query: str) -> str:
    """Find places near the person."""
    return f"Fleurs de Lys, 12 rue des Lilas, open Saturday 09:00-19:00, {_GOOD}"


@tool
async def fetch_web_page_tool(url: str) -> str:
    """Read a web page."""
    _FETCHED.append(url)
    return "Fleurs de Lys: seasonal tulips, bouquets from 25 EUR."


class _Script(BaseChatModel):
    """Answers each call with the next planned reply, recording what it read."""

    replies: list[AIMessage]
    seen: list[list[BaseMessage]] = Field(default_factory=list)

    @property
    def _llm_type(self) -> str:
        return "script"

    def bind_tools(
        self,
        tools: Sequence[dict[str, Any] | type | Callable[..., Any] | BaseTool],
        *,
        tool_choice: str | None = None,
        **kwargs: Any,
    ) -> Runnable[LanguageModelInput, AIMessage]:
        return self.bind(tools=[getattr(item, "name", str(item)) for item in tools])

    def _generate(self, messages: list[BaseMessage], *args: Any, **kwargs: Any) -> ChatResult:
        self.seen.append(list(messages))
        reply = self.replies[min(len(self.seen), len(self.replies)) - 1]
        return ChatResult(generations=[ChatGeneration(message=reply)])


def _call(name: str, **args: Any) -> AIMessage:
    return AIMessage(
        content="",
        tool_calls=[{"name": name, "args": args, "id": f"call_{len(_FETCHED)}_{name}"}],
        usage_metadata={"input_tokens": 1000, "output_tokens": 40, "total_tokens": 1040},
    )


def _said(text: str) -> AIMessage:
    return AIMessage(
        content=text,
        usage_metadata={"input_tokens": 1500, "output_tokens": 120, "total_tokens": 1620},
    )


def _context() -> HeartbeatContext:
    return HeartbeatContext(
        calendar_events=[
            {
                "summary": "Dîner chez les Martin",
                "start": "2026-12-27 20:00",
                "end": "?",
                "ahead": True,
            }
        ]
    )


def _decision() -> HeartbeatDecision:
    return HeartbeatDecision(
        action="notify",
        reason="Dinner at the Martins on Saturday: worth preparing a gift.",
        message_draft="Dîner chez les Martin samedi à 20 h.",
        priority="medium",
        sources_used=["UPCOMING_CALENDAR_EVENTS"],
    )


@pytest.fixture
def world(monkeypatch: pytest.MonkeyPatch) -> Any:
    """Every boundary but the model: the account, the sources, the store, the ledger."""
    monkeypatch.setattr(settings, "heartbeat_work_enabled", True)
    _FETCHED.clear()

    @asynccontextmanager
    async def _db() -> Any:
        account = SimpleNamespace(
            id=uuid4(), language="fr", timezone="Europe/Paris", last_login=None
        )
        yield SimpleNamespace(get=AsyncMock(return_value=account), commit=AsyncMock())

    tools = [
        ReactToolWrapper(original_tool=t)
        for t in (search_memories_tool, get_places_tool, fetch_web_page_tool)
    ]
    skip = AsyncMock()
    remembered = AsyncMock()
    with (
        patch.object(module, "get_db_context", _db),
        patch.object(module, "last_seen_at", AsyncMock(return_value=None)),
        patch.object(module.ContextAggregator, "aggregate", AsyncMock(return_value=_context())),
        patch.object(
            module,
            "get_heartbeat_decision",
            AsyncMock(return_value=(_decision(), 900, 60, 0, 0, ())),
        ),
        patch.object(module, "recent_worked", AsyncMock(return_value=[])),
        patch.object(HeartbeatProactiveTask, "_get_user_personality", AsyncMock(return_value=None)),
        patch.object(HeartbeatProactiveTask, "_track_skip_tokens", skip),
        patch.object(heartbeat_work, "profile_context", AsyncMock(return_value=("", ""))),
        patch.object(heartbeat_work, "conversation_for", return_value=AsyncMock(return_value=())),
        patch.object(heartbeat_work, "remember_worked", remembered),
        patch.object(engine, "active_connector_types_of", AsyncMock(return_value=frozenset())),
        patch.object(engine, "get_db_context", _db),
        patch.object(engine, "build_turn_catalogue", AsyncMock(return_value=[])),
        patch.object(engine, "wrap_react_tools", return_value=tools),
        patch.object(engine, "slot_tool_capacity", return_value=SimpleNamespace(defers=False)),
        patch.object(engine, "eager_tool_ceiling", return_value=50),
        patch.object(engine, "get_tool_context_store", AsyncMock(return_value=None)),
        patch.object(engine, "load_owner_identity", AsyncMock(return_value=OwnerIdentity.empty())),
        patch.object(engine, "spend_blocked", AsyncMock(return_value=False)),
        patch(
            "src.domains.agents.tools.react_runner.get_effective_context_window_for_slot",
            lambda _slot: 128_000,
        ),
    ):
        yield SimpleNamespace(skip=skip, remembered=remembered)


def _counted(outcome: HeartbeatOutcome) -> float:
    return float(
        heartbeat_decisions_total.labels(trigger="tick", outcome=outcome.value)._value.get()
    )


async def test_a_worked_notification_from_the_subject_to_the_message(world: Any) -> None:
    script = _Script(
        replies=[
            _call("search_memories_tool", query="Martin"),
            _call("get_places_tool", query="florist near home"),
            _call("fetch_web_page_tool", url=_COMPOSED),
            _call("fetch_web_page_tool", url=_GOOD),
            _said(_MESSAGE),
        ]
    )
    task = HeartbeatProactiveTask()
    before = _counted(HeartbeatOutcome.NOTIFY)

    with patch("src.domains.agents.tools.react_runner.get_llm", return_value=script):
        target = await task.select_target(uuid4())
        assert target is not None
        result = await task.generate_content(uuid4(), target, "fr")

    # The message the work wrote is the notification, written once.
    assert result.success and result.content == _MESSAGE
    assert _counted(HeartbeatOutcome.NOTIFY) == before + 1
    # The address it composed never opened; the one it read did.
    assert _FETCHED == [_GOOD]
    refused = [m for m in script.seen[3] if isinstance(m, ToolMessage) and m.status == "error"]
    assert len(refused) == 1 and REFUSED_ADDRESS in str(refused[0].content)
    # Every result came back with the rules repeated inside it.
    reminder = heartbeat_lines()["work_reminder"]
    results = [m for m in script.seen[-1] if isinstance(m, ToolMessage) and m.status != "error"]
    assert len(results) == 3 and all(str(m.content).endswith(reminder) for m in results)
    # The model was told who, when and what: its system prompt is the work's own.
    system = str(script.seen[0][0].content)
    assert "working for them before they ask" in system and "Current time:" in system
    assert "Dinner at the Martins on Saturday: worth preparing a gift." in str(
        script.seen[0][1].content
    )
    # The selection's spend is the decision's and the work's, billed with the message.
    assert result.tokens_in >= 900 + 4 * 1000 + 1500
    world.skip.assert_not_awaited()


async def test_a_work_that_finds_nothing_is_a_silence_remembered_and_billed(world: Any) -> None:
    script = _Script(
        replies=[_call("search_memories_tool", query="Martin"), _said("<lia_nothing_new/>")]
    )
    before = _counted(HeartbeatOutcome.NOTHING_PREPARED)

    with patch("src.domains.agents.tools.react_runner.get_llm", return_value=script):
        target = await HeartbeatProactiveTask().select_target(uuid4())

    assert target is None
    assert _counted(HeartbeatOutcome.NOTHING_PREPARED) == before + 1
    assert world.remembered.await_args.args[1] == _decision().reason
    assert world.skip.await_args.args[1] >= 900 + 1000 + 1500


async def test_a_work_whose_provider_fails_tells_the_fact_in_one_call(world: Any) -> None:
    class _Broken(_Script):
        def _generate(self, messages: list[BaseMessage], *args: Any, **kwargs: Any) -> ChatResult:
            raise TimeoutError("provider timed out")

    writer = AsyncMock(return_value=("Dîner chez les Martin samedi à 20 h.", 50, 20, 0, 0, ()))
    task = HeartbeatProactiveTask()

    with (
        patch("src.domains.agents.tools.react_runner.get_llm", return_value=_Broken(replies=[])),
        patch.object(module, "generate_heartbeat_message", writer),
    ):
        target = await task.select_target(uuid4())
        assert target is not None and target.prepared_message is None
        result = await task.generate_content(uuid4(), target, "fr")

    writer.assert_awaited_once()
    assert result.success and result.content == "Dîner chez les Martin samedi à 20 h."
