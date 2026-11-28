"""« Suggest a reply » to a received SMS (spec 2026-11-18, § 5.9; ADR-372).

The words are proposed, never sent: they fill the answer field and only the person's click
sends. They come from the ONE writer the assistant's ``reply_sms_tool`` uses, handed the same
answer context, on the same slot. Handing SMS words to a model needs the person's SMS
assistant consent (ADR-357), asked before anything is opened: a refusal reads and files nothing.
The door's own contract (ceilings first, spend billed, a failure said) is proven in
``test_door.py``; here, what this assist hands it.
"""

from __future__ import annotations

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from datetime import UTC, datetime
from typing import Any
from unittest.mock import AsyncMock, MagicMock, patch
from uuid import uuid4

import pytest
from sqlalchemy.exc import OperationalError

from src.core.exceptions import AuthorizationError, BaseAPIException, ResourceNotFoundError
from src.domains.agents.context.runtime_context import LiaRuntimeContext
from src.domains.agents.emails import reply_drafting
from src.domains.agents.sms import writing
from src.domains.agents.sms.answer_context import AnswerContext
from src.domains.agents.sms.writing import ConversationLine
from src.domains.agents.tools import sms_send_tools
from src.domains.shared.consultation_surfaces import CONSULTATION_SURFACES
from src.domains.sms.read_authority import SMS_CONSENT_REQUIRED
from src.domains.sms.read_schemas import SmsView
from src.domains.tool_assists import sms as sms_assist
from src.domains.tool_assists.catalogue import ASSISTS, SECTION_SMS, AssistSpec, ToolAssist
from src.domains.tool_assists.door import AssistRun
from src.domains.tool_assists.sms import propose_sms_reply
from src.domains.workbench.errors import (
    ASSIST_CONSENT,
    ASSIST_EMPTY,
    ASSIST_FAILED,
    ASSIST_NOT_FOUND,
    ITEM_GONE,
)

pytestmark = pytest.mark.unit

OWNER = uuid4()
AT = datetime(2026, 11, 19, 8, 0, tzinfo=UTC)


def _sms(direction: str = "in", **fields: Any) -> SmsView:
    return SmsView(
        **{
            "id": uuid4(),
            "direction": direction,
            "sender": "+33612345678",
            "display_name": "Alice",
            "body": "Tu viens ce soir ?",
            "received_at": AT,
            "date_kind": "received",
            "origin": "iphone",
            **fields,
        }
    )


def _context(answered: SmsView | None = None) -> AnswerContext:
    answered = answered or _sms()
    return AnswerContext(
        answered=answered,
        thread=(ConversationLine(mine=False, at=answered.received_at, text=answered.body),),
    )


def _run() -> AssistRun:
    return AssistRun(
        user_id=OWNER,
        language="fr",
        config={"callbacks": []},
        slot=reply_drafting.LLM_TYPE,
        sections=(SECTION_SMS,),
    )


def _refusal(caught: pytest.ExceptionInfo[BaseAPIException]) -> object:
    detail = caught.value.detail
    return detail.get("code") if isinstance(detail, dict) else None


class _Gate:
    """The assist's collaborators, doubled: the consent gate, the context, the writer."""

    def __init__(self, monkeypatch: pytest.MonkeyPatch) -> None:
        self.consent = AsyncMock()
        self.context = AsyncMock(return_value=_context())
        self.writer = AsyncMock(return_value="Oui, vers 20 h !")

        @asynccontextmanager
        async def session() -> AsyncIterator[object]:
            yield object()

        monkeypatch.setattr(sms_assist, "get_db_context", session)
        monkeypatch.setattr(sms_assist, "require_read", self.consent)
        monkeypatch.setattr(sms_assist, "read_answer_context", self.context)
        monkeypatch.setattr(sms_assist, "draft_sms_body", self.writer)


@pytest.fixture
def gate(monkeypatch: pytest.MonkeyPatch) -> _Gate:
    return _Gate(monkeypatch)


def test_the_suggestion_is_written_on_the_assistant_s_slot_and_reads_the_sms() -> None:
    # The mail writing slot, the assistant's own (catalogue rule: no new slot, § 5.9).
    assert ASSISTS[ToolAssist.SMS_REPLY] == AssistSpec(
        slot=reply_drafting.LLM_TYPE, sections=(SECTION_SMS,)
    )
    assert writing.LLM_TYPE == reply_drafting.LLM_TYPE


def test_the_sms_read_is_filed_under_the_sms_domain() -> None:
    assert CONSULTATION_SURFACES["tool_assist"].domains[SECTION_SMS] == "sms"


async def test_an_answer_is_written_from_the_thread_and_the_person_s_instruction(
    gate: _Gate,
) -> None:
    run = _run()
    message_id = gate.context.return_value.answered.id

    words = await propose_sms_reply(run, message_id, "dis oui, vers 20 h")

    assert words == "Oui, vers 20 h !"
    gate.context.assert_awaited_once_with(OWNER, message_id)
    assert gate.writer.await_args.kwargs == {
        "instruction": "dis oui, vers 20 h",
        "recipients": ["Alice"],
        "conversation": gate.context.return_value.thread,
        "user_language": "fr",
        "user_id": str(OWNER),
        "config": run.config,
    }
    # The read is filed on the assist's run, as the SMS section.
    assert run.read_sections == {SECTION_SMS} and not run.failed_sections


async def test_a_suggestion_needs_no_instruction(gate: _Gate) -> None:
    await propose_sms_reply(_run(), uuid4(), None)

    assert gate.writer.await_args.kwargs["instruction"] is None


async def test_without_the_sms_assistant_consent_nothing_is_read_or_written(gate: _Gate) -> None:
    gate.consent.side_effect = AuthorizationError(detail={"error_code": SMS_CONSENT_REQUIRED})
    run = _run()

    with pytest.raises(BaseAPIException) as caught:
        await propose_sms_reply(run, uuid4(), None)

    # Said in the assists' vocabulary, which the page reads (never « something went wrong »).
    assert _refusal(caught) == ASSIST_CONSENT
    assert caught.value.status_code == 403
    gate.consent.assert_awaited_once()
    assert gate.consent.await_args.args[1] == OWNER
    assert gate.consent.await_args.kwargs == {"assistant": True}
    gate.context.assert_not_awaited()
    gate.writer.assert_not_awaited()
    # Nothing was opened: nothing is filed, not even as failed.
    assert not run.read_sections and not run.failed_sections


async def test_a_consent_withdrawn_before_the_read_is_still_said_as_such(gate: _Gate) -> None:
    # The gate said yes, then the person withdrew it before the thread was read.
    gate.context.side_effect = AuthorizationError(detail={"error_code": SMS_CONSENT_REQUIRED})

    with pytest.raises(BaseAPIException) as caught:
        await propose_sms_reply(_run(), uuid4(), None)

    assert _refusal(caught) == ASSIST_CONSENT
    gate.writer.assert_not_awaited()


async def test_any_other_refusal_of_the_gate_stays_its_own(gate: _Gate) -> None:
    refused = AuthorizationError(detail={"error_code": "FORBIDDEN"})
    gate.consent.side_effect = refused

    with pytest.raises(AuthorizationError) as caught:
        await propose_sms_reply(_run(), uuid4(), None)

    assert caught.value is refused
    gate.context.assert_not_awaited()


async def test_an_sms_that_is_not_the_person_s_is_gone(gate: _Gate) -> None:
    gate.context.side_effect = ResourceNotFoundError("sms", uuid4())

    with pytest.raises(BaseAPIException) as caught:
        await propose_sms_reply(_run(), uuid4(), None)

    assert _refusal(caught) == ITEM_GONE
    gate.writer.assert_not_awaited()


async def test_only_a_received_sms_is_answered(gate: _Gate) -> None:
    gate.context.return_value = _context(_sms(direction="out", state="emailed"))

    with pytest.raises(BaseAPIException) as caught:
        await propose_sms_reply(_run(), uuid4(), None)

    assert _refusal(caught) == ASSIST_NOT_FOUND
    gate.writer.assert_not_awaited()


@pytest.mark.parametrize("sender", ["36179", "08 99 23 45 67"], ids=["short-code", "premium-rate"])
async def test_a_number_nobody_can_text_back_is_answered_by_no_model(
    gate: _Gate, sender: str
) -> None:
    """Spec § 5.9: no suggestion for a message with no reply line — no model paid for nothing."""
    gate.context.return_value = _context(_sms(sender=sender, display_name=sender))

    with pytest.raises(BaseAPIException) as caught:
        await propose_sms_reply(_run(), uuid4(), None)

    assert _refusal(caught) == ASSIST_NOT_FOUND
    gate.writer.assert_not_awaited()


async def test_a_sender_known_by_name_is_answered_through_the_line_the_person_chooses(
    gate: _Gate,
) -> None:
    gate.context.return_value = _context(_sms(sender="Maman", display_name="Maman"))

    assert await propose_sms_reply(_run(), uuid4(), "dis oui") == "Oui, vers 20 h !"
    assert gate.writer.await_args.kwargs["recipients"] == ["Maman"]


async def test_an_sms_that_says_nothing_is_answered_by_no_model(gate: _Gate) -> None:
    gate.context.return_value = _context(_sms(body="   "))

    with pytest.raises(BaseAPIException) as caught:
        await propose_sms_reply(_run(), uuid4(), None)

    assert _refusal(caught) == ASSIST_EMPTY
    gate.writer.assert_not_awaited()


async def test_an_empty_answer_is_a_failure_never_an_empty_proposal(gate: _Gate) -> None:
    gate.writer.return_value = ""

    with pytest.raises(BaseAPIException) as caught:
        await propose_sms_reply(_run(), uuid4(), None)

    assert _refusal(caught) == ASSIST_FAILED


async def test_a_read_that_failed_stays_filed_as_failed(gate: _Gate) -> None:
    gate.context.side_effect = OperationalError("select", {}, Exception("down"))
    run = _run()

    with pytest.raises(OperationalError):
        await propose_sms_reply(run, uuid4(), None)

    assert run.failed_sections == {SECTION_SMS}
    gate.writer.assert_not_awaited()


def test_the_assist_and_the_assistant_share_one_writer_and_one_reader() -> None:
    assert sms_assist.draft_sms_body is sms_send_tools.draft_sms_body is writing.draft_sms_body
    assert sms_assist.read_answer_context is sms_send_tools.read_answer_context


async def test_the_same_thread_and_instruction_hand_the_writer_the_same_facts(
    gate: _Gate,
) -> None:
    """The assist and ``reply_sms_tool`` give the one writer the same answer (§ 9)."""
    context = gate.context.return_value
    await propose_sms_reply(_run(), context.answered.id, "dis oui")
    by_assist = gate.writer.await_args.kwargs

    runtime = MagicMock()
    runtime.context = LiaRuntimeContext(
        user_id=OWNER,
        thread_id="thread",
        conversation_id="conversation",
        user_message="Réponds à Alice",
        display_name="Jean",
    )
    writer = AsyncMock(return_value="Oui, vers 20 h !")
    with (
        patch.object(sms_send_tools, "read_answer_context", AsyncMock(return_value=context)),
        patch.object(sms_send_tools, "draft_sms_body", writer),
        patch.object(sms_send_tools, "_sending_ready", AsyncMock(return_value=True)),
        patch.object(sms_send_tools, "resolve_language", lambda: "fr"),
        patch.object(sms_send_tools.DraftService, "create_draft", MagicMock()),
    ):
        await sms_send_tools.reply_sms_tool.coroutine(
            runtime=runtime, message_id=str(context.answered.id), content_instruction="dis oui"
        )
    by_assistant = writer.await_args.kwargs

    same = ("instruction", "recipients", "conversation", "user_language", "user_id")
    assert {key: by_assist[key] for key in same} == {key: by_assistant[key] for key in same}
