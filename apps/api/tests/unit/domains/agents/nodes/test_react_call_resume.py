"""A ReAct call that asked the person goes on once they answered (ADR-059 amendment (k)).

The production nodes, routers, reducers and state run in a real graph over a serialized
checkpoint: the first part of a call asks, the graph pauses on its card, and the answer —
taken by ANOTHER compiled graph, as another worker would — executes the decision, invokes
the same call again as its next part, and puts what it returns in place of the earlier
result. The loop then goes on: it did not end with the question.

The call is invoked under a ledger that serves a repeated key its first record, as the real
one does: a later part that claimed under the call's own key would never run.
"""

from __future__ import annotations

from collections.abc import Awaitable, Callable, Iterator
from dataclasses import dataclass, field
from typing import Any
from unittest.mock import AsyncMock, patch
from uuid import UUID

import pytest
from langchain_core.messages import AIMessage, ToolMessage
from langchain_core.messages.tool import ToolCall
from langchain_core.runnables import RunnableConfig
from langchain_core.tools import StructuredTool
from langgraph.checkpoint.memory import InMemorySaver
from langgraph.graph import END, START, StateGraph
from langgraph.types import Command

from src.core.constants import NODE_INITIATIVE
from src.core.context import request_tool_manifests_ctx
from src.domains.agents.browser import takeover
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
from src.domains.agents.nodes import react_call_resume
from src.domains.agents.nodes.hitl_dispatch_node import hitl_dispatch_node
from src.domains.agents.nodes.react_execution import pending_calls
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
from src.domains.agents.tools.call_resume import (
    CALL_REPORT_KEY,
    CallResume,
    asking,
    resume_for,
)
from src.domains.agents.tools.output import UnifiedToolOutput
from src.domains.agents.utils.message_filters import tool_call_ran
from tests.helpers.runtime_context import make_runtime_context
from tests.unit.domains.agents.nodes.react_execution_harness import (
    ServingLedger,
    production_saver,
    state_result,
)

pytestmark = pytest.mark.unit

USER = UUID("11111111-2222-3333-4444-555555555555")
JOURNEY = "probe_journey_tool"
OTHER_JOURNEY = "probe_other_journey_tool"
READ = "probe_read_tool"
_TASK = "Order the notebook"


#: Non-empty: the executor of the confirmed act fails.
_FAILING: set[str] = set()
#: What the loop's model asks next, in order: one message per call of its node.
_SCRIPT: list[AIMessage] = []


@dataclass
class _Journey:
    """A call in parts: each part asks one act until ``asks`` acts were asked."""

    asks: int = 1
    records: list[CallResume | None] = field(default_factory=list)
    #: What each part asks: an act LIA performs once confirmed, or the person's own hands.
    asking: DraftType = DraftType.BROWSER_COMMITMENT

    async def run(self, task: str) -> UnifiedToolOutput:
        record = resume_for({"task": task})
        self.records.append(record)
        if record is not None and not record.went_through:
            return UnifiedToolOutput.action_success(message="Stopped: the act did not run.")
        part = record.part if record is not None else 1
        if part > self.asks:
            return UnifiedToolOutput.action_success(message=f"Receipt after {part - 1} act(s).")
        draft = DraftService().create_draft(
            self.asking,
            content={"label": f"Act {part}", "site": "shop.example", "reason": "sign_in"},
            source_tool=JOURNEY,
        )
        return UnifiedToolOutput.data_success(
            message=f"Part {part} ran; act {part} awaits the person.",
            registry_updates=draft.registry_updates,
            metadata={
                "requires_confirmation": True,
                "pending_drafts": drafts_of(draft, JOURNEY, None),
                CALL_REPORT_KEY: asking({"task": task}, f"Report of part {part}."),
            },
        )


async def _read(query: str = "") -> UnifiedToolOutput:
    return UnifiedToolOutput.action_success(message=f"Read: {query}")


def _manifest(name: str, parameter: str, policy: str, scope: str | None) -> ToolManifest:
    return ToolManifest(
        name=name,
        agent="probe_agent",
        description=name,
        parameters=[ParameterSchema(name=parameter, type="string", required=True, description="p")],
        outputs=[],
        cost=CostProfile(est_tokens_in=10, est_tokens_out=10),
        permissions=PermissionProfile(required_scopes=[]),
        mutation_policy=policy,  # type: ignore[arg-type]
        mutation_policy_reason="A probe." if policy != "read" else None,
        tool_category="update" if policy != "read" else "readonly",
        exclusive_scope=scope,
    )


@pytest.fixture
def journey(monkeypatch: pytest.MonkeyPatch) -> Iterator[_Journey]:
    """The turn: its tools, its ledger, and an executor that performs what was confirmed."""
    from src.domains.agents.registry import get_global_registry

    monkeypatch.setattr(agent_registry, "_global_registry", agent_registry.AgentRegistry())
    monkeypatch.setattr(tool_registry, "_TOOL_REGISTRY", {})
    monkeypatch.setattr(tool_registry, "_INITIALIZED", True)
    gate_runtime.reset_policy_cache()
    probe = _Journey()
    manifests = [
        _manifest(JOURNEY, "task", "reversible", "browser_session"),
        _manifest(OTHER_JOURNEY, "task", "reversible", "browser_session"),
        _manifest(READ, "query", "read", None),
    ]
    runs: tuple[Callable[..., Awaitable[UnifiedToolOutput]], ...] = (probe.run, probe.run, _read)
    for manifest, coroutine in zip(manifests, runs, strict=True):
        tool_registry.register_external_tool(
            StructuredTool.from_function(
                coroutine=coroutine, name=manifest.name, description=manifest.name
            )
        )
        get_global_registry().register_tool_manifest(manifest, override=True)
    run = make_runtime_context(
        user_id=USER, thread_id="journey", conversation_id="journey", execution_mode="react"
    )

    async def executed(state: MessagesState, *_: Any) -> dict[str, Any]:
        decision = dict(state.get("draft_action_result") or {})
        done = decision.get("action") == "confirm"
        return {
            "status": ("error" if _FAILING else "success") if done else "cancelled",
            "action": decision.get("action"),
            "draft_id": decision.get("draft_id"),
            "draft_type": decision.get("draft_type"),
            "data": {"url": "https://shop.example/next"} if done and not _FAILING else {},
        }

    async def no_store() -> None:
        return None

    token = request_tool_manifests_ctx.set(manifests)
    _FAILING.clear()
    _SCRIPT.clear()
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
        treatment_collector(),
    ):
        yield probe
    request_tool_manifests_ctx.reset(token)
    gate_runtime.reset_policy_cache()


async def _model(state: MessagesState) -> dict[str, object]:
    """The loop's model, scripted: its next request, or nothing more to ask."""
    return {"messages": [_SCRIPT.pop(0)]} if _SCRIPT else {}


def _after_model(state: MessagesState) -> str:
    return NODE_REACT_EXECUTE_TOOLS if pending_calls(state)[1] else END


def _graph(saver: InMemorySaver) -> Any:
    """The production nodes and routers around the card; the loop's model is scripted."""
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
    builder.add_node("react_call_model", _model)
    builder.add_edge(START, NODE_REACT_EXECUTE_TOOLS)
    builder.add_conditional_edges(
        "react_call_model",
        _after_model,
        {NODE_REACT_EXECUTE_TOOLS: NODE_REACT_EXECUTE_TOOLS, END: END},
    )
    builder.add_conditional_edges(
        NODE_REACT_EXECUTE_TOOLS,
        route_from_react_execute_tools,
        {
            NODE_REACT_EXECUTE_TOOLS: NODE_REACT_EXECUTE_TOOLS,
            "react_finalize": END,
            "react_call_model": "react_call_model",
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


def _call(name: str, call_id: str, **args: str) -> ToolCall:
    return {"name": name, "id": call_id, "args": args, "type": "tool_call"}


def _state(*calls: ToolCall) -> MessagesState:
    state = create_initial_state(USER, session_id="journey", run_id="journey")
    state["messages"] = [AIMessage(content="", id="model-1", tool_calls=list(calls))]
    state["react_tool_names"] = [JOURNEY, OTHER_JOURNEY, READ]
    state["react_hitl_map"] = dict.fromkeys(state["react_tool_names"], False)
    state["react_iteration"] = 1
    state["user_language"] = "en"
    return state


_CONFIG: RunnableConfig = {
    "configurable": {"thread_id": "journey"},
    "metadata": {"run_id": "run-journey"},
    "recursion_limit": 50,
}


def _context() -> LiaRuntimeContext:
    return make_runtime_context(
        user_id=USER, thread_id="journey", conversation_id="journey", execution_mode="react"
    )


async def _start(saver: InMemorySaver, *calls: ToolCall) -> MessagesState:
    await _graph(saver).ainvoke(_state(*calls), _CONFIG, context=_context())
    saved = await _graph(saver).aget_state(_CONFIG)
    assert saved.tasks and saved.tasks[0].interrupts, "the graph pauses on the act's card"
    return state_result(saved.values)


async def _answer(saver: InMemorySaver, action: str) -> MessagesState:
    """The person's answer, taken by a graph compiled anew: only the checkpoint is shared."""
    result = await _graph(saver).ainvoke(
        Command(resume={"action": action}), _CONFIG, context=_context()
    )
    return state_result(result)


def _card(state: MessagesState) -> dict[str, Any]:
    """The draft the graph is paused on."""
    draft = state["pending_draft_critique"]
    assert draft is not None, "the graph is paused on an act's card"
    return draft


def _answers(state: MessagesState) -> list[ToolMessage]:
    return [message for message in state["messages"] if isinstance(message, ToolMessage)]


class TestTheCallGoesOnOnceThePersonAgreed:
    async def test_the_first_part_asks_and_the_loop_is_not_over(self, journey: _Journey) -> None:
        paused = await _start(production_saver(), _call(JOURNEY, "j1", task=_TASK))

        assert _card(paused)["draft_type"] == "browser_commitment"
        assert "call_report" not in _card(paused), "never on a card's draft"
        assert paused["react_agent_result"] is None, "the loop did not end with the question"
        (provisional,) = _answers(paused)
        assert provisional.tool_call_id == "j1" and "Part 1 ran" in str(provisional.content)

    async def test_agreed_the_same_call_runs_its_next_part_in_place_of_the_first(
        self, journey: _Journey
    ) -> None:
        saver = production_saver()
        paused = await _start(saver, _call(JOURNEY, "j1", task=_TASK))

        resumed = await _answer(saver, "confirm")

        assert len(journey.records) == 2, "the part that goes on RAN: it was not served a record"
        record = journey.records[1]
        assert record is not None and record.reports == ("Report of part 1.",)
        assert [act.outcome for act in record.last_acts] == ["done"]
        assert record.last_acts[0].result == {"url": "https://shop.example/next"}
        (final,) = _answers(resumed)
        assert final.tool_call_id == "j1" and "Receipt after 1 act(s)." in str(final.content)
        assert final.id == _answers(paused)[0].id, "it REPLACES the earlier result"
        assert resumed["pending_draft_critique"] is None
        assert resumed["draft_action_result"] is None, "the decision was executed: once"
        assert len(resumed["executed_drafts"]) == 1, "the response tells the act from its record"

    async def test_a_page_handed_to_the_person_pauses_the_call_and_it_goes_on_once_given_back(
        self, journey: _Journey
    ) -> None:
        """ADR-403: a takeover is a pause of its task — the same mechanism, another question."""
        journey.asking = DraftType.BROWSER_TAKEOVER
        saver = production_saver()
        paused = await _start(saver, _call(JOURNEY, "j1", task=_TASK))
        assert _card(paused)["draft_type"] == "browser_takeover"
        assert paused["react_agent_result"] is None, "the loop did not end with the question"

        # The live view ended « done »: the server attests the page was given back.
        with patch.object(takeover, "given_back", AsyncMock(return_value=True)):
            resumed = await _answer(saver, "confirm")

        assert len(journey.records) == 2, "the same call went on"
        record = journey.records[1]
        assert record is not None and record.went_through
        assert record.last_acts[0].draft_type == "browser_takeover"
        (final,) = _answers(resumed)
        assert final.id == _answers(paused)[0].id and "Receipt after 1 act(s)." in str(
            final.content
        )

    async def test_a_yes_typed_beside_the_card_gives_no_page_back_and_the_call_still_waits(
        self, journey: _Journey
    ) -> None:
        """Only the live view gives a page back: a word resumes nothing, and the card stays."""
        journey.asking = DraftType.BROWSER_TAKEOVER
        saver = production_saver()
        paused = await _start(saver, _call(JOURNEY, "j1", task=_TASK))

        with patch.object(takeover, "given_back", AsyncMock(return_value=False)):
            await _graph(saver).ainvoke(
                Command(resume={"action": "confirm"}), _CONFIG, context=_context()
            )
        saved = await _graph(saver).aget_state(_CONFIG)

        assert saved.tasks and saved.tasks[0].interrupts, "the graph pauses on the card again"
        waiting = state_result(saved.values)
        assert _card(waiting)["draft_id"] == _card(paused)["draft_id"], "the same card"
        assert waiting["draft_clarification_question"], "and it says how it is answered"
        assert len(journey.records) == 1, "the call did not go on: nobody gave the page back"

        # Then the person takes the wheel and gives the page back: the same call goes on.
        with patch.object(takeover, "given_back", AsyncMock(return_value=True)):
            resumed = await _answer(saver, "confirm")

        assert len(journey.records) == 2
        assert journey.records[1] is not None and journey.records[1].went_through
        assert resumed["pending_draft_critique"] is None

    async def test_a_part_that_asks_again_pauses_again_then_ends(self, journey: _Journey) -> None:
        journey.asks = 2
        saver = production_saver()
        await _start(saver, _call(JOURNEY, "j1", task=_TASK))

        await _graph(saver).ainvoke(
            Command(resume={"action": "confirm"}), _CONFIG, context=_context()
        )
        second = state_result((await _graph(saver).aget_state(_CONFIG)).values)
        assert _card(second)["draft_content"]["label"] == "Act 2"
        final = await _answer(saver, "confirm")

        assert [len(record.rounds) if record else 0 for record in journey.records] == [0, 1, 2]
        assert "Receipt after 2 act(s)." in str(_answers(final)[0].content)
        assert len(final["executed_drafts"]) == 2, "each act keeps its own record"

    async def test_the_calls_beside_it_wait_for_the_answer_then_run(
        self, journey: _Journey
    ) -> None:
        saver = production_saver()
        paused = await _start(
            saver, _call(JOURNEY, "j1", task=_TASK), _call(READ, "r1", query="weather")
        )
        assert [answer.tool_call_id for answer in _answers(paused)] == ["j1"]

        resumed = await _answer(saver, "confirm")

        assert {answer.tool_call_id for answer in _answers(resumed)} == {"j1", "r1"}


class TestTheCallStopsWhenTheActDidNotRun:
    async def test_refused_the_call_is_told_and_says_it(self, journey: _Journey) -> None:
        saver = production_saver()
        await _start(saver, _call(JOURNEY, "j1", task=_TASK))

        resumed = await _answer(saver, "cancel")

        assert len(journey.records) == 1, "the call is not invoked again: nothing more is done"
        (told,) = _answers(resumed)
        assert told.tool_call_id == "j1" and "REFUSED" in str(told.content)
        assert "Report of part 1." in str(told.content), "what it had found is not lost"
        assert told.status == "success", "the person's no is an answer; its card tells the act"
        assert resumed["react_agent_result"] is None, "the rest of the request still runs"
        assert len(resumed["executed_drafts"]) == 1 and resumed["draft_action_result"] is None

    async def test_an_act_that_failed_is_never_read_as_done(self, journey: _Journey) -> None:
        _FAILING.add("executor")
        saver = production_saver()
        await _start(saver, _call(JOURNEY, "j1", task=_TASK))

        resumed = await _answer(saver, "confirm")

        assert len(journey.records) == 1, "a call never goes on from an act that did not run"
        assert "could NOT be performed" in str(_answers(resumed)[0].content)


class TestNoOtherJourneyOpensOnceThePersonAnswered:
    @pytest.mark.parametrize("action", ["confirm", "cancel"])
    async def test_a_call_of_the_same_scope_is_refused_and_said(
        self, journey: _Journey, action: str
    ) -> None:
        _SCRIPT.append(
            AIMessage(
                content="", id="model-2", tool_calls=[_call(OTHER_JOURNEY, "j2", task="Another")]
            )
        )
        saver = production_saver()
        await _start(saver, _call(JOURNEY, "j1", task=_TASK))

        final = await _answer(saver, action)

        refused = next(m for m in _answers(final) if m.tool_call_id == "j2")
        assert len(journey.records) == (2 if action == "confirm" else 1), "no other journey ran"
        assert not tool_call_ran(refused), "a call that never ran is no failure of the turn"
        assert "already" in str(refused.content) and "this turn" in str(refused.content)

    async def test_a_read_beside_it_still_runs(self, journey: _Journey) -> None:
        _SCRIPT.append(
            AIMessage(content="", id="model-2", tool_calls=[_call(READ, "r2", query="news")])
        )
        saver = production_saver()
        await _start(saver, _call(JOURNEY, "j1", task=_TASK))

        final = await _answer(saver, "confirm")

        read = next(m for m in _answers(final) if m.tool_call_id == "r2")
        assert read.status == "success" and "Read: news" in str(read.content)


class TestARecordThisVersionCannotRead:
    """Written by another version across a deployment: the route never crashes on it."""

    @pytest.mark.parametrize(
        "record",
        [
            {"arguments": {}, "rounds": [{"report": "x", "acts": [{"outcome": "unheard_of"}]}]},
            "not a record",
            None,
        ],
    )
    def test_the_journey_does_not_go_on_and_the_decision_takes_the_card_s_way(
        self, record: object
    ) -> None:
        state = _state(_call(JOURNEY, "j1", task=_TASK))
        state["react_asking_call"] = {"call": {"id": "j1", "name": JOURNEY}, "record": record}
        state["draft_action_result"] = {"action": "confirm", "draft_id": "d1"}

        assert react_call_resume.answer_due(state) is False
        assert route_from_hitl_dispatch(state) == NODE_INITIATIVE

    def test_a_settled_journey_leaves_a_later_draft_its_own_way(self) -> None:
        """An e-mail the loop prepared after the journey is no answer to the journey."""
        settled = CallResume({"task": _TASK}, ()).to_state()
        settled["rounds"] = [
            {
                "report": "Report of part 1.",
                "acts": [{"draft_type": "x", "content": {}, "outcome": "done", "result": {}}],
            }
        ]
        state = _state(_call(JOURNEY, "j1", task=_TASK))
        state["react_asking_call"] = {"call": {"id": "j1", "name": JOURNEY}, "record": settled}
        state["draft_action_result"] = {"action": "confirm", "draft_id": "mail-1"}

        assert react_call_resume.answer_due(state) is False
