"""One ReAct call may hand up several confirmations; each is asked in turn (spec D5).

An MCP App server keeps its task tool in ReAct (spec D8), and its sub-loop can
queue several confirmations in one task. The loop used to read ONE draft off a
call: the others were lost. The first is now presented and the rest queued —
the existing one-at-a-time sequence of ADR-288, never grouped.
"""

from __future__ import annotations

from typing import Any

import pytest
from langchain_core.messages import ToolMessage
from langchain_core.messages.tool import ToolCall

from src.domains.agents.nodes.react_call_execution import Executed, _draft_update
from src.domains.agents.nodes.react_drafts import extract_drafts
from src.domains.agents.tools.output import UnifiedToolOutput

pytestmark = [pytest.mark.unit]


def _pending(draft_id: str) -> dict[str, Any]:
    return {
        "draft_id": draft_id,
        "draft_type": "tool_call",
        "draft_content": {"tool_name": "mcp_user_abcd1234_delete_note", "tool_args": {}},
        "draft_summary": "Confirm the deletion",
        "registry_ids": [draft_id],
        "tool_name": "mcp_user_abcd1234_delete_note",
        "step_id": None,
    }


_CALL: ToolCall = {
    "name": "mcp_user_abcd1234_task",
    "id": "c1",
    "args": {"task": "Order"},
    "type": "tool_call",
}


def _answer() -> ToolMessage:
    return ToolMessage(content="done", tool_call_id="c1", name="mcp_user_abcd1234_task")


class TestEveryConfirmationOfACallIsAsked:
    def test_extract_drafts_reads_every_draft_of_one_call(self) -> None:
        output = UnifiedToolOutput.data_success(
            message="Archived two notes.",
            metadata={
                "requires_confirmation": True,
                "pending_drafts": [_pending("d1"), _pending("d2")],
            },
        )

        assert [d["draft_id"] for d in extract_drafts(output, "mcp_user_abcd1234_task")] == [
            "d1",
            "d2",
        ]

    def test_react_queues_all_but_the_first(self) -> None:
        update = _draft_update(
            _CALL,
            Executed(_answer(), drafts=[_pending("d1"), _pending("d2")]),
            {"react_iteration": 3},  # type: ignore[typeddict-item]
        )

        assert update["pending_draft_critique"] == _pending("d1")
        assert update["pending_drafts_queue"] == [_pending("d2")]
        assert update["pending_drafts_grouped"] is False, "never a lot: asked one at a time"
        assert update["react_message_handoff"] == {
            "drafted": ["c1"],
            "calls": [],
            "resumed": False,
            "report": {},
            "tells": False,
        }
        # The message's other calls may still run (ADR-288 amendment 2026-12-12): the
        # hand-off, and the loop's result with it, is the segment's (``handoff_closing``).
        assert "react_agent_result" not in update

    def test_a_call_without_a_draft_leaves_the_drafts_of_its_message_as_they_are(self) -> None:
        update = _draft_update(_CALL, Executed(_answer()), {})  # type: ignore[typeddict-item]

        assert update == {}, "no draft key, no journey: a read beside a draft never clears it"


class TestACallThatGoesOnKeepsTheLoopOpen:
    """ADR-059 (k): its acts are steps of a journey, asked while the loop waits."""

    def test_the_state_keeps_the_call_and_its_record_and_the_card_gets_neither(self) -> None:
        record = {"arguments": {"task": "Order"}, "rounds": [{"report": "Cart.", "acts": []}]}
        asked = {**_pending("d1"), "draft_type": "browser_commitment", "call_report": record}

        update = _draft_update(
            _CALL,
            Executed(_answer(), drafts=[asked]),
            {"react_iteration": 3},  # type: ignore[typeddict-item]
        )

        assert update["react_asking_call"] == {
            "call": {"id": "c1", "name": "mcp_user_abcd1234_task", "args": {"task": "Order"}},
            "record": record,
        }
        assert "call_report" not in update["pending_draft_critique"]
        assert update["pending_draft_critique"]["draft_id"] == "d1"
        assert "react_agent_result" not in update, "the loop is not over: it goes on once answered"
        assert "messages" not in update, "its books stay open: no call is closed as abandoned"
