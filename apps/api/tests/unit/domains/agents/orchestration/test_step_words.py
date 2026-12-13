"""A step's words and its result are two facts (ADR-074 amendment 2026-12-12).

A tool's ``result`` is what its manifest declares it returns: an MCP tool's answer, the
calculator's value. The executor's projection wrote the tool's summary sentence there and
never let the tool's own ``result`` through, so every ``$steps.<id>.result…`` reference
into such a tool failed — measured on dev with a server's declared schema and with
Composio's answers, while the catalogue advertised exactly those paths.

The words stay where every reader of a step's words reads them: the answer's prompt, the
initiative's summary, a loop's aggregate, a resumed plan. Each test goes through the real
door: the executor's projection, the response's formatter, the loop's aggregation.
"""

from __future__ import annotations

from typing import Any

import pytest

from src.core.field_names import FIELD_RESULT, FIELD_STEP_WORDS
from src.core.tool_outcome import step_words
from src.domains.agents.constants import AgentResultStatus
from src.domains.agents.formatters.agent_results import format_agent_results_for_prompt
from src.domains.agents.orchestration.condition_evaluator import ReferenceResolver
from src.domains.agents.orchestration.for_each_aggregation import aggregate_for_each_results
from src.domains.agents.orchestration.step_results import project_tool_result
from src.domains.agents.tools.output import UnifiedToolOutput

pytestmark = [pytest.mark.unit]

SUMMARY = "[MCP] Tool 'get_repository' on 'Code host': result received"
ANSWER = {"owner": {"login": "octo"}, "full_name": "octo/repository", "topics": ["a", "b"]}


def _mcp_output(answer: object, summary: str = SUMMARY) -> UnifiedToolOutput:
    """An MCP tool's output as the adapters build it: the summary, the decoded answer."""
    return UnifiedToolOutput.data_success(
        message=summary,
        structured_data={"result": answer, "mcps": [{"tool_name": "get_repository"}]},
        metadata={"mcp_result_projection": True},
    )


def _step(output: UnifiedToolOutput, step_id: str = "lookup") -> dict[str, Any]:
    """What the executor stores for a step: the projection's data."""
    data: dict[str, Any] = project_tool_result(
        output,
        tool_name="mcp_user_abcd1234_get_repository",
        step_id=step_id,
        turn_id=1,
        correlation_parent_id=None,
        manifest=None,
        data_share=1,
    ).result["data"]
    return data


def _answer_prompt(*steps: dict[str, Any]) -> str:
    """The step lines the response model reads for a plan whose steps stored these."""
    entry = {
        "status": AgentResultStatus.SUCCESS.value,
        "data": {"step_results": list(steps), "aggregated_results": list(steps)},
    }
    return format_agent_results_for_prompt({"1:plan_executor": entry}, current_turn_id=1)


class TestAToolsOwnResultIsItsResult:
    def test_the_step_keeps_the_answer_the_tool_published(self) -> None:
        step = _step(_mcp_output(ANSWER))

        assert step[FIELD_RESULT] == ANSWER

    def test_a_reference_into_the_answer_resolves(self) -> None:
        steps = {"lookup": _step(_mcp_output(ANSWER))}
        resolver = ReferenceResolver()

        assert resolver.resolve("$steps.lookup.result.owner.login", steps) == "octo"
        assert resolver.resolve("$steps.lookup.result.topics[1]", steps) == "b"

    def test_the_words_are_kept_beside_the_answer(self) -> None:
        step = _step(_mcp_output(ANSWER))

        assert step[FIELD_STEP_WORDS] == SUMMARY
        assert step_words(step) == SUMMARY

    def test_a_tool_without_a_result_of_its_own_is_untouched(self) -> None:
        output = UnifiedToolOutput.data_success(
            message="2 events found", structured_data={"total": 2}
        )

        step = _step(output)

        assert step[FIELD_RESULT] == "2 events found"
        assert FIELD_STEP_WORDS not in step
        assert step_words(step) == "2 events found"

    def test_a_value_result_is_the_value_and_its_sentence_the_words(self) -> None:
        """The calculator's shape: ``result`` declared as the value (its manifest)."""
        output = UnifiedToolOutput.data_success(
            message="2/3 = 0.6667 (approximate: rounded — say 'about')",
            structured_data={"result": "0.6667", "expression": "2/3", "approximate": True},
        )

        step = _step(output)

        assert step[FIELD_RESULT] == "0.6667"
        assert step_words(step) == "2/3 = 0.6667 (approximate: rounded — say 'about')"


class TestTheAnswerReadsTheSameWords:
    @pytest.mark.parametrize(
        "answer",
        [
            ANSWER,
            ["first line of a listing", "second line of a listing"],
            "x" * 5000,
        ],
        ids=["object", "list-of-strings", "long-text"],
    )
    def test_the_prompt_carries_the_summary_never_the_answer(self, answer: object) -> None:
        prompt = _answer_prompt(_step(_mcp_output(answer)))

        assert prompt == SUMMARY

    def test_the_calculators_instruction_still_reaches_the_answer(self) -> None:
        output = UnifiedToolOutput.data_success(
            message="2/3 = 0.6667 (approximate: rounded — say 'about')",
            structured_data={"result": "0.6667", "expression": "2/3", "approximate": True},
        )

        assert "say 'about'" in _answer_prompt(_step(output))

    @pytest.mark.parametrize("own_result", [False, True], ids=["words-in-result", "own-result"])
    def test_a_message_field_of_the_tools_data_is_never_read_as_its_words(
        self, own_result: bool
    ) -> None:
        """An answer may carry a ``message`` of its own: it stays data, never the words."""
        data: dict[str, object] = {"message": "a field of the server's answer"}
        if own_result:
            data["result"] = {"ok": True}
        output = UnifiedToolOutput.data_success(message=SUMMARY, structured_data=data)

        step = _step(output)

        assert step["message"] == "a field of the server's answer"
        assert _answer_prompt(step) == SUMMARY


class TestTheInitiativeReadsTheSameWords:
    def test_a_step_with_an_answer_of_its_own_is_summarised_by_its_words(self) -> None:
        from src.domains.agents.nodes.initiative_node import _format_execution_summary

        entry = {
            "status": AgentResultStatus.SUCCESS.value,
            "data": {"step_results": [_step(_mcp_output({"large": "x" * 5000}))]},
        }

        summary = _format_execution_summary({"1:plan_executor": entry}, current_turn_id=1)

        assert SUMMARY in summary
        assert "x" * 100 not in summary


class TestALoopKeepsOneOfEachPerItem:
    def test_each_item_keeps_its_words_and_its_answer(self) -> None:
        completed = {
            "step_2_item_0": _step(_mcp_output({"id": 1}, "first"), "step_2_item_0"),
            "step_2_item_1": _step(_mcp_output({"id": 2}, "second"), "step_2_item_1"),
        }

        aggregate_for_each_results(completed, "step_2", ["step_2_item_0", "step_2_item_1"])

        aggregate = completed["step_2"]
        assert aggregate[FIELD_STEP_WORDS] == ["first", "second"]
        assert aggregate[FIELD_RESULT] == [{"id": 1}, {"id": 2}]
        assert _answer_prompt(aggregate) == "first\nsecond"

    def test_a_loop_of_tools_without_their_own_result_is_untouched(self) -> None:
        completed = {
            "step_2_item_0": _step(
                UnifiedToolOutput.action_success(message="Reminder one set"), "step_2_item_0"
            ),
            "step_2_item_1": _step(
                UnifiedToolOutput.action_success(message="Reminder two set"), "step_2_item_1"
            ),
        }

        aggregate_for_each_results(completed, "step_2", ["step_2_item_0", "step_2_item_1"])

        assert completed["step_2"][FIELD_RESULT] == ["Reminder one set", "Reminder two set"]
        assert FIELD_STEP_WORDS not in completed["step_2"]
