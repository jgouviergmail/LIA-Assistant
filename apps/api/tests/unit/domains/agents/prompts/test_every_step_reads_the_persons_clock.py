"""Every step of a turn is told the hour of the person it works for (ADR-381, amended).

Half past midnight in Auckland on 26 December is half past eleven in the morning of the
25th in UTC. The analysis, the plan and the answer read the first; the ReAct loop, the
initiative and every sub-loop read the second and lived the day before, and the reader of a
confirmation's answer (« move it to tomorrow ») read the installation's.
"""

from __future__ import annotations

from datetime import UTC, datetime, tzinfo
from types import SimpleNamespace
from typing import Any, cast
from unittest.mock import AsyncMock, MagicMock, patch
from uuid import uuid4

import pytest
from langchain_core.messages import AIMessage

from src.domains.agents import prompts
from src.domains.agents.models import MessagesState
from src.domains.agents.nodes import initiative_node, react_prompt
from src.domains.agents.nodes.initiative_schemas import InitiativeDecision
from src.domains.agents.services import hitl_classifier
from src.domains.agents.services.hitl_classifier import (
    ClassificationResult,
    HitlResponseClassifier,
)
from src.domains.agents.services.orchestration import approval_decision
from src.domains.agents.services.orchestration.service import OrchestrationService
from src.domains.agents.tools import react_runner
from tests.fixtures.conversation_cases import conversation_target
from tests.helpers.runtime_context import installed_runtime_context

pytestmark = pytest.mark.unit

_AUCKLAND = "Pacific/Auckland"
_INSTANT = datetime(2026, 12, 25, 11, 30, tzinfo=UTC)
_THEIR_PRESENT = "2026-12-26T00:30:00+13:00"


@pytest.fixture(autouse=True)
def _half_past_midnight_in_auckland(monkeypatch: pytest.MonkeyPatch) -> None:
    class _Frozen(datetime):
        @classmethod
        def now(cls, tz: tzinfo | None = None) -> datetime:
            return _INSTANT.astimezone(tz)

    monkeypatch.setattr(prompts, "datetime", _Frozen)


def _state(**more: Any) -> MessagesState:
    return cast(MessagesState, {"user_timezone": _AUCKLAND, "user_language": "en", **more})


def _tells_their_present(prompt: str) -> bool:
    return _THEIR_PRESENT in prompt and _AUCKLAND in prompt and "2026-12-25" not in prompt


def test_the_react_loop() -> None:
    assert _tells_their_present(react_prompt.build_system_prompt(_state()))


async def test_the_initiative() -> None:
    evaluator = AsyncMock(
        return_value=InitiativeDecision(analysis="Checked", should_act=False, reasoning="Nothing")
    )
    with (
        patch.object(initiative_node.settings, "initiative_enabled", True),
        patch("src.domains.agents.services.response_context.start_response_context_prefetch"),
        patch.multiple(
            initiative_node,
            runtime_user_id_str=lambda: str(uuid4()),
            _get_adjacent_read_only_manifests=lambda *_a, **_k: [MagicMock()],
            _format_tools_for_prompt=lambda *_a, **_k: "Tools",
            _build_semantic_context=lambda *_a, **_k: ("Deps", "Candidates"),
            _load_memory_facts=AsyncMock(return_value=[]),
            _load_user_interests=AsyncMock(return_value={}),
            get_llm=lambda *_a, **_k: MagicMock(),
            get_structured_output=evaluator,
        ),
    ):
        await initiative_node.initiative_node(
            _state(initiative_iteration=0, current_turn_id=3, current_turn_registry={}), {}
        )

    assert evaluator.await_args is not None
    said = "\n".join(str(m.content) for m in evaluator.await_args.kwargs["messages"])
    assert _tells_their_present(said)


async def test_every_sub_loop(monkeypatch: pytest.MonkeyPatch) -> None:
    """The browser, an MCP server, a skill and a sub-agent all go through one runner."""
    told: list[str] = []

    def create_agent(_llm: object, *, system_prompt: str, **_: object) -> SimpleNamespace:
        told.append(system_prompt)
        answer = {"messages": [AIMessage(content="Done")]}
        return SimpleNamespace(ainvoke=AsyncMock(return_value=answer))

    monkeypatch.setattr(react_runner, "create_agent", create_agent)
    monkeypatch.setattr(react_runner, "get_llm", lambda _slot: MagicMock())
    monkeypatch.setattr(react_runner, "load_prompt", lambda *_a, **_k: "Date: {current_datetime}")
    monkeypatch.setattr(
        react_runner, "get_effective_context_window_for_slot", lambda _slot: 128_000
    )

    with installed_runtime_context(timezone=_AUCKLAND, language="de"):
        await react_runner.ReactSubAgentRunner("subagent", "any_prompt").run("Look", [], {})

    (prompt,) = told
    assert _tells_their_present(prompt)
    assert "Samstag" in prompt  # their language beside their hour


def test_the_reader_of_a_confirmations_answer(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(hitl_classifier, "get_llm", lambda **_: MagicMock())

    prompt = HitlResponseClassifier()._render_prompt(
        "move it to tomorrow", [{"type": "draft_critique"}], _AUCKLAND
    )

    assert _tells_their_present(prompt)


@pytest.mark.parametrize(
    "question",
    [
        "draft_critique",
        "for_each_confirmation",
        "tool_confirmation",
        "clarification",
        "plan_approval",
    ],
)
async def test_every_question_hands_it_the_persons_zone(
    question: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    classify = AsyncMock(
        return_value=ClassificationResult(decision="AMBIGUOUS", confidence=0.5, reasoning="")
    )
    pending = ([{"type": question}], question, "draft-1", {"any": "thing"})
    monkeypatch.setattr(hitl_classifier, "get_llm", lambda **_: MagicMock())
    monkeypatch.setattr(HitlResponseClassifier, "classify", classify)
    monkeypatch.setattr(
        approval_decision, "_fetch_interrupt_context", AsyncMock(return_value=pending)
    )

    await approval_decision.parse_approval_decision(
        "move it to tomorrow", uuid4(), "run", "en", user_timezone=_AUCKLAND
    )

    assert classify.await_args is not None
    assert classify.await_args.kwargs["user_timezone"] == _AUCKLAND


async def test_a_resumed_turn_reads_the_answer_in_the_accounts_zone(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """The account's zone today, not the one the checkpoint kept from before a move."""
    service = OrchestrationService()
    read = AsyncMock(return_value={"decision": "APPROVE"})
    monkeypatch.setattr(service, "_parse_approval_decision", read)
    monkeypatch.setattr(service, "_inject_proactive_messages", AsyncMock(return_value=0))
    kept = {"messages": [AIMessage(content="Shall I?", id="q1")], "user_timezone": "Europe/Rome"}
    graph = MagicMock()
    graph.aget_state = AsyncMock(
        return_value=SimpleNamespace(
            values=kept,
            next=("hitl_dispatch",),
            tasks=[SimpleNamespace(id="t1", name="hitl_dispatch", interrupts=[object()])],
            config=None,
            created_at=None,
        )
    )

    await service.load_or_create_state(
        graph=graph,
        target=conversation_target(uuid4(), uuid4()),
        user_message="move it to tomorrow",
        session_id="session",
        run_id="run",
        user_timezone=_AUCKLAND,
        user_language="en",
        oauth_scopes=[],
        is_hitl_resumption=True,
    )

    assert read.await_args is not None
    assert read.await_args.kwargs["user_timezone"] == _AUCKLAND
