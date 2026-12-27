"""The resident's door: the account's own turn, run once, in its own task, read as plain text.

Only the SQL and the ownership infrastructure are substituted (``instruction_runtime``, and
the door's own two reads); the engine, its strict read of the waiting question, the stream
reader and the door's decisions are production code. The real admission, the real question
store and the real discussions are proven on PostgreSQL and Redis
(``tests/integration/domains/resident/test_door_flow.py``).
"""

from __future__ import annotations

import asyncio
from collections.abc import AsyncIterator, Callable, Iterator
from contextlib import asynccontextmanager, contextmanager
from contextvars import ContextVar
from dataclasses import dataclass, field
from types import SimpleNamespace
from typing import Any
from unittest.mock import AsyncMock, MagicMock, patch
from uuid import UUID, uuid4

import pytest

from src.core.constants import CONVERSATION_LIST_DEFAULT_LIMIT, USAGE_LIMIT_EXCEEDED_ERROR_CODE
from src.core.conversation_execution import (
    ConversationBusy,
    ExecutionKind,
    ExecutionPhase,
    RunAdmission,
    RunBusy,
)
from src.core.conversation_target import ConversationRef
from src.core.exceptions import CacheError, ResourceConflictError, ResourceNotFoundError
from src.core.stream_codes import HITL_DECISION_STALE_ERROR_CODE
from src.domains.agents.api import resident_gateway
from src.domains.agents.api.resident_scope import current_resident_session
from src.domains.agents.api.run_origin import AnswerSurface, answer_surface
from src.infrastructure.resident.assistant_gateway import (
    ACCOUNT_UNAVAILABLE_CODE,
    CARD_ACTION_REFUSED_CODE,
    CardAction,
    CardAnswer,
    DiscussionRef,
    ResidentAssistantGateway,
    ResidentTurn,
    TurnOutcome,
)
from src.infrastructure.scheduler.out_of_turn_run import RunContext
from tests.fixtures.instruction_runtime import instruction_runtime

pytestmark = pytest.mark.unit

_GATEWAY = "src.domains.agents.api.resident_gateway"
_PENDING = "src.domains.agents.api.hitl_pending.check_pending_hitl_uncached"

#: A variable of the CALLER's context: the turn must not see it.
_callers_own: ContextVar[str | None] = ContextVar("callers_own", default=None)


def chunk(kind: str, content: Any = "", metadata: dict[str, Any] | None = None) -> SimpleNamespace:
    return SimpleNamespace(type=kind, content=content, metadata=metadata)


def card_stream(question_id: str, kind: str, **request: Any) -> list[SimpleNamespace]:
    """What the stream emits when a turn stops on a question."""
    return [
        chunk(
            "hitl_interrupt_metadata",
            metadata={"message_id": question_id, "action_requests": [{"type": kind, **request}]},
        ),
        chunk("hitl_interrupt_complete", metadata={"generated_question": "**Supprimer** ?<br/>"}),
    ]


def waiting(
    kind: str, *, run_id: str = "r-1", question_id: str = "q-1", **request: Any
) -> dict[str, Any]:
    """A question's record, as the store hands it flattened."""
    return {
        "run_id": run_id,
        "message_id": question_id,
        "generated_question": "Rappel « arroser »<br/>**Supprimer** ?",
        "action_requests": [{"type": kind, **request}],
    }


@dataclass
class _Door:
    """The door under test, what its turns were called with, and what the caller holds."""

    gateway: ResidentAssistantGateway
    owner: UUID
    admission: RunAdmission
    catalogue: MagicMock
    stream: list[SimpleNamespace] = field(default_factory=lambda: [chunk("token", "ok")])
    #: Raised by the stream instead of answering, when set.
    breaks_with: Exception | None = None
    seen: list[dict[str, Any]] = field(default_factory=list)
    inside: list[tuple[Any, Any, Any]] = field(default_factory=list)
    gate: asyncio.Event | None = None
    closed: asyncio.Event = field(default_factory=asyncio.Event)

    def turn(self, text: str = "Bonjour", **overrides: Any) -> ResidentTurn:
        target = self.admission.target
        values: dict[str, Any] = {
            "user_id": self.owner,
            "session_id": uuid4(),
            "discussion": DiscussionRef(target.id, target.revision),
            "text": text,
        }
        return ResidentTurn(**{**values, **overrides})

    async def response(self, **kwargs: Any) -> AsyncIterator[SimpleNamespace]:
        self.seen.append(kwargs)
        self.inside.append((answer_surface(), current_resident_session(), _callers_own.get()))
        try:
            if self.gate is not None:
                await self.gate.wait()
            if self.breaks_with is not None:
                raise self.breaks_with
            for one in self.stream:
                yield one
        finally:
            # A real turn's cleanup takes time (it closes its books): a caller released
            # before it ends would run beside it.
            if self.gate is not None:
                await asyncio.sleep(0.05)
            self.closed.set()


def _context(owner: UUID, **overrides: Any) -> RunContext:
    values: dict[str, Any] = {
        "user": SimpleNamespace(id=owner),
        "language": "fr",
        "timezone": "Pacific/Auckland",
        "display_name": "Camille",
        "display_mode": "cards",
        "execution_mode": "react",
        "memory_enabled": True,
        "journals_enabled": False,
        "psyche_enabled": True,
    }
    return RunContext(**{**values, **overrides})


@contextmanager
def _installed(
    *,
    pending: dict[str, Any] | None = None,
    context: Callable[[UUID], RunContext | None] = _context,
    resolve: Exception | None = None,
) -> Iterator[_Door]:
    owner = uuid4()

    @asynccontextmanager
    async def session() -> AsyncIterator[MagicMock]:
        yield MagicMock()

    with instruction_runtime(owner) as admission:
        catalogue = MagicMock()
        catalogue.resolve_target = AsyncMock(
            side_effect=resolve, return_value=None if resolve else admission.target
        )
        door = _Door(resident_gateway.build_resident_gateway(), owner, admission, catalogue)
        with (
            patch(f"{_GATEWAY}.get_db_context", session),
            patch(f"{_GATEWAY}.ConversationCatalogueService", return_value=catalogue),
            patch(f"{_GATEWAY}.resolve_run_context", AsyncMock(return_value=context(owner))),
            patch(_PENDING, AsyncMock(return_value=pending)),
            patch("src.domains.agents.api.service.AgentService") as service,
        ):
            service.return_value.stream_chat_response = door.response
            yield door


class TestAnAnswer:
    async def test_it_reaches_the_holder_as_plain_text(self) -> None:
        with _installed() as door:
            door.stream = [
                chunk("token", "brouillon"),
                chunk("content_replacement", "**Fait**<br/>- un\n- deux"),
            ]

            reading = await door.gateway.speak(door.turn())

        assert reading.outcome is TurnOutcome.ANSWERED and reading.ran is True
        assert "<br" not in reading.text and "**" not in reading.text
        assert "Fait" in reading.text and "deux" in reading.text
        # The run the turn was filed under is the one the reading names.
        assert reading.run_id == door.seen[0]["run_id"] and reading.card is None

    async def test_the_turn_is_the_accounts_own_spoken_turn_in_the_discussion_named(self) -> None:
        with _installed() as door:
            await door.gateway.speak(door.turn("Quelle météo ?"))

        seen = door.seen[0]
        assert (seen["user_message"], seen["user_id"]) == ("Quelle météo ?", door.owner)
        assert seen["target"] == door.admission.target
        # Spoken by the holder: the account's own mode and switches, its extractions, and
        # the rendering that draws no card.
        assert (seen["is_automated_source"], seen["auto_approve_plan"]) == (False, False)
        assert (seen["user_execution_mode"], seen["user_display_mode"]) == ("react", "markdown")
        assert (
            seen["user_memory_enabled"],
            seen["user_journals_enabled"],
            seen["user_psyche_enabled"],
        ) == (True, False, True)
        assert (seen["user_language"], seen["user_timezone"]) == ("fr", "Pacific/Auckland")
        assert (seen["hitl_decision"], seen["original_run_id"]) == (None, None)

    async def test_a_turn_is_run_once_even_when_it_fails(self) -> None:
        with _installed() as door:
            door.stream = [chunk("error", "provider down", metadata={"error_code": "llm_error"})]

            reading = await door.gateway.speak(door.turn())

        assert (reading.outcome, reading.error_code, reading.ran) == (
            TurnOutcome.FAILED,
            "llm_error",
            True,
        )
        assert len(door.seen) == 1


class TestItsOwnTask:
    async def test_the_turn_says_its_surface_and_its_session_and_sees_nothing_of_its_caller(
        self,
    ) -> None:
        mark = _callers_own.set("the session's own state")
        try:
            with _installed() as door:
                turn = door.turn()
                await door.gateway.speak(turn)
        finally:
            _callers_own.reset(mark)

        assert door.inside == [(AnswerSurface.RESIDENT, turn.session_id, None)]
        # And nothing of the turn stays with the caller.
        assert answer_surface() is None and current_resident_session() is None

    async def test_a_cancelled_caller_gets_its_turn_joined_before_it_is_let_go(self) -> None:
        with _installed() as door:
            door.gate = asyncio.Event()
            asked = asyncio.ensure_future(door.gateway.speak(door.turn()))
            while not door.seen:
                await asyncio.sleep(0)

            asked.cancel()
            with pytest.raises(asyncio.CancelledError):
                await asked

            # The turn's own cleanup ran BEFORE its caller was released.
            assert door.closed.is_set()

    async def test_a_door_that_breaks_still_answers_and_says_the_turn_may_have_run(self) -> None:
        with _installed() as door:
            with patch(f"{_GATEWAY}._reading", side_effect=RuntimeError("a defect of the door")):
                reading = await door.gateway.speak(door.turn())

        # The turn did run before the defect: the holder is never told « nothing happened ».
        assert (reading.outcome, reading.error_code, reading.ran) == (
            TurnOutcome.FAILED,
            "RuntimeError",
            True,
        )
        assert len(door.seen) == 1

    async def test_words_are_needed(self) -> None:
        with _installed() as door:
            with pytest.raises(ValueError, match="words"):
                await door.gateway.speak(door.turn("  "))
        assert door.seen == []


class TestAQuestion:
    async def test_a_card_comes_back_with_its_id_and_the_answers_it_takes(self) -> None:
        with _installed() as door:
            door.stream = card_stream(
                "q-1", "draft_critique", draft_type="reminder_delete", draft_content={"id": "r1"}
            )

            reading = await door.gateway.speak(door.turn())

        card = reading.card
        assert reading.outcome is TurnOutcome.ASKED and card is not None and reading.ran
        assert (card.question_id, card.kind) == ("q-1", "draft_critique")
        assert card.conversation_id == door.admission.target.id
        assert card.question == "Supprimer ?"
        assert card.drafts[0].draft_type == "reminder_delete"
        assert card.answers == (CardAction.CONFIRM, CardAction.CANCEL, CardAction.EDIT)
        assert card.in_words is False

    async def test_a_clarification_is_answered_in_words(self) -> None:
        with _installed() as door:
            door.stream = card_stream("q-2", "clarification")

            reading = await door.gateway.speak(door.turn())

        assert reading.card is not None
        assert (reading.card.in_words, reading.card.answers) == (True, (CardAction.CANCEL,))

    async def test_a_choice_takes_an_option_or_words(self) -> None:
        with _installed() as door:
            door.stream = card_stream("q-3", "entity_disambiguation")

            reading = await door.gateway.speak(door.turn())

        assert reading.card is not None and reading.card.in_words is True
        assert reading.card.answers == (CardAction.CANCEL, CardAction.SELECT)


class TestWhatWaitsDecidesWhatMayBeSaid:
    async def test_a_confirmation_waiting_refuses_words_and_runs_nothing(self) -> None:
        with _installed(pending=waiting("draft_critique", draft_type="email")) as door:
            reading = await door.gateway.speak(door.turn("autre chose"))

        assert reading.outcome is TurnOutcome.QUESTION_WAITS and reading.ran is False
        assert reading.card is not None and reading.card.question_id == "q-1"
        assert reading.card.question == "Rappel « arroser »\nSupprimer ?"
        assert door.seen == []

    @pytest.mark.parametrize("kind", ["clarification", "entity_disambiguation"])
    async def test_words_answer_a_question_asked_in_words(self, kind: str) -> None:
        with _installed(pending=waiting(kind, run_id="r-7")) as door:
            reading = await door.gateway.speak(door.turn("Paul Martin"))

        assert reading.outcome is TurnOutcome.ANSWERED
        # The run that asked is the run resumed, as the chat's router resumes it.
        assert door.seen[0]["original_run_id"] == "r-7"
        assert door.seen[0]["hitl_decision"] is None

    async def test_a_question_no_run_can_resume_refuses_words(self) -> None:
        with _installed(pending=waiting("clarification", run_id="")) as door:
            reading = await door.gateway.speak(door.turn("Paul Martin"))

        assert reading.outcome is TurnOutcome.QUESTION_WAITS and door.seen == []


class TestACardIsAnswered:
    @pytest.mark.parametrize(
        ("answer", "wire"),
        [
            (CardAnswer("q-1", CardAction.CONFIRM), {"message_id": "q-1", "action": "confirm"}),
            (CardAnswer("q-1", CardAction.CANCEL), {"message_id": "q-1", "action": "cancel"}),
            (
                CardAnswer("q-1", CardAction.EDIT, instructions="plus court"),
                {"message_id": "q-1", "action": "edit", "modification_instructions": "plus court"},
            ),
        ],
    )
    async def test_the_decision_travels_as_the_chats_own_card_sends_it(
        self, answer: CardAnswer, wire: dict[str, Any]
    ) -> None:
        pending = waiting("draft_critique", run_id="r-1", draft_id="d-1")
        with _installed(pending=pending) as door:
            reading = await door.gateway.speak(door.turn("Confirmer", answer=answer))

        assert reading.outcome is TurnOutcome.ANSWERED
        assert door.seen[0]["hitl_decision"] == wire
        assert door.seen[0]["original_run_id"] == "r-1"

    async def test_an_option_travels_with_its_position(self) -> None:
        with _installed(pending=waiting("entity_disambiguation")) as door:
            await door.gateway.speak(
                door.turn("2", answer=CardAnswer("q-1", CardAction.SELECT, option=2))
            )

        assert door.seen[0]["hitl_decision"] == {
            "message_id": "q-1",
            "action": "select",
            "selected_index": 2,
        }

    async def test_with_nothing_waiting_it_is_stale_and_runs_nothing(self) -> None:
        with _installed() as door:
            reading = await door.gateway.speak(
                door.turn("Confirmer", answer=CardAnswer("q-0", CardAction.CONFIRM))
            )

        assert (reading.outcome, reading.ran, door.seen) == (TurnOutcome.STALE, False, [])

    async def test_a_decision_the_turn_judges_stale_ran_nothing(self) -> None:
        # The card was the one waiting when the door read; the turn found it gone.
        with _installed(pending=waiting("draft_critique")) as door:
            door.stream = [
                chunk("error", "", metadata={"error_code": HITL_DECISION_STALE_ERROR_CODE}),
                chunk("done"),
            ]

            reading = await door.gateway.speak(
                door.turn("Confirmer", answer=CardAnswer("q-1", CardAction.CONFIRM))
            )

        assert (reading.outcome, reading.ran, reading.run_id) == (TurnOutcome.STALE, False, None)
        assert len(door.seen) == 1

    @pytest.mark.parametrize(
        ("waiting_id", "answered_id"),
        [("q-1", "q-0"), ("", ""), ("", "q-1"), ("q-1", "")],
        ids=["another card", "a card stored with no id", "an id nothing carries", "no id given"],
    )
    async def test_an_answer_is_applied_to_the_card_it_names_or_to_none(
        self, waiting_id: str, answered_id: str
    ) -> None:
        with _installed(pending=waiting("draft_critique", question_id=waiting_id)) as door:
            reading = await door.gateway.speak(
                door.turn("Confirmer", answer=CardAnswer(answered_id, CardAction.CONFIRM))
            )

        assert (reading.outcome, reading.ran, door.seen) == (TurnOutcome.STALE, False, [])

    @pytest.mark.parametrize(
        ("kind", "answer"),
        [
            ("tool_confirmation", CardAnswer("q-1", CardAction.EDIT, instructions="autrement")),
            ("draft_critique", CardAnswer("q-1", CardAction.EDIT)),
            ("draft_critique", CardAnswer("q-1", CardAction.SELECT, option=1)),
            ("entity_disambiguation", CardAnswer("q-1", CardAction.SELECT)),
            ("clarification", CardAnswer("q-1", CardAction.CONFIRM)),
        ],
    )
    async def test_an_answer_the_card_does_not_take_is_refused_before_any_turn(
        self, kind: str, answer: CardAnswer
    ) -> None:
        with _installed(pending=waiting(kind, draft_id="d-1")) as door:
            reading = await door.gateway.speak(door.turn("…", answer=answer))

        assert (reading.outcome, reading.error_code, reading.ran) == (
            TurnOutcome.FAILED,
            CARD_ACTION_REFUSED_CODE,
            False,
        )
        assert door.seen == []


class TestNothingRan:
    async def test_a_busy_account_is_said_and_asked_once(self) -> None:
        with _installed() as door:
            attempts = 0

            @asynccontextmanager
            async def occupied(*_: Any, target: ConversationRef, **__: Any) -> AsyncIterator[None]:
                nonlocal attempts
                attempts += 1
                raise ConversationBusy(
                    RunBusy(target, ExecutionKind.GRAPH, ExecutionPhase.RUNNING, "r", "s")
                )
                yield

            with patch("src.domains.agents.api.internal_admission.execution_for_turn", occupied):
                reading = await door.gateway.speak(door.turn())

        assert (reading.outcome, reading.ran, attempts, door.seen) == (
            TurnOutcome.BUSY,
            False,
            1,
            [],
        )

    @pytest.mark.parametrize(
        "refusal",
        [
            ResourceConflictError(resource_type="conversation_revision"),
            ResourceNotFoundError(resource_type="conversation", resource_id=uuid4()),
        ],
    )
    async def test_a_discussion_reset_or_removed_since_is_said_changed(
        self, refusal: Exception
    ) -> None:
        with _installed(resolve=refusal) as door:
            reading = await door.gateway.speak(door.turn())

        assert (reading.outcome, reading.ran, door.seen) == (TurnOutcome.CHANGED, False, [])

    async def test_an_account_that_may_no_longer_run_starts_nothing(self) -> None:
        with _installed(context=lambda _: None) as door:
            reading = await door.gateway.speak(door.turn())

        assert (reading.outcome, reading.error_code, reading.ran, door.seen) == (
            TurnOutcome.FAILED,
            ACCOUNT_UNAVAILABLE_CODE,
            False,
            [],
        )
        # Nothing was created for it either: its discussion was not even resolved.
        door.catalogue.resolve_target.assert_not_awaited()

    async def test_a_ceiling_that_refuses_the_turn_is_said_and_nothing_started(self) -> None:
        with _installed() as door:
            door.stream = [
                chunk("error", "", metadata={"error_code": USAGE_LIMIT_EXCEEDED_ERROR_CODE})
            ]

            reading = await door.gateway.speak(door.turn())

        assert (reading.outcome, reading.error_code, reading.ran) == (
            TurnOutcome.FAILED,
            USAGE_LIMIT_EXCEEDED_ERROR_CODE,
            False,
        )

    async def test_a_turn_the_network_broke_is_not_run_again(self) -> None:
        with _installed() as door:
            door.breaks_with = ConnectionError("reset by peer")

            reading = await door.gateway.speak(door.turn())

        # Its outcome is unknown: it may have acted, and it is said so (ADR-221).
        assert (reading.outcome, reading.error_code, reading.ran) == (
            TurnOutcome.FAILED,
            "ConnectionError",
            True,
        )
        assert len(door.seen) == 1

    async def test_the_chats_stop_may_end_the_turn(self) -> None:
        with _installed() as door:
            asked: list[bool] = []

            @asynccontextmanager
            async def admitted(*_: Any, cancellable: bool = False, **__: Any) -> AsyncIterator[Any]:
                asked.append(cancellable)
                from src.core.run_authority import RunAuthority, run_authority_scope

                authority = RunAuthority(door.admission)
                with run_authority_scope(authority):
                    yield authority

            with patch("src.domains.agents.api.internal_admission.execution_for_turn", admitted):
                await door.gateway.speak(door.turn())

        assert asked == [True]

    @pytest.mark.parametrize(
        ("refusal", "outcome", "code"),
        [
            (
                ResourceConflictError(resource_type="conversation_revision"),
                TurnOutcome.CHANGED,
                None,
            ),
            (RuntimeError("the pool is closed"), TurnOutcome.FAILED, "RuntimeError"),
        ],
        ids=["reset between the read and the admission", "an admission that failed"],
    )
    async def test_an_admission_that_refused_ran_nothing(
        self, refusal: Exception, outcome: TurnOutcome, code: str | None
    ) -> None:
        with _installed() as door:
            refusing = MagicMock()
            refusing.resolve_target = AsyncMock(side_effect=refusal)
            with patch(
                "src.domains.agents.api.internal_admission.ConversationCatalogueService",
                return_value=refusing,
            ):
                reading = await door.gateway.speak(door.turn())

        assert (reading.outcome, reading.error_code, reading.ran, door.seen) == (
            outcome,
            code,
            False,
            [],
        )

    async def test_a_question_that_cannot_be_read_is_never_read_as_none(self) -> None:
        with _installed() as door:
            unread = CacheError(operation="hitl_pending", detail="unavailable")
            with patch(_PENDING, AsyncMock(side_effect=unread)):
                reading = await door.gateway.speak(door.turn())

        assert (reading.outcome, reading.error_code, reading.ran, door.seen) == (
            TurnOutcome.FAILED,
            "CacheError",
            False,
            [],
        )

    async def test_a_question_that_changed_before_admission_runs_nothing(self) -> None:
        # Read as a clarification of run r-1; by admission, run r-2's question waits.
        with _installed(pending=waiting("clarification", run_id="r-1")) as door:
            answers = AsyncMock(
                side_effect=[
                    waiting("clarification", run_id="r-1"),
                    waiting("clarification", run_id="r-2"),
                ]
            )
            with patch(_PENDING, answers):
                reading = await door.gateway.speak(door.turn("Paul Martin"))

        assert (reading.outcome, reading.ran, door.seen) == (TurnOutcome.STALE, False, [])

    async def test_a_question_that_appeared_before_admission_waits_first(self) -> None:
        # Nothing waited when the door read; a confirmation does by admission.
        appeared = waiting("draft_critique", run_id="r-9", question_id="q-9")
        with _installed() as door:
            with patch(_PENDING, AsyncMock(side_effect=[None, appeared, appeared])):
                reading = await door.gateway.speak(door.turn())

        assert (reading.outcome, reading.ran, door.seen) == (
            TurnOutcome.QUESTION_WAITS,
            False,
            [],
        )
        assert reading.card is not None and reading.card.question_id == "q-9"

    async def test_a_waiting_question_is_said_even_when_its_card_cannot_be_read(self) -> None:
        appeared = waiting("draft_critique", run_id="r-9", question_id="q-9")
        unread = CacheError(operation="hitl_pending", detail="unavailable")
        with _installed() as door:
            with patch(_PENDING, AsyncMock(side_effect=[None, appeared, unread])):
                reading = await door.gateway.speak(door.turn())

        assert (reading.outcome, reading.card, door.seen) == (TurnOutcome.QUESTION_WAITS, None, [])


class TestWhatWaits:
    async def test_every_discussion_is_read_and_each_waiting_card_names_its_own(self) -> None:
        owner = uuid4()
        main, annex, quiet, hollow = (
            SimpleNamespace(id=uuid4(), runtime_id=uuid4()) for _ in range(4)
        )
        records = {
            str(main.runtime_id): waiting("draft_critique", question_id="q-main"),
            str(annex.runtime_id): waiting("clarification", question_id="q-annex"),
            str(quiet.runtime_id): None,
            # A record that asks nothing is no question, as the chat's own reload reads it.
            str(hollow.runtime_id): {"run_id": "r", "message_id": "q", "action_requests": []},
        }

        async def read(runtime_id: str, *, raise_on_error: bool = False) -> dict[str, Any] | None:
            assert raise_on_error is True
            return records[runtime_id]

        with (
            patch(
                f"{_GATEWAY}._discussions",
                AsyncMock(return_value=[main, annex, quiet, hollow]),
            ),
            patch(_PENDING, read),
        ):
            cards = await resident_gateway.build_resident_gateway().waiting(owner)

        assert [(card.conversation_id, card.question_id) for card in cards] == [
            (main.id, "q-main"),
            (annex.id, "q-annex"),
        ]
        assert [card.in_words for card in cards] == [False, True]

    async def test_a_store_that_cannot_be_read_is_said(self) -> None:
        discussion = SimpleNamespace(id=uuid4(), runtime_id=uuid4())
        unread = CacheError(operation="hitl_pending", detail="unavailable")
        with (
            patch(f"{_GATEWAY}._discussions", AsyncMock(return_value=[discussion])),
            patch(_PENDING, AsyncMock(side_effect=unread)),
        ):
            with pytest.raises(CacheError):
                await resident_gateway.build_resident_gateway().waiting(uuid4())

    async def test_an_account_with_more_discussions_than_a_page_has_them_all_read(self) -> None:
        owner = uuid4()
        page = CONVERSATION_LIST_DEFAULT_LIMIT
        rows = [
            SimpleNamespace(user_id=owner, id=uuid4(), kind="secondary", revision=0, runtime_id=n)
            for n in (uuid4() for _ in range(page + 3))
        ]
        asked: list[tuple[int, int]] = []

        async def list_owned(_: UUID, *, limit: int, offset: int) -> tuple[list[Any], int]:
            asked.append((limit, offset))
            return rows[offset : offset + limit], len(rows)

        @asynccontextmanager
        async def session() -> AsyncIterator[MagicMock]:
            yield MagicMock()

        repository = MagicMock()
        repository.list_owned = list_owned
        with (
            patch(f"{_GATEWAY}.get_db_context", session),
            patch(f"{_GATEWAY}.ConversationCatalogueRepository", return_value=repository),
        ):
            found = await resident_gateway._discussions(owner)

        assert [ref.id for ref in found] == [row.id for row in rows]
        assert asked == [(page, 0), (page, page)]

    async def test_a_discussion_opened_between_two_pages_is_read_once(self) -> None:
        owner = uuid4()
        page = CONVERSATION_LIST_DEFAULT_LIMIT
        rows = [
            SimpleNamespace(user_id=owner, id=uuid4(), kind="secondary", revision=0, runtime_id=n)
            for n in (uuid4() for _ in range(page + 3))
        ]
        opened = SimpleNamespace(
            user_id=owner, id=uuid4(), kind="secondary", revision=0, runtime_id=uuid4()
        )

        async def list_owned(_: UUID, *, limit: int, offset: int) -> tuple[list[Any], int]:
            # The newest is listed first: opened after the first page, it shifts the others.
            now = rows if offset == 0 else [opened, *rows]
            return now[offset : offset + limit], len(now)

        @asynccontextmanager
        async def session() -> AsyncIterator[MagicMock]:
            yield MagicMock()

        repository = MagicMock()
        repository.list_owned = list_owned
        with (
            patch(f"{_GATEWAY}.get_db_context", session),
            patch(f"{_GATEWAY}.ConversationCatalogueRepository", return_value=repository),
        ):
            found = await resident_gateway._discussions(owner)

        # Its waiting card would otherwise be told twice, under the same id.
        assert [ref.id for ref in found] == [row.id for row in rows]
