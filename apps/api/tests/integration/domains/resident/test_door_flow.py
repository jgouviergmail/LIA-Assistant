"""The resident's door, end to end on PostgreSQL and Redis: the real admission, a stubbed graph.

Only the graph's body is substituted (``tests/helpers/resident_turns.py``). The admission,
the execution's close, the discussions, the question store and the door are production code
— and so is what reads a card's answer: the stubbed body hands the decision it receives to
the turn's own builder (``build_structured_decision``), against the question the store
really holds.

What the body then does with a confirmed draft (the executor, the effect) is not played here:
``test_session_flow.py`` runs it inside a session.
"""

from __future__ import annotations

import asyncio
from collections.abc import AsyncGenerator, AsyncIterator
from dataclasses import dataclass, field
from typing import Any
from uuid import UUID, uuid4

import pytest
import pytest_asyncio
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession

from src.core.conversation_selection import ConversationSelection
from src.core.conversation_target import ConversationRef
from src.core.run_authority import current_run_authority
from src.domains.agents.api.hitl_pending import hitl_stale_chunks
from src.domains.agents.api.resident_scope import current_resident_session
from src.domains.agents.api.run_origin import AnswerSurface, answer_surface
from src.domains.agents.api.schemas import ChatStreamChunk
from src.domains.agents.services.orchestration.approval_decision import (
    HitlDecisionStaleError,
    build_structured_decision,
)
from src.domains.conversations.catalogue_schemas import ConversationCreateRequest
from src.domains.conversations.catalogue_service import ConversationCatalogueService
from src.infrastructure.resident.assistant_gateway import (
    CardAction,
    CardAnswer,
    DiscussionRef,
    ResidentAssistantGateway,
    ResidentTurn,
    TurnOutcome,
    TurnReading,
)
from src.infrastructure.streaming import run_admission
from tests.helpers.resident_turns import (
    answer_given,
    card_asked,
    commit_holder,
    door_over,
    question_store,
)

pytestmark = [pytest.mark.integration, pytest.mark.asyncio]


@dataclass
class _Card:
    """A draft the stubbed body asks to confirm, as the streaming service leaves it."""

    question_id: str
    draft_id: str

    def request(self) -> dict[str, Any]:
        return {
            "type": "draft_critique",
            "draft_id": self.draft_id,
            "draft_type": "reminder_delete",
            "draft_content": {"reminder_id": self.draft_id},
            "tool_name": "delete_lia_reminder_tool",
        }


@dataclass
class _Graph:
    """The stubbed graph body: what it was called with, what it asks, what it resumes on."""

    engine: AsyncEngine
    calls: list[dict[str, Any]] = field(default_factory=list)
    #: What each resumed turn's decision became, through the turn's own builder.
    resumed: list[dict[str, Any]] = field(default_factory=list)
    #: The cards the body asks, in order: one per turn until none is left.
    asks: list[_Card] = field(default_factory=list)
    gate: asyncio.Event | None = None
    started: asyncio.Event = field(default_factory=asyncio.Event)

    async def body(self, *args: Any, **kwargs: Any) -> AsyncGenerator[ChatStreamChunk]:
        authority = current_run_authority()
        assert authority is not None
        target: ConversationRef = kwargs["target"]
        run_id: str = kwargs["run_id"]
        decision = kwargs.get("hitl_decision")
        self.calls.append(
            {
                "user_message": args[0],
                "user_display_mode": args[11],
                "is_automated_source": args[13],
                "original_run_id": args[6],
                "target": target,
                "run_id": run_id,
                "hitl_decision": decision,
                "surface": answer_surface(),
                "session": current_resident_session(),
            }
        )
        self.started.set()
        if self.gate is not None:
            await self.gate.wait()
        if decision is not None:
            # The turn's own door for a card's answer, against the question really stored.
            try:
                payload = await build_structured_decision(decision, target.runtime_id, run_id)
            except HitlDecisionStaleError:
                for stale in hitl_stale_chunks("fr"):
                    yield stale
                return
            self.resumed.append(payload)
            await (await question_store()).clear_interrupt(str(target.runtime_id))
        if self.asks:
            card = self.asks.pop(0)
            asked = await card_asked(
                target,
                run_id,
                card.request(),
                question_id=card.question_id,
                question="Rappel « arroser »<br/>**Supprimer** ce rappel ?",
            )
            for chunk in asked:
                yield chunk
            return
        for chunk in await answer_given(self.engine, target, run_id, "**C'est fait.**"):
            yield chunk


@dataclass
class _Door:
    gateway: ResidentAssistantGateway
    graph: _Graph
    owner: UUID
    session_id: UUID = field(default_factory=uuid4)

    async def say(
        self,
        text: str,
        *,
        discussion: DiscussionRef | None = None,
        answer: CardAnswer | None = None,
    ) -> TurnReading:
        return await self.gateway.speak(
            ResidentTurn(
                user_id=self.owner,
                session_id=self.session_id,
                discussion=discussion,
                text=text,
                answer=answer,
            )
        )


@pytest_asyncio.fixture
async def door(
    async_engine: AsyncEngine,
    committed_user_ids: list[UUID],
    monkeypatch: pytest.MonkeyPatch,
) -> AsyncIterator[_Door]:
    graph = _Graph(engine=async_engine)
    gateway = door_over(graph.body, engine=async_engine, monkeypatch=monkeypatch)
    yield _Door(gateway, graph, await commit_holder(async_engine, committed_user_ids))


async def _main(door: _Door, engine: AsyncEngine) -> ConversationRef:
    # As the application composes its sessions: a row stays readable after its commit.
    async with AsyncSession(engine, expire_on_commit=False) as db:
        target = await ConversationCatalogueService(db).resolve_target(
            door.owner, ConversationSelection(), create_primary=True
        )
        await db.commit()
    assert target is not None
    return target


async def test_the_holder_says_something_and_reads_the_answer_in_plain_text(door: _Door) -> None:
    reading = await door.say("Bonjour")

    assert (reading.outcome, reading.text, reading.ran) == (
        TurnOutcome.ANSWERED,
        "C'est fait.",
        True,
    )
    call = door.graph.calls[0]
    assert call["surface"] is AnswerSurface.RESIDENT and call["session"] == door.session_id
    assert (call["is_automated_source"], call["user_display_mode"]) == (False, "markdown")
    assert reading.run_id == call["run_id"]
    assert await door.gateway.waiting(door.owner) == ()


async def test_a_card_is_received_then_confirmed(door: _Door) -> None:
    door.graph.asks = [_Card("q-1", "d-1")]

    asked = await door.say("Supprime mon rappel d'arrosage")

    card = asked.card
    assert asked.outcome is TurnOutcome.ASKED and card is not None
    assert (card.question_id, card.kind) == ("q-1", "draft_critique")
    assert card.question == "Rappel « arroser »\nSupprimer ce rappel ?"
    assert CardAction.CONFIRM in card.answers and card.in_words is False
    # What waits is read the same from the store.
    assert await door.gateway.waiting(door.owner) == (card,)

    confirmed = await door.say("Confirmer", answer=CardAnswer("q-1", CardAction.CONFIRM))

    assert confirmed.outcome is TurnOutcome.ANSWERED
    assert door.graph.resumed == [{"action": "confirm", "draft_id": "d-1"}]
    # The answer resumed the run that asked.
    assert door.graph.calls[1]["original_run_id"] == door.graph.calls[0]["run_id"]
    assert door.graph.calls[1]["run_id"] == door.graph.calls[0]["run_id"]
    assert await door.gateway.waiting(door.owner) == ()


async def test_a_card_is_cancelled(door: _Door) -> None:
    door.graph.asks = [_Card("q-1", "d-1")]
    await door.say("Supprime mon rappel d'arrosage")

    cancelled = await door.say("Annuler", answer=CardAnswer("q-1", CardAction.CANCEL))

    assert cancelled.outcome is TurnOutcome.ANSWERED
    assert door.graph.resumed[0]["action"] == "cancel"
    assert door.graph.resumed[0]["draft_id"] == "d-1"


async def test_a_card_is_sent_back_with_instructions(door: _Door) -> None:
    door.graph.asks = [_Card("q-1", "d-1"), _Card("q-2", "d-1")]
    await door.say("Supprime mon rappel d'arrosage")

    edited = await door.say(
        "Plutôt celui de jeudi",
        answer=CardAnswer("q-1", CardAction.EDIT, instructions="Plutôt celui de jeudi"),
    )

    # The draft comes back changed, as a card of its own.
    assert edited.outcome is TurnOutcome.ASKED and edited.card is not None
    assert edited.card.question_id == "q-2"
    assert door.graph.resumed == [
        {"action": "edit", "draft_id": "d-1", "modification_instructions": "Plutôt celui de jeudi"}
    ]


async def test_two_drafts_are_answered_one_after_the_other(door: _Door) -> None:
    door.graph.asks = [_Card("q-1", "d-1"), _Card("q-2", "d-2")]
    first = await door.say("Supprime mes deux rappels")
    assert first.card is not None and first.card.question_id == "q-1"

    second = await door.say("Confirmer", answer=CardAnswer("q-1", CardAction.CONFIRM))
    assert second.outcome is TurnOutcome.ASKED and second.card is not None
    assert second.card.question_id == "q-2"

    done = await door.say("Confirmer", answer=CardAnswer("q-2", CardAction.CONFIRM))

    assert done.outcome is TurnOutcome.ANSWERED
    assert [payload["draft_id"] for payload in door.graph.resumed] == ["d-1", "d-2"]


async def test_words_are_refused_while_a_card_waits(door: _Door) -> None:
    door.graph.asks = [_Card("q-1", "d-1")]
    await door.say("Supprime mon rappel d'arrosage")

    reading = await door.say("Et quel temps fera-t-il ?")

    assert reading.outcome is TurnOutcome.QUESTION_WAITS and reading.ran is False
    assert reading.card is not None and reading.card.question_id == "q-1"
    assert len(door.graph.calls) == 1


async def test_an_answer_to_another_card_than_the_one_waiting_runs_nothing(door: _Door) -> None:
    door.graph.asks = [_Card("q-1", "d-1")]
    await door.say("Supprime mon rappel d'arrosage")

    reading = await door.say("Confirmer", answer=CardAnswer("q-0", CardAction.CONFIRM))

    assert (reading.outcome, reading.ran) == (TurnOutcome.STALE, False)
    assert len(door.graph.calls) == 1 and door.graph.resumed == []
    # The card that waits still waits.
    assert [card.question_id for card in await door.gateway.waiting(door.owner)] == ["q-1"]


async def test_an_answer_to_a_card_answered_elsewhere_runs_nothing(
    door: _Door, async_engine: AsyncEngine
) -> None:
    door.graph.asks = [_Card("q-1", "d-1")]
    await door.say("Supprime mon rappel d'arrosage")
    main = await _main(door, async_engine)
    # Another turn of the account answers it: the store is written under an execution.
    async with run_admission.execution_for_turn(
        door.owner, target=main, admission=None, run_id=str(uuid4()), language="fr"
    ):
        await (await question_store()).clear_interrupt(str(main.runtime_id))

    reading = await door.say("Confirmer", answer=CardAnswer("q-1", CardAction.CONFIRM))

    assert (reading.outcome, reading.ran) == (TurnOutcome.STALE, False)
    assert len(door.graph.calls) == 1


async def test_a_busy_account_is_said_and_nothing_runs(
    door: _Door, async_engine: AsyncEngine
) -> None:
    main = await _main(door, async_engine)

    async with run_admission.execution_for_turn(
        door.owner, target=main, admission=None, run_id=str(uuid4()), language="fr"
    ):
        reading = await door.say("Bonjour")

    assert (reading.outcome, reading.ran, door.graph.calls) == (TurnOutcome.BUSY, False, [])
    # Once the account is free the same words run.
    assert (await door.say("Bonjour")).outcome is TurnOutcome.ANSWERED


async def test_a_discussion_read_before_its_reset_or_removal_is_said_changed(
    door: _Door, async_engine: AsyncEngine
) -> None:
    main = await _main(door, async_engine)

    reset = await door.say("Bonjour", discussion=DiscussionRef(main.id, main.revision + 1))
    removed = await door.say("Bonjour", discussion=DiscussionRef(uuid4(), 0))

    assert (reset.outcome, removed.outcome) == (TurnOutcome.CHANGED, TurnOutcome.CHANGED)
    assert door.graph.calls == []


async def test_an_annex_is_a_discussion_of_its_own(door: _Door, async_engine: AsyncEngine) -> None:
    main = await _main(door, async_engine)
    async with AsyncSession(async_engine, expire_on_commit=False) as db:
        created = await ConversationCatalogueService(db).create_secondary(
            door.owner, ConversationCreateRequest(request_id=uuid4(), title="Jardin")
        )
        await db.commit()
    annex = DiscussionRef(created.conversation.id, created.conversation.revision)
    door.graph.asks = [_Card("q-annex", "d-9")]

    asked = await door.say("Supprime le rappel du jardin", discussion=annex)

    assert asked.card is not None and asked.card.conversation_id == annex.conversation_id
    assert door.graph.calls[0]["target"].id == annex.conversation_id
    # The card waits in the annex alone: the main discussion still takes words.
    assert [card.conversation_id for card in await door.gateway.waiting(door.owner)] == [
        annex.conversation_id
    ]
    in_main = await door.say("Bonjour", discussion=DiscussionRef(main.id, main.revision))
    assert in_main.outcome is TurnOutcome.ANSWERED


async def test_a_cancelled_caller_leaves_the_account_free(door: _Door) -> None:
    door.graph.gate = asyncio.Event()
    asked = asyncio.create_task(door.say("Cherche longtemps"))
    await asyncio.wait_for(door.graph.started.wait(), timeout=10)

    asked.cancel()
    with pytest.raises(asyncio.CancelledError):
        await asked

    # The turn was joined: its execution is closed, and the next one is admitted at once.
    door.graph.gate = None
    assert (await door.say("Bonjour")).outcome is TurnOutcome.ANSWERED
