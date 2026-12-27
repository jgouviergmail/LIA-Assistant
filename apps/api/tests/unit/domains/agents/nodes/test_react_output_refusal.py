"""A reply the provider declined ends the loop, and the turn says so (ADR-310, amended).

Measured on 2026-12-22. Claude declined 24 calls of the ReAct loop out of 869 since
2026-12-07 on the generation in service (HTTP 200, ``stop_reason: refusal``, category
``reasoning_extraction``), most often the last call of the turn, the one that writes the
findings. The loop took the empty reply for its answer: it was written to the thread, the
router read a finished turn, the response node answered without knowing its findings had
been declined, and no counter moved.

The provider's own rules, which the classes below hold:

- a declined reply is no answer and plans nothing: its blocks « are incomplete », and a
  complete tool call may precede the refusal, so it is written nowhere and runs nothing;
- « a conversation that still holds the declined turn keeps getting refusals »: the reply
  leaves the thread as it was, for this turn and the ones after;
- sending the same request again usually returns another refusal: the loop stops there, and
  the answer is written from what the tools did return.
"""

from __future__ import annotations

import uuid
from typing import Any
from unittest.mock import patch

import pytest
from langchain_core.messages import AIMessage, BaseMessage, HumanMessage, ToolMessage
from prometheus_client import REGISTRY

from src.core.i18n_treatments import render_stop_reason
from src.domains.agents.constants import NODE_REACT_FINALIZE
from src.domains.agents.models import (
    MessagesState,
    add_messages_with_truncate,
    create_initial_state,
)
from src.domains.agents.nodes import react_nodes as rn
from src.domains.agents.nodes.react_output_guard import model_call_update
from src.domains.agents.nodes.routing import route_from_react_call_model
from src.domains.agents.services.runtime_failure_directive import build_truncation_block
from src.domains.agents.utils.react_budget import react_exit_reason, react_turn_reset
from src.infrastructure.llm.output_refusal import REFUSAL_REASONS
from tests.helpers.debug_observation import observing
from tests.helpers.react_model import answer_model_calls

pytestmark = [pytest.mark.unit]

_COUNTER = "react_output_refused_total"
_PARTIAL = "The three messages say that"


def _declined(
    content: str = "", *, category: str | None = "reasoning_extraction", **extra: Any
) -> AIMessage:
    """Anthropic's shape of a refusal, as the stream aggregates it."""
    return AIMessage(
        content=content,
        response_metadata={
            "stop_reason": "refusal",
            "stop_details": {"type": "refusal", "category": category},
        },
        **extra,
    )


def _counted(reason: str = "reasoning_extraction") -> float:
    return REGISTRY.get_sample_value(_COUNTER, {"reason": reason}) or 0.0


def _loop_state(
    *messages: BaseMessage,
    refused: bool = False,
    iteration: int = 2,
    budget: int = 70,
    passes: list[dict[str, Any]] | None = None,
) -> MessagesState:
    """A real ``MessagesState``, built by the production constructor."""
    state = create_initial_state(uuid.uuid4(), session_id="s", run_id="r")
    state["messages"] = list(messages)
    state["react_iteration"] = iteration
    state["react_max_iterations_effective"] = budget
    state["react_elapsed_seconds"] = 3.0
    state["react_output_refused"] = refused
    state["react_recovery_passes"] = passes or []
    return state


class TestADeclinedReplyNeverEntersTheThread:
    @pytest.mark.parametrize("content", ["", _PARTIAL], ids=["before-any-text", "mid-answer"])
    def test_nothing_of_it_is_written_to_the_messages(self, content: str) -> None:
        update = model_call_update(_declined(content), iteration=0, elapsed_seconds=1.5)

        assert update == {
            "react_output_refused": True,
            "react_iteration": 1,
            "react_elapsed_seconds": 1.5,
        }, "the call ran and is charged; its reply is no message of the conversation"

    def test_a_complete_tool_call_that_precedes_it_never_runs(self) -> None:
        """The refusal « replaces ``stop_reason: tool_use`` »: the block may look whole."""
        reply = _declined(
            tool_calls=[{"id": "c1", "name": "send_email_to_me_tool", "args": {"subject": "x"}}]
        )

        update = model_call_update(reply, iteration=3, elapsed_seconds=9.0)

        assert "messages" not in update and update["react_output_refused"] is True

    @pytest.mark.parametrize(
        ("reply", "reason"),
        [
            (_declined(category="a_category_of_tomorrow"), "refusal"),
            (AIMessage("", additional_kwargs={"refusal": "I can't help."}), "refusal"),
            (AIMessage("", response_metadata={"finish_reason": "SAFETY"}), "safety"),
            (
                AIMessage("", response_metadata={"finish_reason": "content_filter"}),
                "content_filter",
            ),
        ],
        ids=["unknown-category", "openai", "gemini", "content-filter"],
    )
    def test_every_familys_refusal_is_one(self, reply: AIMessage, reason: str) -> None:
        before = _counted(reason)

        update = model_call_update(reply, iteration=0, elapsed_seconds=0.1)

        assert update["react_output_refused"] is True and "messages" not in update
        assert _counted(reason) == before + 1

    def test_a_refusal_the_budget_cut_too_is_told_as_a_refusal(self) -> None:
        """Both are true; the refusal explains why there is no answer."""
        reply = AIMessage(
            "",
            additional_kwargs={"refusal": "I can't"},
            response_metadata={"finish_reason": "length"},
        )

        update = model_call_update(reply, iteration=0, elapsed_seconds=0.1)

        assert update["react_output_refused"] is True and "react_output_truncated" not in update

    def test_it_is_counted_by_reason_and_shown_on_the_turn_panel(self) -> None:
        before = _counted()

        with observing() as observer:
            model_call_update(_declined(), iteration=0, elapsed_seconds=0.1)

        assert _counted() == before + 1
        assert [(v.phase, v.data["detail"]) for v in observer.events] == [
            ("output_refused", "react_agent:reasoning_extraction")
        ]

    def test_its_line_in_the_logs_says_facts_and_no_word_of_it(self) -> None:
        with patch("src.domains.agents.nodes.react_output_guard.logger") as logger:
            model_call_update(_declined(_PARTIAL), iteration=4, elapsed_seconds=0.1)

        (event,), facts = logger.warning.call_args
        assert event == "react_output_refused"
        assert facts["reason"] == "reasoning_extraction" and facts["iteration"] == 5
        assert facts["content_chars"] == len(_PARTIAL)
        assert _PARTIAL not in str(facts)

    def test_every_reason_is_exported_at_zero(self) -> None:
        """A labelled counter that never fired has no series, and a panel reading it
        would say « no data » for a healthy zero (ADR-119)."""
        for reason in REFUSAL_REASONS:
            assert REGISTRY.get_sample_value(_COUNTER, {"reason": reason}) is not None, reason


class TestTheLoopStopsOnIt:
    def test_the_predicate_names_the_refusal(self) -> None:
        assert react_exit_reason(_loop_state(HumanMessage("q"), refused=True)) == "output_refused"

    def test_it_is_named_even_when_a_budget_ran_out_on_the_same_call(self) -> None:
        state = _loop_state(HumanMessage("q"), refused=True, iteration=70, budget=70)

        assert react_exit_reason(state) == "output_refused"

    def test_the_router_finalizes_and_tells_the_register_why(self) -> None:
        state = _loop_state(HumanMessage("q"), refused=True)

        with (
            patch("src.domains.agents.nodes.routing.note_stop_reason") as noted,
            patch("src.domains.agents.nodes.routing.logger") as logger,
        ):
            decision = route_from_react_call_model(state)

        assert decision == NODE_REACT_FINALIZE
        noted.assert_called_once_with("output_refused")
        assert "react_time_budget_exhausted" not in str(
            logger.warning.call_args_list
        ), "no time budget ran out: logging one would name the wrong cause"

    def test_the_next_turn_starts_without_it(self) -> None:
        assert react_turn_reset()["react_output_refused"] is False


class TestTheAnswerSaysSo:
    async def test_it_comes_from_the_tools_and_names_the_refusal(self) -> None:
        state = _loop_state(
            HumanMessage("q", id="h1"),
            AIMessage("", id="a1", tool_calls=[{"id": "c1", "name": "search", "args": {}}]),
            ToolMessage(content="3 results", tool_call_id="c1", id="t1"),
            refused=True,
        )

        result = await rn.react_finalize_node(state, {})

        react_result = result["react_agent_result"]
        assert react_result["final_message"] == "", "the response node writes from the results"
        assert react_result["truncation"] == {"reason": "output_refused", "iterations": 2}
        assert "abandoned_calls" not in react_result and "messages" not in result
        told = build_truncation_block({"react_agent_result": react_result})
        assert "output_refused" in told, "the model that answers learns the search stopped short"

    async def test_a_recovery_draft_is_handed_back_rather_than_traded_for_nothing(self) -> None:
        """ADR-310: the draft left the thread at the pass, and it IS the turn's answer."""
        state = _loop_state(
            HumanMessage("q", id="h1"),
            refused=True,
            passes=[{"anchor_id": "h1", "draft": "Draft answer.", "unresolved": ["the forecast"]}],
        )

        react_result = (await rn.react_finalize_node(state, {}))["react_agent_result"]

        assert react_result["final_message"] == "Draft answer."
        assert react_result["recovery"] == {"passes": 1, "outcome": "cut"}

    @pytest.mark.parametrize("language", ["fr", "en", "de", "es", "it", "zh-CN"])
    def test_the_register_reads_it_in_every_language(self, language: str) -> None:
        wording = render_stop_reason("output_refused", language)

        assert wording and wording != "output_refused"
        assert wording != render_stop_reason("output_truncated", language)


@pytest.fixture
def model(monkeypatch: pytest.MonkeyPatch) -> dict[str, list[Any]]:
    """A scripted model: each call pops the next reply and records what it was sent."""
    script: dict[str, list[Any]] = {"replies": [], "sent": []}

    async def fake_call(messages: list[BaseMessage], config: object) -> AIMessage:
        script["sent"].append(list(messages))
        reply: AIMessage = script["replies"].pop(0)
        return reply

    answer_model_calls(monkeypatch, rn, fake_call)
    return script


def _turn_start(state: MessagesState, question: HumanMessage) -> None:
    """What the router does at a new turn: reset the loop, append the question."""
    state.update(react_turn_reset())
    state["react_max_iterations_effective"] = 70
    state["messages"] = add_messages_with_truncate(state["messages"], [question])


async def _call(state: MessagesState) -> None:
    """One call of the loop, its update merged as the graph merges it."""
    update = await rn.react_call_model_node(state, config={})
    written = update.pop("messages", None)
    if written:
        state["messages"] = add_messages_with_truncate(state["messages"], written)
    state.update(update)  # type: ignore[typeddict-item]


async def test_a_turn_declined_at_its_last_call_leaves_the_next_one_clean(
    model: dict[str, list[Any]],
) -> None:
    """The refusal as it was measured, on the real nodes, router and reducer."""
    state = create_initial_state(uuid.uuid4(), session_id="s", run_id="r")
    state["react_system_blocks"] = ["You are LIA."]
    _turn_start(state, HumanMessage("What is left to do today?", id="h1"))
    model["replies"] = [_declined(_PARTIAL, id="declined-1")]

    await _call(state)

    assert route_from_react_call_model(state) == NODE_REACT_FINALIZE
    assert [m.id for m in state["messages"]] == ["h1"], "the declined reply is nowhere"
    assert len(model["sent"]) == 1, "the same request is not sent again"
    declined = (await rn.react_finalize_node(state, {}))["react_agent_result"]
    assert declined["final_message"] == "" and declined["truncation"]["reason"] == "output_refused"

    _turn_start(state, HumanMessage("And tomorrow?", id="h2"))
    assert react_exit_reason(state) is None, "the previous turn's refusal does not end this one"
    model["replies"] = [AIMessage("Two meetings.", id="ok-2")]
    await _call(state)

    assert _PARTIAL not in "\n".join(str(m.content) for m in model["sent"][-1])
    answered = (await rn.react_finalize_node(state, {}))["react_agent_result"]
    assert answered["final_message"] == "Two meetings." and "truncation" not in answered
