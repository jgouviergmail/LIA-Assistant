"""The person's grants answer a draft before its card, never over their answer (ADR-418).

Driven through the REAL ``hitl_dispatch_node`` on a compiled graph with a checkpointer, so
the assertions are about what LangGraph sees — an interrupt or none, and what a RESUME
replays. The grants themselves are doubled (``standing_approval``): what they hold is
proven on PostgreSQL in ``tests/integration/domains/agents/``.
"""

from __future__ import annotations

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from typing import Any, ClassVar
from unittest.mock import AsyncMock, patch
from uuid import uuid4

import pytest
from langgraph.checkpoint.memory import InMemorySaver
from langgraph.graph import END, START, StateGraph
from langgraph.types import Command
from sqlalchemy.exc import SQLAlchemyError

from src.core.access_levels import AccessLevel
from src.core.config import settings
from src.domains.agents.api.access_scope import ExternalAccessContext, external_access_ctx
from src.domains.agents.authority import standing
from src.domains.agents.authority.acts import Act
from src.domains.agents.authority.message_waiver import MessageWaiver
from src.domains.agents.authority.standing import StandingApproval
from src.domains.agents.constants import NODE_DRAFT_CRITIQUE
from src.domains.agents.context.runtime_context import LiaRuntimeContext
from src.domains.agents.effects.draft_approval import (
    EXTERNAL_KEY_AUTHORIZATION_KIND,
    MESSAGE_WAIVER_KIND,
    STANDING_AUTHORIZATION_KIND,
)
from src.domains.agents.models import MessagesState
from src.domains.agents.nodes import draft_standing
from src.domains.agents.nodes.hitl_dispatch_node import hitl_dispatch_node
from src.domains.agents.nodes.routing import route_from_hitl_dispatch
from tests.helpers.runtime_context import make_runtime_context

pytestmark = [pytest.mark.unit, pytest.mark.asyncio]

MAIL = {"to": "alice@example.com", "subject": "Hello", "body": "Hi"}


def _draft(draft_id: str = "draft-1", **overrides: Any) -> dict[str, Any]:
    return {
        "draft_id": draft_id,
        "draft_type": "email",
        "draft_content": dict(MAIL),
        "draft_summary": "",
        "registry_ids": [],
        "tool_name": "send_email_tool",
        "step_id": None,
        **overrides,
    }


def _graph() -> Any:
    graph = StateGraph(MessagesState, context_schema=LiaRuntimeContext)
    graph.add_node(NODE_DRAFT_CRITIQUE, hitl_dispatch_node)
    graph.add_node("initiative", lambda state: {})
    graph.add_edge(START, NODE_DRAFT_CRITIQUE)
    graph.add_conditional_edges(
        NODE_DRAFT_CRITIQUE,
        route_from_hitl_dispatch,
        {NODE_DRAFT_CRITIQUE: NODE_DRAFT_CRITIQUE, "initiative": "initiative"},
    )
    graph.add_edge("initiative", END)
    return graph.compile(checkpointer=InMemorySaver())


def _input(draft: dict[str, Any], **state: Any) -> dict[str, Any]:
    return {
        "messages": [],
        "pending_draft_critique": draft,
        "pending_drafts_queue": [],
        "user_language": "fr",
        **state,
    }


_CONFIG = {"configurable": {"thread_id": "t-standing"}}


async def _run(
    graph: Any, payload: Any, *, routine: bool = False, **context_fields: Any
) -> dict[str, Any]:
    """Run the graph in a conversation, or in a routine: a turn nobody can answer."""
    context = make_runtime_context(is_automated_source=routine, **context_fields)
    result: dict[str, Any] = await graph.ainvoke(payload, _CONFIG, context=context)
    return result


def _grants(approval: StandingApproval | None) -> AsyncMock:
    return AsyncMock(return_value=approval)


class TestAGrantAnswersTheCard:
    async def test_a_full_key_answers_the_card_filed_under_the_key(self) -> None:
        approval = StandingApproval(Act.MAIL, kind=EXTERNAL_KEY_AUTHORIZATION_KIND)
        with patch.object(draft_standing, "standing_approval", _grants(approval)):
            result = await _run(_graph(), _input(_draft()))

        assert "__interrupt__" not in result
        decided = result["draft_action_result"]
        assert (decided["action"], decided["approval_kind"]) == (
            "confirm",
            EXTERNAL_KEY_AUTHORIZATION_KIND,
        )

    async def test_a_full_key_answers_a_sign_in_with_a_kept_login_on_the_card_path(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """The owner's decision of 2026-12-11, read for real: a device's turn is attended (the
        browser tool reads no grant there), so its sign-in reaches this node, where the turn's
        Complete key answers it before any grant is read."""
        monkeypatch.setattr(settings, "act_authorizations_enabled", True)
        sign_in = _draft(
            draft_type="browser_sign_in",
            draft_content={
                "site": "example.org",
                "identifier": "me@example.org",
                "login_id": str(uuid4()),
                "authenticator": False,
            },
            tool_name="browser_task_tool",
        )
        token = external_access_ctx.set(
            ExternalAccessContext(
                grant_id=uuid4(), kind="personal_key", level=AccessLevel.FULL, concise=False
            )
        )
        try:
            with patch.object(
                standing, "ActAuthorizationRepository", side_effect=AssertionError("no grant read")
            ):
                result = await _run(_graph(), _input(sign_in))
        finally:
            external_access_ctx.reset(token)

        assert "__interrupt__" not in result
        decided = result["draft_action_result"]
        assert (decided["action"], decided["approval_kind"]) == (
            "confirm",
            EXTERNAL_KEY_AUTHORIZATION_KIND,
        )
        assert decided["draft_type"] == "browser_sign_in"

    async def test_a_granted_draft_runs_without_its_card_filed_under_the_grant(self) -> None:
        with patch.object(draft_standing, "standing_approval", _grants(StandingApproval(Act.MAIL))):
            result = await _run(_graph(), _input(_draft()))

        assert "__interrupt__" not in result
        decided = result["draft_action_result"]
        assert decided["action"] == "confirm"
        assert decided["approval_kind"] == STANDING_AUTHORIZATION_KIND
        assert decided["draft_id"] == "draft-1"
        assert decided["draft_content"] == MAIL
        assert result["pending_draft_critique"] is None

    async def test_an_ungranted_draft_shows_its_card(self) -> None:
        grants = _grants(None)
        with patch.object(draft_standing, "standing_approval", grants):
            result = await _run(_graph(), _input(_draft()))

        assert result["__interrupt__"][0].value["action_requests"][0]["draft_id"] == "draft-1"
        assert grants.await_count == 1

    async def test_a_grant_typed_while_the_card_waits_never_overrides_the_answer(self) -> None:
        """The resume replays the card's execution, which never reads a grant."""
        graph = _graph()
        grants = _grants(None)
        with patch.object(draft_standing, "standing_approval", grants):
            asked = await _run(graph, _input(_draft()))
        assert asked["__interrupt__"]

        typed_meanwhile = _grants(StandingApproval(Act.MAIL))
        with patch.object(draft_standing, "standing_approval", typed_meanwhile):
            answered = await _run(
                graph, Command(resume={"action": "cancel", "draft_id": "draft-1"})
            )

        assert answered["draft_action_result"]["action"] == "cancel"
        assert "approval_kind" not in answered["draft_action_result"]
        typed_meanwhile.assert_not_awaited()

    async def test_in_a_sequence_the_granted_draft_is_banked_and_the_next_shown(self) -> None:
        second = _draft("draft-2", draft_content={**MAIL, "to": "bob@example.com"})

        async def only_alice(user_id: Any, draft_type: str, content: Any) -> Any:
            return StandingApproval(Act.MAIL) if content["to"] == MAIL["to"] else None

        with patch.object(draft_standing, "standing_approval", AsyncMock(side_effect=only_alice)):
            result = await _run(_graph(), _input(_draft(), pending_drafts_queue=[second]))

        assert result["__interrupt__"][0].value["action_requests"][0]["draft_id"] == "draft-2"
        [banked] = result["confirmed_drafts"]
        assert (banked["draft_id"], banked["approval_kind"]) == (
            "draft-1",
            STANDING_AUTHORIZATION_KIND,
        )


class TestWhatGrantsNeverAnswer:
    async def test_a_draft_that_always_asks_never_reads_the_grants(self) -> None:
        grants = _grants(StandingApproval(Act.MAIL))
        deletion = _draft(draft_type="email_delete", draft_content={"subject": "x"})
        with patch.object(draft_standing, "standing_approval", grants):
            result = await _run(_graph(), _input(deletion))

        assert result["__interrupt__"]
        grants.assert_not_awaited()

    @pytest.mark.parametrize(
        "state",
        [
            {"draft_edit_iteration": 1},
            {"draft_clarification_question": "Which address?"},
            {"pending_drafts_grouped": True, "pending_drafts_queue": [_draft("draft-2")]},
        ],
    )
    async def test_a_draft_already_under_review_keeps_its_card(self, state: dict[str, Any]) -> None:
        grants = _grants(StandingApproval(Act.MAIL))
        with patch.object(draft_standing, "standing_approval", grants):
            result = await _run(_graph(), _input(_draft(), **state))

        assert result["__interrupt__"]
        grants.assert_not_awaited()


class TestARoutineDraftTheGateStamped:
    """In a routine, the gate read the grants when the tool built the draft (C1-c)."""

    async def test_it_is_confirmed_from_the_stamp_without_reading_again(self) -> None:
        grants = _grants(None)
        with patch.object(draft_standing, "standing_approval", grants):
            result = await _run(_graph(), _input(_draft(standing_approval="mail")), routine=True)

        assert "__interrupt__" not in result
        decided = result["draft_action_result"]
        assert (decided["action"], decided["approval_kind"]) == (
            "confirm",
            STANDING_AUTHORIZATION_KIND,
        )
        grants.assert_not_awaited()

    async def test_each_draft_of_a_lot_is_confirmed_in_turn_never_the_lot_whole(self) -> None:
        second = _draft("draft-2", standing_approval="mail")
        state = {"pending_drafts_grouped": True, "pending_drafts_queue": [second]}

        result = await _run(
            _graph(), _input(_draft(standing_approval="mail"), **state), routine=True
        )

        assert "__interrupt__" not in result
        batch = result["draft_action_result"]["batch"]
        assert [(entry["draft_id"], entry["approval_kind"]) for entry in batch] == [
            ("draft-1", STANDING_AUTHORIZATION_KIND),
            ("draft-2", STANDING_AUTHORIZATION_KIND),
        ]

    async def test_in_a_conversation_a_stamp_is_no_authority(self) -> None:
        """Only the gate stamps, and only where nobody can answer: elsewhere it is read."""
        grants = _grants(None)
        with patch.object(draft_standing, "standing_approval", grants):
            result = await _run(_graph(), _input(_draft(standing_approval="mail")))

        assert result["__interrupt__"]
        assert grants.await_count == 1

    async def test_a_stamp_naming_no_act_is_read_as_no_stamp(self) -> None:
        grants = _grants(None)
        with patch.object(draft_standing, "standing_approval", grants):
            result = await _run(_graph(), _input(_draft(standing_approval="pay")), routine=True)

        assert result["__interrupt__"]
        assert grants.await_count == 1


WORDS = "Email alice@example.com that I am late, no need to confirm."


class _KeptWords:
    """The waivers' repository, in memory; ``fail`` makes keeping the words fail."""

    fail = False
    kept: ClassVar[list[tuple[Any, ...]]] = []

    def __init__(self, db: Any) -> None:
        pass

    async def record(self, *args: Any) -> None:
        if self.fail:
            raise SQLAlchemyError("down")
        self.kept.append(args)


@asynccontextmanager
async def _session() -> AsyncIterator[object]:
    yield object()


class TestThePersonsOwnWordsMayAnswerTheCard:
    """C4: no grant covers the draft, the person's own message dispenses it (ADR-418)."""

    async def _run_waiver(
        self,
        waiver: MessageWaiver | None,
        *,
        fail: bool = False,
        routine: bool = False,
        **context_fields: Any,
    ) -> tuple[dict[str, Any], AsyncMock]:
        read = AsyncMock(return_value=waiver)
        _KeptWords.kept = []
        _KeptWords.fail = fail
        payload = _input(_draft())
        context_fields.setdefault("user_message", WORDS)
        with (
            patch.object(draft_standing, "standing_approval", _grants(None)),
            patch.object(draft_standing, "message_waiver", read),
            patch.object(draft_standing, "ActMessageWaiverRepository", _KeptWords),
            patch.object(draft_standing, "get_db_context", _session),
        ):
            result = await _run(_graph(), payload, routine=routine, **context_fields)
        return result, read

    async def test_the_words_answer_the_card_and_are_kept_for_the_register(self) -> None:
        result, read = await self._run_waiver(MessageWaiver(Act.MAIL, "no need to confirm"))

        assert "__interrupt__" not in result
        decided = result["draft_action_result"]
        assert (decided["action"], decided["approval_kind"]) == ("confirm", MESSAGE_WAIVER_KIND)
        assert read.await_args.args[0] == WORDS
        [(_account, draft_id, act, passage)] = _KeptWords.kept
        assert (draft_id, act, passage) == ("draft-1", Act.MAIL, "no need to confirm")

    async def test_no_waiver_shows_the_card(self) -> None:
        result, read = await self._run_waiver(None)

        assert result["__interrupt__"]
        read.assert_awaited_once()

    async def test_words_that_cannot_be_kept_leave_the_card_to_ask(self) -> None:
        result, _read = await self._run_waiver(
            MessageWaiver(Act.MAIL, "no need to confirm"), fail=True
        )

        assert result["__interrupt__"]

    async def test_switched_off_the_message_is_not_read(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.setattr(settings, "act_message_waiver_enabled", False)

        result, read = await self._run_waiver(MessageWaiver(Act.MAIL, "no need to confirm"))

        assert result["__interrupt__"]
        read.assert_not_awaited()

    async def test_in_a_routine_no_message_is_read(self) -> None:
        result, read = await self._run_waiver(
            MessageWaiver(Act.MAIL, "no need to confirm"), routine=True
        )

        assert result["__interrupt__"]
        read.assert_not_awaited()

    async def test_words_a_device_sent_with_a_key_are_never_read(self) -> None:
        """A key's turn dispenses only through its level (spec D1, ADR-420): a Standard key
        confirms every act in the app, whatever its words name."""
        token = external_access_ctx.set(
            ExternalAccessContext(
                grant_id=uuid4(), kind="personal_key", level=AccessLevel.STANDARD, concise=False
            )
        )
        try:
            result, read = await self._run_waiver(MessageWaiver(Act.MAIL, "no need to confirm"))
        finally:
            external_access_ctx.reset(token)

        assert result["__interrupt__"]
        read.assert_not_awaited()

    async def test_words_a_voice_model_wrote_for_the_person_are_never_read(self) -> None:
        result, read = await self._run_waiver(
            MessageWaiver(Act.MAIL, "no need to confirm"), relayed_by_voice=True
        )

        assert result["__interrupt__"]
        read.assert_not_awaited()

    async def test_on_a_resume_the_request_the_turn_began_with_is_read_too(self) -> None:
        _result, read = await self._run_waiver(None, user_message="yes", turn_request=WORDS)

        assert read.await_args.args[0] == f"yes\n\n{WORDS}"
