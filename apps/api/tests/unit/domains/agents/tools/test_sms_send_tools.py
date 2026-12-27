"""The assistant's SMS tools and the executor of their confirmed card (spec 2026-11-18, § 5.8).

The tools build a card and never send: recipients resolved to one mobile line each (several
are asked), the words the person's or LIA's writer's, every refusal said with what to ask. The
executor goes through the one door under a key derived from what is sent, and tells what each
SMS became — handed over, not, or not known — never « sent ».
"""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Any
from unittest.mock import AsyncMock, MagicMock, patch
from uuid import UUID, uuid4

import pytest

from src.core.exceptions import (
    AuthorizationError,
    ResourceConflictError,
    ResourceNotFoundError,
)
from src.core.exceptions_domains import UsageLimitExceededError
from src.domains.agents.api.resident_scope import lived_in_turn_ctx
from src.domains.agents.authority.disclosure import room_for_words
from src.domains.agents.context.runtime_context import LiaRuntimeContext
from src.domains.agents.drafts import SmsDraftInput, SmsDraftRecipient
from src.domains.agents.sms.answer_context import AnswerContext
from src.domains.agents.sms.writing import ConversationLine
from src.domains.agents.tools import sms_send_tools
from src.domains.agents.tools.contact_lines import MobileLines
from src.domains.sms.read_schemas import SmsView
from src.domains.sms.sending_schemas import SmsRecipientOutcome, SmsSendResult

pytestmark = pytest.mark.unit

TOOLS = "src.domains.agents.tools.sms_send_tools"
ALICE = MobileLines("resolved", name="Alice", line="+33612345678")
BOB = MobileLines("resolved", name="Bob", line="+33698765432")


def _runtime(message: str = "Envoie un SMS à Alice") -> MagicMock:
    runtime = MagicMock()
    runtime.context = LiaRuntimeContext(
        user_id=uuid4(),
        thread_id="thread",
        conversation_id="conversation",
        user_message=message,
        display_name="Jean",
    )
    return runtime


def _sms(direction: str = "in", **fields: Any) -> SmsView:
    return SmsView(
        **{
            "id": uuid4(),
            "direction": direction,
            "sender": "+33612345678",
            "display_name": "Alice",
            "body": "Tu viens ce soir ?",
            "received_at": datetime(2026, 11, 19, 8, 0, tzinfo=UTC),
            "date_kind": "received",
            "origin": "iphone",
            **fields,
        }
    )


class _Harness:
    """The tools' collaborators, doubled: readiness, resolution, writer, card."""

    def __init__(self) -> None:
        self.ready = AsyncMock(return_value=True)
        self.resolve = AsyncMock(
            side_effect=lambda _owner, reference: {"Alice": ALICE, "Bob": BOB}[reference]
        )
        self.writer = AsyncMock(return_value="Je serai là vers 20 h.")
        self.card = MagicMock(return_value=MagicMock(success=True))
        self.context = AsyncMock(return_value=AnswerContext(answered=_sms(), thread=()))

    def __enter__(self) -> _Harness:
        self._patches = [
            patch(f"{TOOLS}._sending_ready", self.ready),
            patch(f"{TOOLS}.resolve_mobile_line", self.resolve),
            patch(f"{TOOLS}.draft_sms_body", self.writer),
            patch.object(sms_send_tools.DraftService, "create_draft", self.card),
            patch(f"{TOOLS}.read_answer_context", self.context),
        ]
        for started in self._patches:
            started.start()
        return self

    def __exit__(self, *_exc: object) -> None:
        for started in self._patches:
            started.stop()

    @property
    def content(self) -> dict[str, Any]:
        return dict(self.card.call_args.kwargs["content"])


async def _send(**arguments: Any) -> Any:
    return await sms_send_tools.send_sms_tool.coroutine(runtime=_runtime(), **arguments)


async def _reply(**arguments: Any) -> Any:
    return await sms_send_tools.reply_sms_tool.coroutine(runtime=_runtime(), **arguments)


class TestSendSms:
    async def test_a_card_names_each_mobile_line_and_carries_lia_s_words(self) -> None:
        with _Harness() as harness:
            await _send(recipients=["Alice", "Bob"], content_instruction="dis que j'arrive")
        content = harness.content
        assert content["recipients"] == [
            {"name": "Alice", "line": "+33612345678"},
            {"name": "Bob", "line": "+33698765432"},
        ]
        assert content["body"] == "Je serai là vers 20 h."
        assert content["in_reply_to_id"] is None and content["nonce"]
        assert harness.writer.await_args.kwargs["recipients"] == ["Alice", "Bob"]
        # A new SMS reads no conversation.
        assert harness.writer.await_args.kwargs["conversation"] == ()

    async def test_one_person_named_twice_is_one_recipient(self) -> None:
        with _Harness() as harness:
            await _send(recipients=["Alice", "Alice"], body="Coucou")
        assert len(harness.content["recipients"]) == 1

    async def test_nothing_is_prepared_while_sending_is_not_set_up(self) -> None:
        with _Harness() as harness:
            harness.ready.return_value = False
            result = await _send(recipients=["Alice"], body="Coucou")
        assert not result.success and result.error_code == "CONFIGURATION_ERROR"
        harness.card.assert_not_called()

    async def test_more_recipients_than_the_bound_are_refused_naming_it(self) -> None:
        from src.core.config import settings

        with _Harness() as harness:
            result = await _send(
                recipients=["Alice"] * (settings.sms_send_max_recipients + 1), body="Coucou"
            )
        assert result.error_code == "CONSTRAINT_VIOLATION"
        assert str(settings.sms_send_max_recipients) in result.message
        harness.card.assert_not_called()

    @pytest.mark.parametrize(
        ("found", "code"),
        [
            (
                MobileLines(
                    "ambiguous",
                    candidates=(("Alice M", "+33611111111"), ("Alice D", "+33622222222")),
                ),
                "DISAMBIGUATION_REQUIRED",
            ),
            (MobileLines("no_mobile", name="Plombier"), "CONSTRAINT_VIOLATION"),
            (MobileLines("not_mobile", line_kind="fixed"), "CONSTRAINT_VIOLATION"),
            (MobileLines("not_found"), "NOT_FOUND"),
        ],
        ids=["several", "no-mobile", "a-landline", "nobody"],
    )
    async def test_a_recipient_without_one_mobile_line_is_asked_never_guessed(
        self, found: MobileLines, code: str
    ) -> None:
        with _Harness() as harness:
            harness.resolve.side_effect = None
            harness.resolve.return_value = found
            result = await _send(recipients=["Alice"], body="Coucou")
        assert result.error_code == code
        harness.card.assert_not_called()
        if found.kind == "ambiguous":
            assert "+33611111111" in result.message and "+33622222222" in result.message

    @pytest.mark.parametrize(
        ("failure", "code"),
        [
            (UsageLimitExceededError("ceiling"), "RATE_LIMIT_EXCEEDED"),
            (None, "EMPTY_RESULT"),
        ],
        ids=["a-ceiling", "nothing-written"],
    )
    async def test_a_writer_that_cannot_write_prepares_nothing(
        self, failure: Exception | None, code: str
    ) -> None:
        with _Harness() as harness:
            if failure is None:
                harness.writer.return_value = ""
            else:
                harness.writer.side_effect = failure
            result = await _send(recipients=["Alice"], content_instruction="dis oui")
        assert result.error_code == code
        harness.card.assert_not_called()

    async def test_neither_words_nor_what_to_say_is_refused(self) -> None:
        with _Harness() as harness:
            result = await _send(recipients=["Alice"])
        assert result.error_code == "MISSING_REQUIRED_PARAM"
        harness.card.assert_not_called()

    async def test_a_text_past_the_bound_or_carrying_a_secret_is_refused(self) -> None:
        from src.core.config import settings

        with _Harness() as harness:
            harness.writer.return_value = "x" * (settings.sms_send_max_body_chars + 1)
            too_long = await _send(recipients=["Alice"], content_instruction="un roman")
            harness.writer.return_value = "Ton code de connexion est 482913"
            secret = await _send(recipients=["Alice"], content_instruction="le code")
        assert too_long.error_code == secret.error_code == "CONSTRAINT_VIOLATION"
        harness.card.assert_not_called()

    async def test_a_model_s_words_leave_room_for_the_sentence_that_says_so(self) -> None:
        """The card signs what a lived-in account sends: words that filled the bound alone
        would be approved, then refused by the sending door."""
        from src.core.config import settings

        limit = settings.sms_send_max_body_chars
        held = lived_in_turn_ctx.set(True)
        try:
            room = room_for_words(limit, _runtime().context.language)
            with _Harness() as harness:
                harness.writer.return_value = "x" * room
                await _send(recipients=["Alice"], content_instruction="un roman")
                harness.writer.return_value = "x" * (room + 1)
                refused = await _send(recipients=["Alice"], content_instruction="un roman")
        finally:
            lived_in_turn_ctx.reset(held)
        assert room < limit and harness.card.call_count == 1
        assert refused.error_code == "CONSTRAINT_VIOLATION"
        assert f"at most {room}" in refused.message


class TestReplySms:
    async def test_an_answer_goes_to_the_line_that_texted_with_the_thread_as_context(self) -> None:
        answered = _sms(display_name="Alice")
        thread = (ConversationLine(mine=False, at=answered.received_at, text="Tu viens ce soir ?"),)
        with _Harness() as harness:
            harness.context.return_value = AnswerContext(answered=answered, thread=thread)
            await _reply(message_id=str(answered.id), content_instruction="dis oui")
        content = harness.content
        assert content["recipients"] == [{"name": "Alice", "line": "+33612345678"}]
        assert content["in_reply_to_id"] == str(answered.id)
        assert harness.writer.await_args.kwargs["conversation"] == thread
        # Whom it addresses, as the person sees them: the assist's words are the same.
        assert harness.writer.await_args.kwargs["recipients"] == ["Alice"]
        harness.resolve.assert_not_awaited()

    async def test_a_sender_that_is_a_name_is_answered_on_their_one_mobile_line(self) -> None:
        with _Harness() as harness:
            harness.context.return_value = AnswerContext(
                answered=_sms(sender="Maman", display_name="Alice"), thread=()
            )
            await _reply(message_id=str(uuid4()), body="Oui !")
        assert harness.content["recipients"] == [{"name": "Alice", "line": "+33612345678"}]

    async def test_a_sent_sms_is_not_answered(self) -> None:
        with _Harness() as harness:
            harness.context.return_value = AnswerContext(
                answered=_sms(direction="out", state="emailed"), thread=()
            )
            result = await _reply(message_id=str(uuid4()), body="Oui")
        assert result.error_code == "INVALID_INPUT"
        harness.card.assert_not_called()

    @pytest.mark.parametrize(
        ("failure", "code"),
        [(AuthorizationError(), "FORBIDDEN"), (ResourceNotFoundError("sms", uuid4()), "NOT_FOUND")],
        ids=["no-consent", "no-such-sms"],
    )
    async def test_an_answer_that_cannot_read_its_sms_says_why(
        self, failure: Exception, code: str
    ) -> None:
        with _Harness() as harness:
            harness.context.side_effect = failure
            result = await _reply(message_id=str(uuid4()), body="Oui")
        assert result.error_code == code

    async def test_an_id_that_is_not_one_is_refused(self) -> None:
        with _Harness():
            result = await _reply(message_id="not-a-uuid", body="Oui")
        assert result.error_code == "INVALID_INPUT"


def _draft(**fields: Any) -> SmsDraftInput:
    return SmsDraftInput(
        **{
            "recipients": [
                SmsDraftRecipient(name="Alice", line="+33612345678"),
                SmsDraftRecipient(name="Bob", line="+33698765432"),
            ],
            "body": "On se voit à 18 h ?",
            "nonce": "nonce-1",
            **fields,
        }
    )


def _result(*states: str) -> SmsSendResult:
    return SmsSendResult(
        submission_id=uuid4(),
        outcomes=[
            SmsRecipientOutcome(message_id=uuid4(), line=f"+3361234567{index}", state=state)
            for index, state in enumerate(states)
        ],
    )


class TestTheExecutor:
    async def test_it_sends_through_the_one_door_as_the_assistant_under_the_draft_s_key(
        self,
    ) -> None:
        draft = _draft()
        door = AsyncMock(return_value=_result("emailed", "emailed"))
        with patch(f"{TOOLS}.send_sms", door):
            outcome = await sms_send_tools.execute_sms_draft(draft.model_dump(), uuid4(), None)
        (_owner, request), kwargs = door.await_args.args, door.await_args.kwargs
        assert kwargs == {"author": "assistant"}
        assert request.recipients == ("+33612345678", "+33698765432")
        assert request.body == draft.body and request.in_reply_to is None
        assert request.idempotency_key == sms_send_tools.submission_key(draft)
        assert outcome["success"] is True and outcome["name"] == "Alice, Bob"

    def test_the_same_draft_names_the_same_submission_and_an_edited_one_another(self) -> None:
        key = sms_send_tools.submission_key(_draft())
        assert sms_send_tools.submission_key(_draft()) == key
        assert sms_send_tools.submission_key(_draft(body="On se voit à 19 h ?")) != key
        assert sms_send_tools.submission_key(_draft(nonce="nonce-2")) != key
        assert isinstance(key, UUID)

    @pytest.mark.parametrize(
        ("states", "code"),
        [
            (("emailed", "failed"), "PARTIAL_SEND"),
            (("failed", "failed"), "SMS_NOT_HANDED_OVER"),
            (("unknown", "failed"), "SMS_HAND_OFF_UNKNOWN"),
            (("unknown", "unknown"), "SMS_HAND_OFF_UNKNOWN"),
        ],
        ids=["some", "none", "uncertain-and-failed", "uncertain"],
    )
    async def test_what_did_not_certainly_leave_is_said_never_read_as_sent(
        self, states: tuple[str, ...], code: str
    ) -> None:
        with patch(f"{TOOLS}.send_sms", AsyncMock(return_value=_result(*states))):
            outcome = await sms_send_tools.execute_sms_draft(_draft().model_dump(), uuid4(), None)
        assert outcome["success"] is False and outcome["error_code"] == code
        assert [item["state"] for item in outcome["outcomes"]] == list(states)

    @pytest.mark.parametrize(
        ("door_code", "card_code"),
        [
            ("DESTINATION_CHANGED", "SMS_SENDING_NOT_READY"),
            ("SMS_SENDING_DISABLED", "SMS_SENDING_NOT_READY"),
            ("MAIL_CONNECTOR_NONE", "SMS_SENDING_NOT_READY"),
            ("SMS_SEND_DAY_CAP", "SMS_SEND_CAP"),
            ("STORAGE_FULL", "SMS_SEND_CAP"),
            ("SMS_SUBMISSION_REUSED", "SMS_DRAFT_REFUSED"),
        ],
    )
    async def test_a_door_refusal_reaches_the_card_by_what_the_person_can_do(
        self, door_code: str, card_code: str
    ) -> None:
        refusal = ResourceConflictError("sms_sending", detail={"error_code": door_code})
        with patch(f"{TOOLS}.send_sms", AsyncMock(side_effect=refusal)):
            outcome = await sms_send_tools.execute_sms_draft(_draft().model_dump(), uuid4(), None)
        assert outcome == {"success": False, "error_code": card_code}

    async def test_a_content_it_cannot_read_back_sends_nothing(self) -> None:
        door = AsyncMock()
        with patch(f"{TOOLS}.send_sms", door):
            outcome = await sms_send_tools.execute_sms_draft({"body": "x"}, uuid4(), None)
        assert outcome == {"success": False, "error_code": "INVALID_DRAFT"}
        door.assert_not_awaited()

    async def test_an_answer_carries_the_sms_it_answers(self) -> None:
        answered = uuid4()
        door = AsyncMock(return_value=_result("emailed"))
        draft = _draft(
            recipients=[SmsDraftRecipient(name="Alice", line="+33612345678")],
            in_reply_to_id=str(answered),
        )
        with patch(f"{TOOLS}.send_sms", door):
            await sms_send_tools.execute_sms_draft(draft.model_dump(), uuid4(), None)
        assert door.await_args.args[1].in_reply_to == answered
