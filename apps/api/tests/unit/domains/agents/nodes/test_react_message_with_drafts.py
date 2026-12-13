"""A ReAct message whose calls prepare drafts is honoured whole (ADR-288 amendment 2026-12-12).

Measured on the real nodes (audit of 2026-12-12): the first draft of a model message ended the
loop, and every call AFTER it in that message was never run, never queued, never said — a second
draft, a read, an act that needed no confirmation. The rule now:

- while a draft awaits, the loop goes on with the SAME message: a read runs, a call that prepares
  a draft joins the one-at-a-time sequence of ADR-288, any other call WAITS for the person's
  answers (as a pipeline step ordered after a pending act waits, spec D7);
- the hand-off happens once the message has nothing else to run, or a budget stops the loop;
- a message of drafts alone keeps the way it had: the response answers with the cards;
- a message holding anything else comes back to the tools node once the person answered: the
  decisions run once, through the door every decided draft takes, then the waiting calls run, and
  the loop ends WITHOUT calling its model again — the response writes the answer (spec D7).

The production nodes, routers, reducers and state run in a real graph over a serialized
checkpoint; the person's answers are taken by another compiled graph, as another worker would.
"""

from __future__ import annotations

import itertools
from collections.abc import Iterator
from dataclasses import dataclass, field, replace
from typing import Any
from unittest.mock import AsyncMock, patch
from uuid import UUID

import pytest
from langchain_core.messages import AIMessage, ToolMessage
from langchain_core.messages.tool import ToolCall
from langchain_core.runnables import RunnableConfig
from langchain_core.tools import StructuredTool
from langgraph.checkpoint.memory import InMemorySaver
from langgraph.checkpoint.serde.jsonplus import JsonPlusSerializer
from langgraph.graph import END, START, StateGraph
from langgraph.types import Command

from src.core.constants import NODE_INITIATIVE
from src.core.context import request_tool_manifests_ctx
from src.domains.agents.analysis.requested_outcomes import GoalRequirement
from src.domains.agents.constants import (
    NODE_DRAFT_CRITIQUE,
    NODE_REACT_EXECUTE_TOOLS,
    NODE_TASK_ORCHESTRATOR,
)
from src.domains.agents.context.runtime_context import LiaRuntimeContext
from src.domains.agents.drafts.models import DraftType
from src.domains.agents.drafts.service import DraftService
from src.domains.agents.effects import runtime as gate_runtime
from src.domains.agents.effects.treatments import treatment_collector
from src.domains.agents.models import MessagesState, create_initial_state
from src.domains.agents.nodes import react_call_resume, react_message_handoff, react_nodes
from src.domains.agents.nodes.hitl_dispatch_node import hitl_dispatch_node
from src.domains.agents.nodes.react_execution import pending_calls
from src.domains.agents.nodes.react_message_handoff import MessageHandoff
from src.domains.agents.nodes.react_nodes import react_execute_tools_node
from src.domains.agents.nodes.routing import (
    route_from_hitl_dispatch,
    route_from_react_execute_tools,
)
from src.domains.agents.orchestration.step_results import drafts_of
from src.domains.agents.registry import agent_registry
from src.domains.agents.registry.catalogue import (
    CostProfile,
    ParameterSchema,
    PermissionProfile,
    ToolManifest,
)
from src.domains.agents.tools import tool_registry
from src.domains.agents.tools.call_resume import CALL_REPORT_KEY, asking, resume_for
from src.domains.agents.tools.output import UnifiedToolOutput
from src.domains.conversations.checkpointer import _CHECKPOINT_ALLOWED_MODULES
from tests.helpers.runtime_context import make_runtime_context
from tests.unit.domains.agents.nodes.react_execution_harness import (
    ServingLedger,
    production_saver,
    state_result,
)

pytestmark = pytest.mark.unit

USER = UUID("11111111-2222-3333-4444-666666666666")
DRAFT = "probe_draft_tool"
READ = "probe_read_tool"
ACT = "probe_act_tool"
JOURNEY = "probe_journey_tool"
FINALIZED = "react_finalize"
MODEL = "react_call_model"


@dataclass
class _Turn:
    """What the tools did, in order, and what the loop's model was asked."""

    attempted: list[str] = field(default_factory=list)
    executed: list[str] = field(default_factory=list)
    #: Tools and decisions together, in the order they happened.
    events: list[str] = field(default_factory=list)
    model_calls: int = 0

    async def draft(self, query: str = "") -> UnifiedToolOutput:
        self.attempted.append(f"draft:{query}")
        self.events.append(f"draft:{query}")
        made = DraftService().create_draft(
            DraftType.BROWSER_COMMITMENT,
            content={"label": query, "site": "shop.example", "reason": "sign_in"},
            source_tool=DRAFT,
        )
        return UnifiedToolOutput.data_success(
            message=f"Draft {query} prepared.",
            registry_updates=made.registry_updates,
            metadata={
                "requires_confirmation": True,
                "pending_drafts": drafts_of(made, DRAFT, None),
            },
        )

    async def read(self, query: str = "") -> UnifiedToolOutput:
        self.attempted.append(f"read:{query}")
        self.events.append(f"read:{query}")
        return UnifiedToolOutput.action_success(message=f"Read: {query}")

    async def act(self, query: str = "") -> UnifiedToolOutput:
        self.attempted.append(f"act:{query}")
        self.events.append(f"act:{query}")
        return UnifiedToolOutput.action_success(message=f"Done: {query}")

    async def journey(self, query: str = "") -> UnifiedToolOutput:
        self.attempted.append(f"journey:{query}")
        record = resume_for({"query": query})
        if record is not None:
            return UnifiedToolOutput.action_success(message="Receipt after the act.")
        made = DraftService().create_draft(
            DraftType.BROWSER_COMMITMENT,
            content={"label": "Journey act", "site": "shop.example", "reason": "sign_in"},
            source_tool=JOURNEY,
        )
        return UnifiedToolOutput.data_success(
            message="Part 1 ran; its act awaits the person.",
            registry_updates=made.registry_updates,
            metadata={
                "requires_confirmation": True,
                "pending_drafts": drafts_of(made, JOURNEY, None),
                CALL_REPORT_KEY: asking({"query": query}, "Report of part 1."),
            },
        )


def _manifest(name: str, policy: str, scope: str | None = None) -> ToolManifest:
    return ToolManifest(
        name=name,
        agent="probe_agent",
        description=name,
        parameters=[ParameterSchema(name="query", type="string", required=True, description="q")],
        outputs=[],
        cost=CostProfile(est_tokens_in=10, est_tokens_out=10),
        permissions=PermissionProfile(required_scopes=[]),
        mutation_policy=policy,  # type: ignore[arg-type]
        mutation_policy_reason="A probe." if policy not in ("read", "draft") else None,
        tool_category="update" if policy != "read" else "readonly",
        exclusive_scope=scope,
    )


_MANIFESTS = [
    _manifest(DRAFT, "draft"),
    _manifest(READ, "read"),
    _manifest(ACT, "reversible"),
    _manifest(JOURNEY, "reversible", "browser_session"),
]


@pytest.fixture
def turn(monkeypatch: pytest.MonkeyPatch) -> Iterator[_Turn]:
    """The tools, the ledger, and an executor that records what was decided, in order."""
    from src.domains.agents.registry import get_global_registry

    monkeypatch.setattr(agent_registry, "_global_registry", agent_registry.AgentRegistry())
    monkeypatch.setattr(tool_registry, "_TOOL_REGISTRY", {})
    monkeypatch.setattr(tool_registry, "_INITIALIZED", True)
    gate_runtime.reset_policy_cache()
    probe = _Turn()
    runs = (probe.draft, probe.read, probe.act, probe.journey)
    for manifest, coroutine in zip(_MANIFESTS, runs, strict=True):
        tool_registry.register_external_tool(
            StructuredTool.from_function(
                coroutine=coroutine, name=manifest.name, description=manifest.name
            )
        )
        get_global_registry().register_tool_manifest(manifest, override=True)
    run = make_runtime_context(
        user_id=USER, thread_id="message", conversation_id="message", execution_mode="react"
    )

    async def executed(state: MessagesState, *_: Any) -> dict[str, Any]:
        decision = dict(state.get("draft_action_result") or {})
        entries = decision.get("batch") or [decision]
        probe.executed.extend(f"{entry.get('action')}:{entry.get('draft_id')}" for entry in entries)
        probe.events.append("decisions")
        confirmed = any(entry.get("action") == "confirm" for entry in entries)
        return {
            "status": "success" if confirmed else "cancelled",
            "action": decision.get("action"),
            "draft_id": decision.get("draft_id"),
            "draft_type": decision.get("draft_type"),
            "data": {},
        }

    async def no_store() -> None:
        return None

    token = request_tool_manifests_ctx.set(_MANIFESTS)
    with (
        patch(
            "src.domains.agents.context.runtime_context.runtime_context_if_running",
            return_value=run,
        ),
        patch("src.domains.agents.effects.runtime.record_integrity_event", AsyncMock()),
        patch("src.domains.agents.effects.treatments.record_integrity_event", AsyncMock()),
        patch.object(gate_runtime, "_LEDGER", ServingLedger()),
        patch("src.domains.agents.context.store.get_tool_context_store", no_store),
        patch.object(react_call_resume, "execute_decided_draft", executed),
        patch.object(react_message_handoff, "execute_decided_draft", executed, create=True),
        treatment_collector(),
    ):
        yield probe
    request_tool_manifests_ctx.reset(token)
    gate_runtime.reset_policy_cache()


def _graph(saver: InMemorySaver, turn: _Turn) -> Any:
    """The production nodes and routers around the cards; the loop's model asks nothing more."""

    async def model(state: MessagesState) -> dict[str, object]:
        turn.model_calls += 1
        return {}

    builder: StateGraph[MessagesState, LiaRuntimeContext, MessagesState, MessagesState] = (
        StateGraph(
            MessagesState,
            context_schema=LiaRuntimeContext,
            input_schema=MessagesState,
            output_schema=MessagesState,
        )
    )
    builder.add_node(NODE_REACT_EXECUTE_TOOLS, react_execute_tools_node)
    builder.add_node(NODE_DRAFT_CRITIQUE, hitl_dispatch_node)
    builder.add_node(MODEL, model)
    builder.add_edge(START, NODE_REACT_EXECUTE_TOOLS)
    builder.add_edge(MODEL, END)
    builder.add_conditional_edges(
        NODE_REACT_EXECUTE_TOOLS,
        route_from_react_execute_tools,
        {
            NODE_REACT_EXECUTE_TOOLS: NODE_REACT_EXECUTE_TOOLS,
            FINALIZED: END,
            MODEL: MODEL,
            NODE_DRAFT_CRITIQUE: NODE_DRAFT_CRITIQUE,
        },
    )
    builder.add_conditional_edges(
        NODE_DRAFT_CRITIQUE,
        route_from_hitl_dispatch,
        {
            NODE_DRAFT_CRITIQUE: NODE_DRAFT_CRITIQUE,
            NODE_REACT_EXECUTE_TOOLS: NODE_REACT_EXECUTE_TOOLS,
            NODE_TASK_ORCHESTRATOR: END,
            NODE_INITIATIVE: END,
        },
    )
    return builder.compile(checkpointer=saver)


def _call(name: str, call_id: str, query: str) -> ToolCall:
    return {"name": name, "id": call_id, "args": {"query": query}, "type": "tool_call"}


def _state(*calls: ToolCall) -> MessagesState:
    state = create_initial_state(USER, session_id="message", run_id="message")
    state["messages"] = [AIMessage(content="", id="model-1", tool_calls=list(calls))]
    state["react_tool_names"] = [manifest.name for manifest in _MANIFESTS]
    state["react_hitl_map"] = dict.fromkeys(state["react_tool_names"], False)
    state["react_iteration"] = 1
    state["user_language"] = "en"
    return state


_CONFIG: RunnableConfig = {
    "configurable": {"thread_id": "message"},
    "metadata": {"run_id": "run-message"},
    "recursion_limit": 60,
}


def _context() -> LiaRuntimeContext:
    return make_runtime_context(
        user_id=USER, thread_id="message", conversation_id="message", execution_mode="react"
    )


async def _start(saver: InMemorySaver, turn: _Turn, *calls: ToolCall) -> MessagesState:
    await _graph(saver, turn).ainvoke(_state(*calls), _CONFIG, context=_context())
    saved = await _graph(saver, turn).aget_state(_CONFIG)
    assert saved.tasks and saved.tasks[0].interrupts, "the graph pauses on a card"
    return state_result(saved.values)


async def _answer(saver: InMemorySaver, turn: _Turn, action: str) -> tuple[MessagesState, bool]:
    """The person's answer, taken by a graph compiled anew; whether a card waits again."""
    result = await _graph(saver, turn).ainvoke(
        Command(resume={"action": action}), _CONFIG, context=_context()
    )
    saved = await _graph(saver, turn).aget_state(_CONFIG)
    return state_result(result), bool(saved.tasks and saved.tasks[0].interrupts)


def _answered(state: MessagesState) -> list[str]:
    return [m.tool_call_id for m in state["messages"] if isinstance(m, ToolMessage)]


def _card_label(state: MessagesState) -> str:
    draft = state["pending_draft_critique"]
    assert draft is not None, "the graph is paused on a draft's card"
    return str(draft["draft_content"]["label"])


def _queued_labels(state: MessagesState) -> list[str]:
    return [str(d["draft_content"]["label"]) for d in state.get("pending_drafts_queue") or []]


class TestTheDraftsOfOneMessageAreReviewedInOneSequence:
    async def test_a_second_draft_of_the_message_is_prepared_and_queued(self, turn: _Turn) -> None:
        paused = await _start(
            production_saver(), turn, _call(DRAFT, "w1", "Event"), _call(DRAFT, "w2", "Mail")
        )

        assert turn.attempted == ["draft:Event", "draft:Mail"], "both drafts were prepared"
        assert _card_label(paused) == "Event" and _queued_labels(paused) == ["Mail"]
        assert _answered(paused) == ["w1", "w2"] and pending_calls(paused)[1] == []
        assert paused["react_agent_result"]["final_message"] == ""

    async def test_drafts_alone_keep_the_card_answered_way(self, turn: _Turn) -> None:
        saver = production_saver()
        await _start(saver, turn, _call(DRAFT, "w1", "Event"), _call(DRAFT, "w2", "Mail"))

        second, waits = await _answer(saver, turn, "confirm")
        assert waits and _card_label(second) == "Mail", "the next draft, on its own card"
        final, waits = await _answer(saver, turn, "confirm")

        assert not waits
        decision = final["draft_action_result"]
        assert decision is not None and decision["action"] == "confirm_batch"
        assert [entry["action"] for entry in decision["batch"]] == ["confirm", "confirm"]
        assert turn.executed == [], "the response executes them, as for any sequence"
        assert not final.get("executed_drafts") and turn.model_calls == 0


class TestTheOtherCallsOfTheMessage:
    async def test_a_read_after_the_draft_runs_before_the_card(self, turn: _Turn) -> None:
        paused = await _start(
            production_saver(), turn, _call(DRAFT, "w1", "Event"), _call(READ, "r1", "Rain")
        )

        assert turn.attempted == ["draft:Event", "read:Rain"]
        assert _answered(paused) == ["w1", "r1"] and pending_calls(paused)[1] == []

    async def test_an_act_after_the_draft_waits_for_the_answer(self, turn: _Turn) -> None:
        paused = await _start(
            production_saver(), turn, _call(DRAFT, "w1", "Event"), _call(ACT, "a1", "Note")
        )

        assert turn.attempted == ["draft:Event"], "nothing acts before the person answered"
        assert _answered(paused) == ["w1"]
        assert [call["id"] for call in pending_calls(paused)[1]] == ["a1"]

    @pytest.mark.parametrize("action", ["confirm", "cancel"])
    async def test_once_answered_the_decision_runs_then_the_waiting_act(
        self, turn: _Turn, action: str
    ) -> None:
        saver = production_saver()
        paused = await _start(saver, turn, _call(DRAFT, "w1", "Event"), _call(ACT, "a1", "Note"))
        draft_id = paused["pending_draft_critique"]["draft_id"]

        final, waits = await _answer(saver, turn, action)

        assert not waits
        assert turn.executed == [f"{action}:{draft_id}"], "the decision ran once, in the tools node"
        assert turn.attempted == ["draft:Event", "act:Note"], "then the act that waited for it"
        assert _answered(final) == ["w1", "a1"] and pending_calls(final)[1] == []
        assert final["draft_action_result"] is None
        assert len(final["executed_drafts"]) == 1, "the response tells it from its record"
        assert turn.model_calls == 0, "the loop's model is not asked again"

    async def test_a_read_beside_the_draft_brings_the_answer_back_to_be_written(
        self, turn: _Turn
    ) -> None:
        saver = production_saver()
        await _start(saver, turn, _call(READ, "r1", "Rain"), _call(DRAFT, "w1", "Event"))

        final, waits = await _answer(saver, turn, "confirm")

        assert not waits and len(turn.executed) == 1
        assert len(final["executed_drafts"]) == 1, "written by the response, never the card alone"
        assert turn.model_calls == 0

    async def test_an_act_before_the_draft_runs_first_as_it_always_did(self, turn: _Turn) -> None:
        paused = await _start(
            production_saver(), turn, _call(ACT, "a1", "Note"), _call(DRAFT, "w1", "Event")
        )

        assert turn.attempted == ["act:Note", "draft:Event"]
        assert _answered(paused) == ["a1", "w1"]


class TestASingleDraftKeepsItsWay:
    """The dominant case (33 draft hand-offs of 34 in dev, 2026-12-12): nothing changes."""

    async def test_the_card_then_the_response_executes_and_answers_with_the_card(
        self, turn: _Turn
    ) -> None:
        saver = production_saver()
        paused = await _start(saver, turn, _call(DRAFT, "w1", "Event"))
        assert paused["react_agent_result"]["final_message"] == ""
        assert _answered(paused) == ["w1"]

        final, waits = await _answer(saver, turn, "confirm")

        assert not waits and turn.executed == [] and turn.model_calls == 0
        assert final["draft_action_result"]["action"] == "confirm"
        assert not final.get("executed_drafts")


class TestABudgetThatStopsTheLoopKeepsTheDrafts:
    async def test_the_drafts_reach_their_cards_and_what_remains_is_closed_and_said(
        self, turn: _Turn, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.setattr("src.core.config.settings.react_tool_budget_seconds", 1e-9)
        saver = production_saver()
        paused = await _start(
            saver,
            turn,
            _call(DRAFT, "w1", "Event"),
            _call(READ, "r1", "Rain"),
            _call(ACT, "a1", "Note"),
        )

        assert turn.attempted == ["draft:Event"], "the budget stopped the message"
        assert _card_label(paused) == "Event", "the prepared draft still reaches its card"
        closed = {m.tool_call_id: m for m in paused["messages"] if isinstance(m, ToolMessage)}
        assert set(closed) == {"w1", "r1", "a1"}, "every call keeps exactly one answer"
        assert closed["r1"].status == "error" and closed["a1"].status == "error"
        assert paused["react_agent_result"]["truncation"]["reason"] == "tool_budget"

        final, _ = await _answer(saver, turn, "confirm")

        assert turn.attempted == ["draft:Event"], "nothing that was closed runs afterwards"
        assert len(turn.executed) == 1 and turn.model_calls == 0


class TestAJourneyBesideADraftWaitsThenGoesOn:
    async def test_the_journey_waits_then_asks_its_own_act_once_the_draft_is_answered(
        self, turn: _Turn
    ) -> None:
        saver = production_saver()
        paused = await _start(
            saver, turn, _call(DRAFT, "w1", "Event"), _call(JOURNEY, "j1", "Order")
        )
        assert turn.attempted == ["draft:Event"], "a journey can act: it waits"
        assert [call["id"] for call in pending_calls(paused)[1]] == ["j1"]

        journey_card, waits = await _answer(saver, turn, "confirm")
        assert waits and _card_label(journey_card) == "Journey act", "the journey asks its act"
        final, waits = await _answer(saver, turn, "confirm")

        assert not waits
        assert turn.attempted == ["draft:Event", "journey:Order", "journey:Order"]
        assert _answered(final).count("j1") == 1, "the journey's call keeps one answer"
        assert turn.model_calls == 1, "a journey keeps its rule: the loop goes on once it ends"


_KINDS = {"draft": DRAFT, "read": READ, "act": ACT}


@pytest.mark.parametrize(
    "kinds",
    [
        pytest.param(kinds, id="-".join(kinds))
        for kinds in itertools.chain.from_iterable(
            itertools.product(_KINDS, repeat=size) for size in (1, 2, 3)
        )
        if "draft" in kinds
    ],
)
async def test_every_order_of_drafts_reads_and_acts_keeps_one_answer_per_call(
    turn: _Turn, kinds: tuple[str, ...]
) -> None:
    """Property, over every message of up to three calls holding a draft.

    Before the person answers: each draft is prepared, each read runs, and only the acts
    placed AFTER the first draft wait. Once every card is answered: each call has exactly
    one answer, every decision ran before any act that waited for it, and the loop's model
    was never asked again.
    """
    calls = [_call(_KINDS[kind], f"c{index}", f"{kind}{index}") for index, kind in enumerate(kinds)]
    saver = production_saver()
    paused = await _start(saver, turn, *calls)

    first_draft = kinds.index("draft")
    waiting = {f"c{i}" for i, kind in enumerate(kinds) if kind == "act" and i > first_draft}
    assert {call["id"] for call in pending_calls(paused)[1]} == waiting
    assert sorted(_answered(paused)) == sorted(c["id"] for c in calls if c["id"] not in waiting)

    final, waits = paused, True
    while waits:
        final, waits = await _answer(saver, turn, "confirm")

    assert sorted(_answered(final)) == sorted(call["id"] for call in calls), "one answer each"
    assert pending_calls(final)[1] == []
    if waiting:
        acted = [turn.events.index(f"act:act{c[1:]}") for c in waiting]
        assert all(turn.events.index("decisions") < index for index in acted)
    assert turn.model_calls == 0


class TestWhatMayRunBesideAwaitingDrafts:
    """The manifest decides, never the tool's name (spec D7: an act waits)."""

    @pytest.mark.parametrize(
        ("policy", "delegates", "runs"),
        [
            ("read", False, True),
            ("draft", False, True),
            ("read", True, False),
            ("confirm", False, False),
            ("direct", False, False),
            ("reversible", False, False),
            ("artefact", False, False),
            ("sandboxed", False, False),
        ],
    )
    def test_a_read_and_a_draft_run_anything_else_waits(
        self, monkeypatch: pytest.MonkeyPatch, policy: str, delegates: bool, runs: bool
    ) -> None:
        manifest = replace(_manifest("probe_any_tool", policy), delegates_execution=delegates)
        monkeypatch.setattr(react_message_handoff, "available_manifest", lambda name: manifest)
        state = {
            "pending_draft_critique": {"draft_id": "d1"},
            "react_message_handoff": MessageHandoff(drafted=("w1",)).to_state(),
        }

        assert react_message_handoff.may_run_now(_call("probe_any_tool", "x", "q"), state) is runs

    def test_a_tool_no_manifest_declares_runs_it_acts_on_nothing(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.setattr(react_message_handoff, "available_manifest", lambda name: None)
        state = {
            "pending_draft_critique": {"draft_id": "d1"},
            "react_message_handoff": MessageHandoff(drafted=("w1",)).to_state(),
        }

        assert react_message_handoff.may_run_now(_call("unknown_tool", "x", "q"), state)

    @pytest.mark.parametrize(
        "handoff",
        [
            None,
            MessageHandoff(drafted=("w1",), calls=("w1", "a1"), resumed=True).to_state(),
        ],
    )
    def test_without_drafts_awaiting_every_call_runs(
        self, monkeypatch: pytest.MonkeyPatch, handoff: dict[str, Any] | None
    ) -> None:
        manifest = _manifest("probe_any_tool", "reversible")
        monkeypatch.setattr(react_message_handoff, "available_manifest", lambda name: manifest)
        state = {"pending_draft_critique": None, "react_message_handoff": handoff}

        assert react_message_handoff.may_run_now(_call("probe_any_tool", "x", "q"), state)


class TestTheHandOffRecordSurvivesTheCheckpoint:
    def test_every_field_round_trips_through_the_production_serializer(self) -> None:
        record = MessageHandoff(
            drafted=("w1", "w2"),
            calls=("w1", "r1", "w2", "a1"),
            resumed=True,
            report={"truncation": {"reason": "tool_budget", "iterations": 3}},
            tells=True,
        )
        serde = JsonPlusSerializer(allowed_msgpack_modules=_CHECKPOINT_ALLOWED_MODULES)

        restored = serde.loads_typed(serde.dumps_typed(record.to_state()))

        assert MessageHandoff.from_state(restored) == record

    @pytest.mark.parametrize(
        "value",
        [
            "not a record",
            {"drafted": []},
            {"drafted": ["w1"], "calls": "w1"},
            {"drafted": ["w1"], "resumed": "yes"},
            {"drafted": ["w1", ""]},
            {"drafted": ["w1"], "report": ["cut"]},
            {"drafted": ["w1"], "tells": "yes"},
        ],
    )
    def test_a_value_this_version_cannot_read_is_no_record(self, value: object) -> None:
        assert MessageHandoff.from_state(value) is None


class TestTheAnswerTakesTheWayOfItsMessage:
    """The router reads ONE door; a pipeline turn never holds a message's hand-off."""

    def _settled(self, handoff: MessageHandoff | None) -> dict[str, Any]:
        return {
            "pending_draft_critique": None,
            "draft_action_result": {"action": "confirm", "draft_id": "d1"},
            "react_message_handoff": handoff.to_state() if handoff else None,
            "react_asking_call": None,
        }

    def test_a_pipeline_answer_keeps_its_way(self) -> None:
        state = self._settled(None)

        assert route_from_hitl_dispatch(state) == NODE_INITIATIVE  # type: ignore[arg-type]

    @pytest.mark.parametrize(
        ("handoff", "destination"),
        [
            (MessageHandoff(drafted=("w1", "w2"), calls=("w1", "w2")), NODE_INITIATIVE),
            (MessageHandoff(drafted=("w1",), calls=("w1", "a1")), NODE_REACT_EXECUTE_TOOLS),
            (
                MessageHandoff(drafted=("w1",), calls=("w1", "a1"), resumed=True),
                NODE_INITIATIVE,
            ),
        ],
        ids=["drafts-alone", "carried-other-calls", "already-resumed"],
    )
    def test_only_a_message_that_carried_other_calls_comes_back(
        self, handoff: MessageHandoff, destination: str
    ) -> None:
        assert route_from_hitl_dispatch(self._settled(handoff)) == destination  # type: ignore[arg-type]

    def test_a_card_still_on_screen_is_answered_first(self) -> None:
        state = self._settled(MessageHandoff(drafted=("w1",), calls=("w1", "a1")))
        state["pending_draft_critique"] = {"draft_id": "d2"}

        assert route_from_hitl_dispatch(state) == NODE_DRAFT_CRITIQUE  # type: ignore[arg-type]


class TestTheFinalizeNodeOfAResumedMessage:
    async def test_it_counts_the_turn_once_as_a_draft_and_keeps_what_cut_it(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        recorded: list[str] = []
        monkeypatch.setattr(
            react_nodes, "_record_react_metrics", lambda _i, _s, status: recorded.append(status)
        )
        cut = {
            "truncation": {"reason": "tool_budget", "iterations": 2},
            "abandoned_calls": [READ],
        }
        state = _state(_call(DRAFT, "w1", "Event"), _call(READ, "r1", "Rain"))
        state["messages"].extend(
            [
                ToolMessage("Draft Event prepared.", tool_call_id="w1", name=DRAFT),
                ToolMessage("Not run.", tool_call_id="r1", name=READ, status="error"),
            ]
        )
        state["react_message_handoff"] = MessageHandoff(
            drafted=("w1",), calls=("w1", "r1"), resumed=True, report=cut
        ).to_state()

        finalized = await react_nodes.react_finalize_node(state, {})

        assert recorded == ["draft"], "counted once, as the turn it was"
        result = finalized["react_agent_result"]
        assert result["final_message"] == ""
        assert result["truncation"] == cut["truncation"]
        assert result["abandoned_calls"] == [READ]


class TestARequestThatAsksToBeToldIsAnsweredInWords:
    """Measured on dev (2026-12-12, real model and chat route): « create a routine, and tell me
    the time in Tokyo » read the time in one message and prepared the routine in the NEXT; the
    answer was the card alone and the time was never told. A request that asks to be told
    something (a ``read`` requirement, ADR-336) is answered in words, wherever its reads ran."""

    def _asking(self, *calls: ToolCall, told: bool) -> MessagesState:
        state = _state(*calls)
        goals = [
            GoalRequirement(
                domain="event",
                label="the event",
                source_quote="Crée l'événement",
                kind="action",
                operation="create",
            )
        ]
        if told:
            goals.append(
                GoalRequirement(
                    domain="weather", label="the weather", source_quote="dis-moi la météo"
                )
            )
        state["query_intelligence"] = {
            "original_query": "Crée l'événement et dis-moi la météo",
            "domains": ["event", "weather"],
            "requested_outcomes": [goal.model_dump(mode="json") for goal in goals],
        }
        return state

    async def test_a_lone_draft_of_a_request_asking_to_be_told_comes_back_to_be_written(
        self, turn: _Turn
    ) -> None:
        saver = production_saver()
        state = self._asking(_call(DRAFT, "w1", "Event"), told=True)
        await _graph(saver, turn).ainvoke(state, _CONFIG, context=_context())

        final, waits = await _answer(saver, turn, "confirm")

        assert not waits and len(turn.executed) == 1, "the decision ran once, in the tools node"
        assert len(final["executed_drafts"]) == 1, "so the response writes its answer"
        assert turn.model_calls == 0

    async def test_a_request_that_only_acts_keeps_the_card(self, turn: _Turn) -> None:
        saver = production_saver()
        state = self._asking(_call(DRAFT, "w1", "Event"), told=False)
        await _graph(saver, turn).ainvoke(state, _CONFIG, context=_context())

        final, waits = await _answer(saver, turn, "confirm")

        assert not waits and turn.executed == []
        assert final["draft_action_result"]["action"] == "confirm"
        assert not final.get("executed_drafts")


class TestARequestedActLeftUnpreparedIsTold:
    """Lot 6's first step (ReAct audit 2026-12-12): « create the event, then send its link to
    Paul ». The model prepares the event alone — the mail needs the event — and the loop hands
    its card off; once confirmed, the answer was the card alone: the mail was never sent, and
    nothing said so. A requested act no call of the turn touched (``missing``, ADR-336), when
    the request asked for more acts than the turn carried, makes the answer written: the
    response states what remains (``RequestedResultEvidence``)."""

    def _requesting(self, *calls: ToolCall, acts: list[tuple[str, str]]) -> MessagesState:
        state = _state(*calls)
        query = " puis ".join(quote for _domain, quote in acts)
        goals = [
            GoalRequirement(domain=domain, label=quote, source_quote=quote, kind="action")
            for domain, quote in acts
        ]
        state["query_intelligence"] = {
            "original_query": query,
            "domains": sorted({domain for domain, _quote in acts}),
            "requested_outcomes": [goal.model_dump(mode="json") for goal in goals],
        }
        return state

    async def test_an_act_the_turn_never_prepared_comes_back_to_be_written(
        self, turn: _Turn
    ) -> None:
        saver = production_saver()
        state = self._requesting(
            _call(DRAFT, "w1", "Event"),
            acts=[("probe", "Crée l'événement"), ("email", "envoie le lien à Paul")],
        )
        await _graph(saver, turn).ainvoke(state, _CONFIG, context=_context())

        final, waits = await _answer(saver, turn, "confirm")

        assert not waits and len(turn.executed) == 1, "the decision ran once, in the tools node"
        assert len(final["executed_drafts"]) == 1, "so the response writes what remains"
        assert turn.model_calls == 0

    @pytest.mark.parametrize(
        "acts,drafts",
        [
            # The analyzer placed the one act in another domain than the tool's: the act the
            # message carried answers it, the card stays.
            ([("task", "Crée l'événement")], 1),
            # Every requested act was prepared: two cards, nothing left to tell.
            ([("probe", "Crée l'événement"), ("probe", "crée le rappel")], 2),
        ],
        ids=["another-domain", "every-act-prepared"],
    )
    async def test_a_request_whose_acts_the_turn_carried_keeps_the_cards(
        self, turn: _Turn, acts: list[tuple[str, str]], drafts: int
    ) -> None:
        saver = production_saver()
        calls = [_call(DRAFT, f"w{index}", f"Act {index}") for index in range(1, drafts + 1)]
        await _graph(saver, turn).ainvoke(
            self._requesting(*calls, acts=acts), _CONFIG, context=_context()
        )

        final: dict[str, Any] = {}
        waits = True
        for _ in range(drafts):
            final, waits = await _answer(saver, turn, "confirm")

        assert not waits and turn.executed == []
        assert not final.get("executed_drafts")
