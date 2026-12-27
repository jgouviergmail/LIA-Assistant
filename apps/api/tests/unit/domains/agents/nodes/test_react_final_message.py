"""The ReAct loop's reasoning never leaves the loop (ADR-310 amendment 2026-11-24).

Measured in production on 2026-11-24. The ReAct prompt asks the model to wrap
its internal reasoning in ``<thought>`` blocks, and the loop's messages were
written to the thread with them. Every later model call read those blocks back
as earlier assistant turns. Claude refuses such a conversation
(``stop_reason: refusal``, ``stop_details.category: reasoning_extraction``, « the
Terms of Service restrictions on reverse engineering or duplicating model
outputs ») and a refusal arrives as an empty answer: six morning routines of ten
« succeeded » with nothing in the chat. Replayed on the vendor API: 8 refusals in
9 sends of four refused turns as they were sent, 0 in 9 sends of the same turns
without the blocks. A synthetic history of three short turns reproduces it (3 of
3 refused with the blocks, 0 of 3 without).
"""

from __future__ import annotations

import time
from collections import Counter
from typing import Any

import pytest
from langchain_core.messages import AIMessage, BaseMessage, HumanMessage, RemoveMessage, ToolMessage
from prometheus_client import REGISTRY

from src.core.constants import CONTEXT_PRIOR_ANSWER_UNFORMATTED_MARKER
from src.domains.agents.models import add_messages_with_truncate
from src.domains.agents.nodes import react_nodes
from src.domains.agents.nodes.react_call_execution import Executed, _draft_update
from src.domains.agents.nodes.react_final_message import (
    SCRATCHPAD_TAG,
    scratchpad_repairs,
    turn_start_history_repairs,
    without_scratchpad,
)
from src.domains.agents.nodes.react_message_handoff import queued_drafts
from src.domains.agents.nodes.react_recovery import (
    declared_unresolved,
    react_recovery_node,
    recovery_report,
    recovery_shown,
)
from src.domains.agents.nodes.response_node import _prepare_conversational_messages
from src.domains.agents.prompts.scratchpad import render_scratchpad
from src.domains.agents.utils.message_filters import empty_answer_removals
from src.infrastructure.llm.message_view import MODEL_VIEW_KEY, MODEL_VIEW_VERSION
from tests.helpers.debug_observation import observing

pytestmark = [pytest.mark.unit]

REASONING = (
    "<thought>The person wants tomorrow's forecast for Lyon. I called the forecast "
    "tool; it returned a high of 12C and rain in the afternoon.</thought>"
)
FINDINGS = "City: Lyon\nHigh: 12C\nRain: 14:00-18:00\nSource tool: get_weather_forecast_tool"
DRAFT = f"{REASONING}\n{FINDINGS}"
DECLARATION = "<unresolved>\n- Pollen in Lyon: forecast tool, web search\n</unresolved>"
FACT = "Pollen in Lyon: forecast tool, web search"
CALL = {"id": "c1", "name": "get_weather_forecast_tool", "args": {}}


def _reasoning_free(messages: list[BaseMessage]) -> bool:
    return all(f"<{SCRATCHPAD_TAG}>" not in str(message.content) for message in messages)


def _repaired_count(action: str) -> float:
    labels = {"shape": "reasoning_scratchpad", "action": action}
    return REGISTRY.get_sample_value("langgraph_history_repairs_total", labels) or 0.0


class TestWhatAScratchpadIs:
    def test_the_reasoning_goes_and_the_findings_stay(self) -> None:
        assert without_scratchpad(DRAFT) == FINDINGS

    def test_a_text_without_reasoning_is_returned_as_it_is(self) -> None:
        assert without_scratchpad(FINDINGS) is FINDINGS

    def test_every_block_goes(self) -> None:
        text = f"{REASONING}\nCity: Lyon\n<thought>Now the second facet.</thought>\nHigh: 12C"

        assert without_scratchpad(text) == "City: Lyon\n\nHigh: 12C"

    def test_a_block_nested_in_a_block_goes_with_it(self) -> None:
        assert without_scratchpad("<thought>a<thought>b</thought>c</thought>\nFact: 1") == "Fact: 1"

    def test_a_declaration_written_inside_the_reasoning_is_kept(self) -> None:
        """``<unresolved>`` is the loop's protocol, not its reasoning (ADR-310): the
        recovery and the metrics read it wherever the model put it."""
        draft = f"<thought>I tried two sources.\n{DECLARATION}</thought>\n{FINDINGS}"

        cleaned = without_scratchpad(draft)

        assert "<thought>" not in cleaned and "I tried two sources" not in cleaned
        assert declared_unresolved(AIMessage(cleaned)) == declared_unresolved(AIMessage(draft))
        assert declared_unresolved(AIMessage(cleaned)) == (FACT,)

    def test_a_block_runs_from_the_last_opening_before_its_closing(self) -> None:
        """A model that NAMES the tag in its prose opens nothing (the same rule as
        ``<unresolved>``): read from the first opening, the prose would go too."""
        text = "Findings are outside the <thought> tags.\n<thought>reasoning</thought>\nFact: 1"

        cleaned = without_scratchpad(text)

        assert "Findings are outside the <thought> tags." in cleaned
        assert "reasoning" not in cleaned and "Fact: 1" in cleaned

    def test_the_tag_is_read_whatever_its_case(self) -> None:
        assert without_scratchpad("<THOUGHT>x</Thought>\nFact: 1") == "Fact: 1"

    def test_an_opening_never_closed_is_left_alone(self) -> None:
        """Nothing says where it ends: removing to the end could take the findings.
        A provider-cut output — the usual unclosed block — never enters the thread
        (ADR-275)."""
        text = "Fact: 1\nAs the <thought> section says"

        assert without_scratchpad(text) is text

    def test_the_rest_of_the_text_keeps_its_spacing(self) -> None:
        """Only the blocks go: a code sample keeps its blank lines."""
        code = "```\nline 1\n\n\n\nline 2\n```"

        assert without_scratchpad(f"{code}\n{REASONING}") == code

    def test_removing_twice_changes_nothing(self) -> None:
        once = without_scratchpad(DRAFT + "\n" + REASONING)

        assert without_scratchpad(once) is once

    @pytest.mark.parametrize(
        "unit",
        ["<thought>", "</thought>", "<thought><unresolved>", "<thought>x</unresolved>"],
        ids=["openings", "closings", "opening_then_declaration", "unbalanced"],
    )
    def test_hostile_input_is_read_in_linear_time(self, unit: str) -> None:
        text = unit * (200_000 // len(unit))

        started = time.perf_counter()
        without_scratchpad(text)

        assert time.perf_counter() - started < 0.5

    def test_hostile_nesting_costs_a_bounded_number_of_passes(self) -> None:
        depth = 200_000 // 19
        text = "<thought>" * depth + "</thought>" * depth

        started = time.perf_counter()
        without_scratchpad(text)

        assert time.perf_counter() - started < 0.5


class TestWhichMessagesAreRepaired:
    def test_only_an_assistant_turn_carrying_reasoning_is_replaced(self) -> None:
        messages: list[BaseMessage] = [
            HumanMessage("<thought>the person's own words</thought> hello", id="h1"),
            AIMessage(
                DRAFT,
                id="a1",
                additional_kwargs={"reasoning_content": "kept"},
                response_metadata={"model_name": "m"},
            ),
            ToolMessage("<thought>tool text</thought>", tool_call_id="c1", id="t1"),
            AIMessage(FINDINGS, id="a2"),
        ]

        repairs = scratchpad_repairs(messages)

        assert list(repairs) == ["a1"]
        replaced = repairs["a1"]
        assert isinstance(replaced, AIMessage)
        assert replaced.id == "a1" and replaced.content == FINDINGS
        assert replaced.additional_kwargs == {"reasoning_content": "kept"}
        assert replaced.response_metadata == {"model_name": "m"}

    def test_the_calls_of_a_message_survive(self) -> None:
        replaced = scratchpad_repairs([AIMessage(DRAFT, id="a1", tool_calls=[CALL])])["a1"]

        assert isinstance(replaced, AIMessage) and [c["id"] for c in replaced.tool_calls] == ["c1"]

    def test_a_message_of_reasoning_alone_that_calls_nothing_is_removed(self) -> None:
        """An empty assistant turn is one more thing a provider refuses."""
        repair = scratchpad_repairs([AIMessage(REASONING, id="a1")])["a1"]

        assert isinstance(repair, RemoveMessage) and repair.id == "a1"

    def test_a_call_whose_text_was_reasoning_alone_keeps_its_calls(self) -> None:
        replaced = scratchpad_repairs([AIMessage(REASONING, id="a1", tool_calls=[CALL])])["a1"]

        assert isinstance(replaced, AIMessage)
        assert replaced.content == "" and [c["id"] for c in replaced.tool_calls] == ["c1"]

    def test_list_shaped_content_keeps_its_other_blocks(self) -> None:
        thinking = {"type": "thinking", "thinking": "native", "signature": "s"}
        message = AIMessage([thinking, {"type": "text", "text": DRAFT}], id="a1")

        replaced = scratchpad_repairs([message])["a1"]

        assert isinstance(replaced, AIMessage)
        assert replaced.content == [thinking, {"type": "text", "text": FINDINGS}]

    def test_a_text_block_left_empty_is_dropped(self) -> None:
        """An empty text block is refused by the vendor that refused the reasoning."""
        use = {"type": "tool_use", "id": "c1", "name": "get_weather_forecast_tool", "input": {}}
        message = AIMessage([{"type": "text", "text": REASONING}, use], id="a1", tool_calls=[CALL])

        replaced = scratchpad_repairs([message])["a1"]

        assert isinstance(replaced, AIMessage) and replaced.content == [use]

    def test_a_message_without_an_id_cannot_be_repaired(self) -> None:
        assert scratchpad_repairs([AIMessage(DRAFT, id=None)]) == {}


class TestTheTurnStartRepairs:
    def test_a_healthy_history_needs_nothing(self) -> None:
        assert (
            turn_start_history_repairs([HumanMessage("q", id="h1"), AIMessage(FINDINGS, id="a1")])
            == []
        )

    def test_a_message_needing_both_repairs_gets_one_operation(self) -> None:
        """Two operations on one id would let the later one undo the earlier: the
        dangling-call repair is computed on the message the scratchpad left."""
        dangling = AIMessage(DRAFT, id="a1", tool_calls=[{"id": "c1", "name": "x", "args": {}}])

        operations = turn_start_history_repairs([HumanMessage("q", id="h1"), dangling])

        assert len(operations) == 1
        operation = operations[0]
        assert isinstance(operation, AIMessage) and not isinstance(operation, RemoveMessage)
        assert operation.id == "a1" and operation.content == FINDINGS and not operation.tool_calls

    def test_only_the_turn_start_counts_a_repair(self) -> None:
        """The loop's exits remove reasoning as a matter of course; a count at the
        turn start says a message reached a later turn with it."""
        before = _repaired_count("replacement")

        scratchpad_repairs([AIMessage(DRAFT, id="a1")])
        assert _repaired_count("replacement") == before

        turn_start_history_repairs([HumanMessage("q", id="h1"), AIMessage(DRAFT, id="a1")])
        assert _repaired_count("replacement") == before + 1

    async def test_through_the_real_reducer_the_response_reads_no_reasoning(self) -> None:
        history: list[BaseMessage] = [
            HumanMessage("What's the weather tomorrow?", id="h1"),
            AIMessage(DRAFT, id="a1"),
            AIMessage(f"Demain à Lyon : {FINDINGS}", id="a2"),
            AIMessage(REASONING, id="a3"),
            HumanMessage("And on Friday?", id="h2"),
        ]

        async def response_history(messages: list[BaseMessage]) -> list[BaseMessage]:
            return await _prepare_conversational_messages(
                {"messages": messages},  # type: ignore[arg-type]
                "run",
                neutralize_history_formatting=True,
                plan_rejection_reason=None,
                current_turn_attachments=None,
                last_user_message="And on Friday?",
                has_vision_content=False,
            )

        assert not _reasoning_free(await response_history(history)), "the leak this repairs"
        repaired = add_messages_with_truncate(history, turn_start_history_repairs(history))

        assert _reasoning_free(await response_history(repaired))
        assert [m.id for m in repaired] == ["h1", "a1", "a2", "h2"]


class TestTheTurnsNobodyWrote:
    """ADR-303 amendment 2026-11-24: before the response node said why, a refused
    answer stayed in the thread as it came — no text, a model view reduced to the
    bare marker — and every later model read an assistant turn that said nothing."""

    @staticmethod
    def _refused(message_id: str) -> AIMessage:
        view = {"version": MODEL_VIEW_VERSION, "content": CONTEXT_PRIOR_ANSWER_UNFORMATTED_MARKER}
        return AIMessage(
            content=[],
            id=message_id,
            additional_kwargs={MODEL_VIEW_KEY: view},
            response_metadata={"stop_reason": "refusal"},
        )

    def test_a_refused_answer_left_in_the_thread_is_removed(self) -> None:
        history = [HumanMessage("q", id="h1"), self._refused("a1"), HumanMessage("q2", id="h2")]

        operations = turn_start_history_repairs(history)

        assert [(type(op).__name__, op.id) for op in operations] == [("RemoveMessage", "a1")]
        assert [m.id for m in add_messages_with_truncate(history, operations)] == ["h1", "h2"]

    def test_an_answer_whose_view_says_something_stays(self) -> None:
        view = {
            "version": MODEL_VIEW_VERSION,
            "content": f"{CONTEXT_PRIOR_ANSWER_UNFORMATTED_MARKER} Lyon: 12C",
        }
        cards_only = AIMessage(content="", id="a1", additional_kwargs={MODEL_VIEW_KEY: view})

        assert empty_answer_removals([cards_only]) == []

    def test_an_answer_of_widgets_alone_stays(self) -> None:
        """Its view is the bare marker — widgets are not facts — but the person saw its markup."""
        view = {"version": MODEL_VIEW_VERSION, "content": CONTEXT_PRIOR_ANSWER_UNFORMATTED_MARKER}
        widgets = AIMessage(
            content='<div class="lia-response"><div data-registry-id="w1"></div></div>',
            id="a1",
            additional_kwargs={MODEL_VIEW_KEY: view},
        )

        assert empty_answer_removals([widgets]) == []

    def test_a_call_or_a_message_without_an_id_is_left_alone(self) -> None:
        call = AIMessage(content="", id="a1", tool_calls=[CALL])

        assert empty_answer_removals([call, AIMessage(content="", id=None)]) == []

    def test_an_id_another_repair_mends_gets_no_second_operation(self) -> None:
        """The reducer refuses to remove one id twice."""
        use = {"type": "tool_use", "id": "c9", "name": "x", "input": {}}
        dangling_block = AIMessage(content=[use], id="a1")

        operations = turn_start_history_repairs([HumanMessage("q", id="h1"), dangling_block])

        assert [op.id for op in operations] == ["a1"]

    def test_the_turn_start_counts_what_it_removed(self) -> None:
        labels = {"shape": "empty_answer", "action": "removal"}
        before = REGISTRY.get_sample_value("langgraph_history_repairs_total", labels) or 0.0

        turn_start_history_repairs([HumanMessage("q", id="h1"), self._refused("a1")])

        assert REGISTRY.get_sample_value("langgraph_history_repairs_total", labels) == before + 1


class TestEveryTurnStartRepairIsSaid:
    """What the turn start counts, the debug panel is told: one verdict per count,
    under the same shape and action (ADR-107 amendment 2026-12-23)."""

    _PAIRS = (
        ("reasoning_scratchpad", "replacement"),
        ("empty_answer", "removal"),
        ("tool_calls", "replacement"),
        ("call_block", "removal"),
    )

    @staticmethod
    def _counted(shape: str, action: str) -> float:
        labels = {"shape": shape, "action": action}
        return REGISTRY.get_sample_value("langgraph_history_repairs_total", labels) or 0.0

    def test_each_counted_repair_is_said_once_under_its_shape_and_action(self) -> None:
        use = {"type": "tool_use", "id": "c9", "name": "x", "input": {}}
        history: list[BaseMessage] = [
            HumanMessage("q", id="h1"),
            AIMessage(DRAFT, id="a1"),  # reasoning left in the thread
            TestTheTurnsNobodyWrote._refused("a2"),  # an answer no model wrote
            AIMessage("text", id="a3", tool_calls=[CALL]),  # a call never answered
            AIMessage(content=[use], id="a4"),  # a call block never answered
            HumanMessage("q2", id="h2"),
        ]
        before = {pair: self._counted(*pair) for pair in self._PAIRS}

        with observing() as observer:
            turn_start_history_repairs(history)
            said = Counter(
                str(event.data["detail"])
                for event in observer.events
                if event.phase == "history_repaired"
            )

        counted = Counter(
            {
                f"{shape}:{action}": round(self._counted(shape, action) - before[(shape, action)])
                for shape, action in self._PAIRS
            }
        )
        assert counted == Counter(f"{shape}:{action}" for shape, action in self._PAIRS)
        assert said == counted


def _finalize_state(last: AIMessage) -> dict[str, Any]:
    return {
        "messages": [HumanMessage("What's the weather tomorrow?", id="h1"), last],
        "react_iteration": 2,
        "react_max_iterations_effective": 90,
        "react_elapsed_seconds": 1.0,
        "react_start_time": 0.0,
    }


class TestTheLoopsExit:
    async def test_the_answer_handed_to_the_synthesis_carries_no_reasoning(self) -> None:
        result = await react_nodes.react_finalize_node(
            _finalize_state(AIMessage(DRAFT, id="final")), {}
        )

        assert result["react_agent_result"]["final_message"] == FINDINGS

    async def test_through_the_real_reducer_the_thread_keeps_the_findings_alone(self) -> None:
        state = _finalize_state(AIMessage(DRAFT, id="final"))

        result = await react_nodes.react_finalize_node(state, {})
        thread = add_messages_with_truncate(state["messages"], result["messages"])

        assert [m.id for m in thread] == ["h1", "final"]
        assert thread[-1].content == FINDINGS

    async def test_a_final_message_of_reasoning_alone_leaves_the_thread(self) -> None:
        state = _finalize_state(AIMessage(REASONING, id="final"))

        result = await react_nodes.react_finalize_node(state, {})
        thread = add_messages_with_truncate(state["messages"], result["messages"])

        assert result["react_agent_result"]["final_message"] == ""
        assert [m.id for m in thread] == ["h1"]

    async def test_a_declaration_inside_the_reasoning_still_reaches_its_readers(self) -> None:
        draft = f"<thought>I tried two sources.\n{DECLARATION}</thought>\n{FINDINGS}"

        result = await react_nodes.react_finalize_node(
            _finalize_state(AIMessage(draft, id="final")), {}
        )

        final = result["react_agent_result"]["final_message"]
        assert "<thought>" not in final
        assert declared_unresolved(AIMessage(final)) == (FACT,)

    async def test_a_clean_answer_writes_nothing_to_the_thread(self) -> None:
        result = await react_nodes.react_finalize_node(
            _finalize_state(AIMessage(FINDINGS, id="final")), {}
        )

        assert not result.get("messages")


class TestTheRecoveryPass:
    async def test_the_draft_it_shows_again_carries_no_reasoning(self) -> None:
        """The pass shows its draft to every later call of the turn as an assistant
        message: the same shape the refusal came from."""
        draft = AIMessage(
            f"<thought>I tried two sources.</thought>\n{FINDINGS}\n{DECLARATION}", id="d1"
        )
        state = {"messages": [HumanMessage("q", id="h1"), draft], "react_recovery_passes": []}

        update = await react_recovery_node(state, {})  # type: ignore[arg-type]

        record = update["react_recovery_passes"][-1]
        assert record["unresolved"] == [FACT]
        shown = [
            m for item in recovery_shown(update["react_recovery_passes"]) for m in item.messages
        ]
        assert _reasoning_free(shown)

    def test_a_pass_ending_on_reasoning_alone_hands_the_draft_back(self) -> None:
        """Reasoning is no answer: the complete draft the turn already had is not
        traded for it (ADR-310's hand-back)."""
        passes = [{"anchor_id": "h1", "draft": f"{FINDINGS}\n{DECLARATION}", "unresolved": [FACT]}]
        state = {"messages": [HumanMessage("q", id="h1")], "react_recovery_passes": passes}

        report = recovery_report(state, AIMessage(REASONING, id="f1"), cut=False)  # type: ignore[arg-type]

        assert report["final_message"] == passes[-1]["draft"]


class TestTheDraftHandOff:
    """A message of drafts alone ends the loop without its finalize node: the turn goes
    to the confirmation, then to the response (ADR-288 amendment 2026-12-12: the hand-off
    is the segment's, once the message has nothing else to run)."""

    def _state(self) -> dict[str, Any]:
        request = AIMessage(
            "<thought>I will draft the email.</thought>", id="a1", tool_calls=[CALL]
        )
        return {"messages": [HumanMessage("q", id="h1"), request], "react_iteration": 3}

    async def test_the_loop_leaves_its_reasoning_behind_after_the_calls_result(self) -> None:
        tool = ToolMessage("draft ready", tool_call_id="c1", id="t1")
        state = self._state()
        update = {"messages": [tool], **queued_drafts(state, "c1", [{"draft_type": "email"}])}

        handed_off = await react_nodes._hand_off(state, update)

        assert handed_off["messages"][0] is tool
        replaced = handed_off["messages"][1]
        assert isinstance(replaced, AIMessage) and replaced.id == "a1" and replaced.content == ""
        assert [c["id"] for c in replaced.tool_calls] == ["c1"]

    def test_a_call_with_no_draft_leaves_the_booked_messages_alone(self) -> None:
        tool = ToolMessage("result", tool_call_id="c1", id="t1")

        update = _draft_update(CALL, Executed(message=tool), self._state())  # type: ignore[arg-type]

        assert "messages" not in update


def test_the_prompt_asks_for_the_tag_the_code_removes() -> None:
    """The tag is named twice — in the prompt, in the code — and held equal here: in
    the instruction, in its example and in the output rule."""
    asked = render_scratchpad("react_agent_prompt", written=True)

    assert f"<{SCRATCHPAD_TAG}>" in asked.rule
    assert asked.example.startswith(f"<{SCRATCHPAD_TAG}>\n")
    assert f"</{SCRATCHPAD_TAG}>" in asked.example
    assert f"<{SCRATCHPAD_TAG}>...</{SCRATCHPAD_TAG}>" in asked.output
