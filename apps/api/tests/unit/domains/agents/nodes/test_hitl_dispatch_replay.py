"""Replay-safety tests for the draft-critique HITL loop (F24, 2026-07).

LangGraph re-executes the whole node on every resume: past ``interrupt()``
calls return their cached decisions, but everything else re-runs live. The
historical in-node while-loop therefore RE-RAN every past
``modifier.modify()`` LLM call on each resume — the confirmed draft could
differ from the one the user validated on screen.

These tests drive the REAL ``hitl_dispatch_node`` + ``route_from_hitl_dispatch``
inside a compiled mini-graph with an in-memory checkpointer, simulating true
interrupt/resume sequences, and assert the core invariant:

    the executed content is EXACTLY the content the user last saw,
    and each modification LLM call runs EXACTLY once.
"""

from __future__ import annotations

from typing import Any
from unittest.mock import AsyncMock, patch

import pytest
from langchain_core.runnables import RunnableConfig
from langgraph.checkpoint.memory import InMemorySaver
from langgraph.graph import END, START, StateGraph
from langgraph.types import Command

from src.core.config import settings
from src.core.i18n_drafts import get_draft_preview_labels
from src.core.i18n_hitl import HitlMessages
from src.domains.agents.browser import takeover
from src.domains.agents.constants import NODE_DRAFT_CRITIQUE
from src.domains.agents.models import MessagesState
from src.domains.agents.nodes.hitl_dispatch_node import hitl_dispatch_node
from src.domains.agents.nodes.routing import route_from_hitl_dispatch
from src.domains.agents.orchestration.parallel_executor import PendingDraftInfo


class _SpyModifier:
    """Deterministic draft-modifier spy: counts calls, returns v1, v2, ..."""

    def __init__(self) -> None:
        self.calls: list[str] = []
        self.configs: list[RunnableConfig | None] = []

    async def modify(
        self,
        original_draft: dict[str, Any],
        instructions: str,
        draft_type: str,
        user_language: str,
        run_id: str,
        contact_context: Any = None,
        sender_name: str | None = None,
        config: RunnableConfig | None = None,
        destinations: Any = (),
    ) -> dict[str, Any]:
        self.calls.append(instructions)
        self.configs.append(config)
        return {**original_draft, "summary": f"modified-v{len(self.calls)}"}


def _make_draft(draft_type: str = "event") -> PendingDraftInfo:
    return PendingDraftInfo(
        draft_id="draft-1",
        draft_type=draft_type,
        draft_content={"summary": "original", "start_datetime": "2026-07-03T10:00:00+02:00"},
        draft_summary="",
        registry_ids=[],  # empty → _build_contact_context is a no-op (no DB)
        tool_name="create_event_tool",
        step_id="step_0",
    )


def _build_graph() -> Any:
    graph = StateGraph(MessagesState)
    graph.add_node(NODE_DRAFT_CRITIQUE, hitl_dispatch_node)
    graph.add_node("initiative", lambda state: {})  # terminal stub
    graph.add_edge(START, NODE_DRAFT_CRITIQUE)
    graph.add_conditional_edges(
        NODE_DRAFT_CRITIQUE,
        route_from_hitl_dispatch,
        {NODE_DRAFT_CRITIQUE: NODE_DRAFT_CRITIQUE, "initiative": "initiative"},
    )
    graph.add_edge("initiative", END)
    return graph.compile(checkpointer=InMemorySaver())


def _initial_input(draft: PendingDraftInfo) -> dict[str, Any]:
    return {
        "messages": [],
        "pending_draft_critique": draft.model_dump(),
        "pending_drafts_queue": [],
        "user_language": "fr",
    }


def _interrupt_payload(result: dict[str, Any]) -> dict[str, Any]:
    interrupts = result.get("__interrupt__")
    assert interrupts, f"expected an interrupt, got keys={list(result.keys())}"
    return interrupts[0].value


@pytest.mark.unit
@pytest.mark.asyncio
class TestDraftCritiqueReplaySafety:
    """The executed draft is the one the user saw; modify() runs once per edit."""

    async def test_edit_then_confirm_runs_modify_exactly_once(self) -> None:
        spy = _SpyModifier()
        graph = _build_graph()
        config = {"configurable": {"thread_id": "t-edit-confirm"}}

        with patch(
            "src.domains.agents.services.hitl.draft_modifier.get_draft_modification_service",
            return_value=spy,
        ):
            # 1. Initial presentation → interrupt
            result = await graph.ainvoke(_initial_input(_make_draft()), config)
            payload = _interrupt_payload(result)
            assert payload["action_requests"][0]["draft_content"]["summary"] == "original"

            # 2. User asks for a modification → modify() runs, draft persisted,
            #    self-loop presents the MODIFIED draft in a new interrupt
            result = await graph.ainvoke(
                Command(resume={"action": "edit", "modification_instructions": "change title"}),
                config,
            )
            payload = _interrupt_payload(result)
            assert payload["action_requests"][0]["draft_content"]["summary"] == "modified-v1"
            assert spy.calls == ["change title"]

            # 3. User confirms → THE INVARIANT: executed content == displayed content,
            #    and the resume did NOT re-run the past modification
            result = await graph.ainvoke(Command(resume={"action": "confirm"}), config)

        action_result = result["draft_action_result"]
        assert action_result["action"] == "confirm"
        assert action_result["draft_content"]["summary"] == "modified-v1"
        assert spy.calls == ["change title"], "modify() must run exactly once per edit"
        assert result["pending_draft_critique"] is None
        assert result["draft_edit_iteration"] == 0  # loop state reset

    async def test_an_edit_is_billed_to_the_turn(self) -> None:
        """The modifier runs under the turn's config — its tracker bills the call
        (ADR-272); a fresh config replaced the turn's callbacks and lost the spend."""
        spy = _SpyModifier()
        graph = _build_graph()
        config = {"configurable": {"thread_id": "t-billed"}}

        with patch(
            "src.domains.agents.services.hitl.draft_modifier.get_draft_modification_service",
            return_value=spy,
        ):
            await graph.ainvoke(_initial_input(_make_draft()), config)
            await graph.ainvoke(
                Command(resume={"action": "edit", "modification_instructions": "shorter"}),
                config,
            )

        received = spy.configs[0]
        assert received is not None
        assert received["configurable"]["thread_id"] == "t-billed"

    async def test_two_edits_then_confirm(self) -> None:
        spy = _SpyModifier()
        graph = _build_graph()
        config = {"configurable": {"thread_id": "t-two-edits"}}

        with patch(
            "src.domains.agents.services.hitl.draft_modifier.get_draft_modification_service",
            return_value=spy,
        ):
            await graph.ainvoke(_initial_input(_make_draft()), config)
            await graph.ainvoke(
                Command(resume={"action": "edit", "modification_instructions": "first"}), config
            )
            result = await graph.ainvoke(
                Command(resume={"action": "edit", "modification_instructions": "second"}), config
            )
            payload = _interrupt_payload(result)
            assert payload["action_requests"][0]["draft_content"]["summary"] == "modified-v2"

            result = await graph.ainvoke(Command(resume={"action": "confirm"}), config)

        assert result["draft_action_result"]["draft_content"]["summary"] == "modified-v2"
        assert spy.calls == ["first", "second"], "one modify() per edit — never replayed"

    async def test_clarify_question_surfaces_on_next_payload(self) -> None:
        graph = _build_graph()
        config = {"configurable": {"thread_id": "t-clarify"}}

        result = await graph.ainvoke(_initial_input(_make_draft()), config)
        assert "clarification_question" not in _interrupt_payload(result)["action_requests"][0]

        result = await graph.ainvoke(
            Command(resume={"action": "clarify", "clarification_question": "Quel titre ?"}),
            config,
        )
        payload = _interrupt_payload(result)
        assert payload["action_requests"][0]["clarification_question"] == "Quel titre ?"

        # The question is consumed after being shown: a subsequent edit-less
        # self-loop clears it
        result = await graph.ainvoke(
            Command(resume={"action": "edit", "modification_instructions": ""}), config
        )
        payload = _interrupt_payload(result)
        assert "clarification_question" not in payload["action_requests"][0]

    async def test_cancel_is_terminal_and_resets_loop_state(self) -> None:
        graph = _build_graph()
        config = {"configurable": {"thread_id": "t-cancel"}}

        await graph.ainvoke(_initial_input(_make_draft()), config)
        result = await graph.ainvoke(
            Command(resume={"action": "cancel", "reason": "changed my mind"}), config
        )

        assert result["draft_action_result"]["action"] == "cancel"
        assert result["pending_draft_critique"] is None
        assert result["draft_edit_iteration"] == 0

    async def test_replan_changes_type_and_self_loops(self) -> None:
        graph = _build_graph()
        config = {"configurable": {"thread_id": "t-replan"}}

        await graph.ainvoke(_initial_input(_make_draft(draft_type="event_update")), config)
        result = await graph.ainvoke(Command(resume={"action": "replan"}), config)

        payload = _interrupt_payload(result)
        assert payload["action_requests"][0]["draft_type"] == "event_delete"

        result = await graph.ainvoke(Command(resume={"action": "confirm"}), config)
        assert result["draft_action_result"]["draft_type"] == "event_delete"

    async def test_max_iterations_safety_cancel(self) -> None:
        graph = _build_graph()
        config = {"configurable": {"thread_id": "t-max"}}

        # Seed the loop counter at the limit (read from settings — never hardcoded)
        state = _initial_input(_make_draft())
        state["draft_edit_iteration"] = settings.api_max_items_per_request

        result = await graph.ainvoke(state, config)

        assert result["draft_action_result"]["action"] == "cancel"
        assert "Maximum modification iterations" in result["draft_action_result"]["reason"]
        assert result["pending_draft_critique"] is None


@pytest.mark.unit
@pytest.mark.asyncio
class TestAnEditNothingOfTheDraftCanTake:
    """Most draft types show what stands elsewhere — a page's own form, a script's hosts, a
    record about to be deleted: an edit asked of them is ANSWERED, never run. It used to
    spend a model call that changed nothing and show the same card again without a word."""

    @pytest.mark.parametrize(
        ("draft_type", "instructions"),
        [
            ("browser_commitment", "another one"),
            ("browser_takeover", "another one"),
            ("tool_call", "another one"),
            # Asked with no words at all, the card still says why it does not change.
            ("browser_commitment", ""),
        ],
    )
    async def test_it_is_answered_without_a_model_and_the_card_comes_back_as_it_was(
        self, draft_type: str, instructions: str
    ) -> None:
        spy = _SpyModifier()
        graph = _build_graph()
        config = {"configurable": {"thread_id": f"t-not-editable-{draft_type}-{len(instructions)}"}}
        draft = _make_draft(draft_type=draft_type)

        with (
            patch(
                "src.domains.agents.services.hitl.draft_modifier.get_draft_modification_service",
                return_value=spy,
            ),
            # A handed page is confirmed by the live view alone: it was given back here.
            patch.object(takeover, "given_back", AsyncMock(return_value=True)),
        ):
            await graph.ainvoke(_initial_input(draft), config)
            result = await graph.ainvoke(
                Command(resume={"action": "edit", "modification_instructions": instructions}),
                config,
            )
            request = _interrupt_payload(result)["action_requests"][0]
            assert spy.calls == [], "no model is asked to change what cannot be changed"
            assert request["draft_content"] == draft.draft_content
            assert request["clarification_question"] == HitlMessages.get_draft_not_editable("fr")

            # The card still takes its own answers, and what runs is what was shown.
            result = await graph.ainvoke(Command(resume={"action": "confirm"}), config)

        assert result["draft_action_result"]["action"] == "confirm"
        assert result["draft_action_result"]["draft_content"] == draft.draft_content
        assert spy.calls == []

    async def test_asked_again_and_again_it_ends_on_the_loop_s_own_bound(self) -> None:
        """The answer re-presents the card: the edit loop's safety bound still closes it."""
        graph = _build_graph()
        config = {"configurable": {"thread_id": "t-not-editable-bound"}}
        state = _initial_input(_make_draft(draft_type="browser_commitment"))
        state["draft_edit_iteration"] = settings.api_max_items_per_request - 1

        await graph.ainvoke(state, config)
        result = await graph.ainvoke(
            Command(resume={"action": "edit", "modification_instructions": "again"}), config
        )

        assert result["draft_action_result"]["action"] == "cancel"
        assert result["pending_draft_critique"] is None


def _handed_page() -> PendingDraftInfo:
    """The card of a page the browsing task handed to the person (ADR-403)."""
    return PendingDraftInfo(
        draft_id="draft-takeover",
        draft_type="browser_takeover",
        draft_content={
            "takeover_id": "t-1",
            "site": "shop.example",
            "reason": "sign_in",
            "expires_at": "2999-01-01T00:00:00+00:00",
        },
        draft_summary="",
        registry_ids=[],
        tool_name="browser_task_tool",
        step_id="step_0",
    )


@pytest.mark.unit
@pytest.mark.asyncio
class TestAnAnswerThatIsThePersonsOwnAct:
    """A handed page is given back BY ACTING — through the live view, which the server sees.
    A « yes » typed or spoken beside the card proves nothing: resuming on it told a model the
    person had acted when they had not."""

    async def test_a_word_gives_no_page_back_and_the_card_stays_saying_how_it_is_answered(
        self,
    ) -> None:
        graph = _build_graph()
        config = {"configurable": {"thread_id": "t-own-act-word"}}
        draft = _handed_page()
        given_back = AsyncMock(return_value=False)

        with patch.object(takeover, "given_back", given_back):
            await graph.ainvoke(_initial_input(draft), config)
            result = await graph.ainvoke(Command(resume={"action": "confirm"}), config)

        request = _interrupt_payload(result)["action_requests"][0]
        assert request["draft_type"] == "browser_takeover"
        assert request["draft_content"] == draft.draft_content, "the same request still waits"
        still_waits = get_draft_preview_labels("fr")["browser_takeover_still_waits"]
        assert request["clarification_question"] == still_waits
        given_back.assert_awaited_once_with("t-1")

    async def test_given_back_through_the_live_view_the_answer_is_admitted(self) -> None:
        graph = _build_graph()
        config = {"configurable": {"thread_id": "t-own-act-done"}}

        with patch.object(takeover, "given_back", AsyncMock(return_value=True)):
            await graph.ainvoke(_initial_input(_handed_page()), config)
            result = await graph.ainvoke(Command(resume={"action": "confirm"}), config)

        assert result["draft_action_result"]["action"] == "confirm"
        assert result["draft_action_result"]["draft_type"] == "browser_takeover"

    async def test_declining_needs_no_attestation(self) -> None:
        graph = _build_graph()
        config = {"configurable": {"thread_id": "t-own-act-declined"}}
        given_back = AsyncMock(return_value=False)

        with patch.object(takeover, "given_back", given_back):
            await graph.ainvoke(_initial_input(_handed_page()), config)
            result = await graph.ainvoke(Command(resume={"action": "cancel"}), config)

        assert result["draft_action_result"]["action"] == "cancel"
        given_back.assert_not_awaited()

    async def test_an_act_of_lia_s_is_confirmed_by_a_word_as_before(self) -> None:
        """Agreeing to what LIA would do is the person's to say: nothing is attested."""
        graph = _build_graph()
        config = {"configurable": {"thread_id": "t-lia-act-word"}}
        given_back = AsyncMock(side_effect=AssertionError("no attestation is asked"))

        with patch.object(takeover, "given_back", given_back):
            await graph.ainvoke(_initial_input(_make_draft()), config)
            result = await graph.ainvoke(Command(resume={"action": "confirm"}), config)

        assert result["draft_action_result"]["action"] == "confirm"
