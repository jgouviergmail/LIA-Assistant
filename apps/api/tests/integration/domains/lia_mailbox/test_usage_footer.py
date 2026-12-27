"""An e-mail's footer reads its run's own cost row — on real PostgreSQL.

The row is the one the chat's bubble reads; the read is held to the account, so a run id
known to somebody else tells them nothing.
"""

from __future__ import annotations

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from contextvars import ContextVar
from dataclasses import dataclass
from decimal import Decimal
from uuid import UUID, uuid4

import pytest
from sqlalchemy.ext.asyncio import AsyncSession

from src.core.field_names import (
    FIELD_COST_EUR,
    FIELD_GOOGLE_API_COST_EUR,
    FIELD_GOOGLE_API_REQUESTS,
    FIELD_IMAGE_GENERATION_COST_EUR,
    FIELD_IMAGE_GENERATION_REQUESTS,
    FIELD_MESSAGE_COUNT,
    FIELD_TOKENS_CACHE,
    FIELD_TOKENS_IN,
    FIELD_TOKENS_OUT,
    FIELD_TTS_COST_EUR,
)
from src.domains.chat.models import MessageTokenSummary
from src.domains.lia_mailbox import usage_footer
from src.domains.lia_mailbox.usage_footer import UsageSentence, footer_at_send, footer_of_run
from src.domains.users.models import User

pytestmark = pytest.mark.integration

_ANSWER = UsageSentence.ANSWER


@pytest.fixture(autouse=True)
def _on_the_test_s_session(async_session: AsyncSession, monkeypatch: pytest.MonkeyPatch) -> None:
    """The footer's own short session is this test's: its rows are never committed."""

    @asynccontextmanager
    async def session() -> AsyncIterator[AsyncSession]:
        yield async_session

    monkeypatch.setattr(usage_footer, "get_db_context", session)


async def _cost_row(db: AsyncSession, user_id: UUID, run_id: str, **costs: Decimal) -> None:
    db.add(
        MessageTokenSummary(
            user_id=user_id,
            session_id=f"lia_mailbox_{user_id}",
            run_id=run_id,
            total_prompt_tokens=12_345,
            total_completion_tokens=678,
            total_cached_tokens=0,
            total_cost_eur=Decimal("0.004000"),
            **costs,
        )
    )
    await db.flush()


async def test_the_footer_states_what_its_run_cost(
    async_session: AsyncSession, test_user: User
) -> None:
    await _cost_row(async_session, test_user.id, "run-1")

    footer = await footer_of_run(test_user.id, "run-1", language="fr", sentence=_ANSWER)

    assert footer == (
        "Cette réponse a consommé 12\u00a0345 tokens en entrée et 678 en sortie, pour 0,0040\u00a0€."
    )


async def test_a_notification_s_footer_states_its_run_s_row_as_a_message_s(
    async_session: AsyncSession, test_user: User
) -> None:
    # A reminder, a routine's result, a discussion's opening: billed before they leave.
    await _cost_row(async_session, test_user.id, "run-1")

    footer = await footer_of_run(
        test_user.id, "run-1", language="fr", sentence=UsageSentence.MESSAGE
    )

    assert footer == (
        "Ce message a consommé 12\u00a0345 tokens en entrée et 678 en sortie, pour 0,0040\u00a0€."
    )


async def test_the_cost_is_everything_the_run_was_billed(
    async_session: AsyncSession, test_user: User
) -> None:
    # The model, a Maps call and a spoken sentence: one figure, the chat's own.
    await _cost_row(
        async_session,
        test_user.id,
        "run-1",
        google_api_cost_eur=Decimal("0.010000"),
        tts_cost_eur=Decimal("0.000500"),
    )

    footer = await footer_of_run(test_user.id, "run-1", language="fr", sentence=_ANSWER)

    assert "0,0145\u00a0€" in (footer or "")


async def test_a_question_s_footer_says_its_turn_is_not_over(
    async_session: AsyncSession, test_user: User
) -> None:
    await _cost_row(async_session, test_user.id, "run-1")

    footer = await footer_of_run(
        test_user.id, "run-1", language="en", sentence=UsageSentence.TURN_AT_SEND
    )

    assert footer is not None and footer.startswith("Consumption of the turn when this was sent")
    assert "12,345 input tokens" in footer and "€0.0040" in footer


async def test_another_account_s_run_is_never_read(
    async_session: AsyncSession, test_user: User
) -> None:
    await _cost_row(async_session, uuid4(), "run-1")

    assert await footer_of_run(test_user.id, "run-1", language="fr", sentence=_ANSWER) is None


@pytest.mark.parametrize("sentence", list(UsageSentence))
async def test_a_run_that_left_no_cost_row_has_no_footer(
    test_user: User, sentence: UsageSentence
) -> None:
    assert (
        await footer_of_run(test_user.id, "run-unknown", language="fr", sentence=sentence) is None
    )


# --- an e-mail a tool sends INSIDE its turn -----------------------------------------------


@dataclass
class _Tracker:
    """The running turn's accounting, as far as a footer reads it."""

    run_id: str
    held: dict[str, int | float]

    def get_summary(self) -> dict[str, int | float]:
        return dict(self.held)


def _held(
    tokens_in: int = 0,
    tokens_out: int = 0,
    model: float = 0.0,
    maps: float = 0.0,
    images: float = 0.0,
    speech: float = 0.0,
) -> dict[str, int | float]:
    """What a tracker holds since its last commit, in the chat's own vocabulary."""
    return {
        FIELD_TOKENS_IN: tokens_in,
        FIELD_TOKENS_OUT: tokens_out,
        FIELD_TOKENS_CACHE: 0,
        FIELD_COST_EUR: model,
        FIELD_MESSAGE_COUNT: 1,
        FIELD_GOOGLE_API_REQUESTS: 0,
        FIELD_GOOGLE_API_COST_EUR: maps,
        FIELD_IMAGE_GENERATION_REQUESTS: 0,
        FIELD_IMAGE_GENERATION_COST_EUR: images,
        FIELD_TTS_COST_EUR: speech,
    }


@pytest.fixture
def turn(monkeypatch: pytest.MonkeyPatch) -> ContextVar[_Tracker | None]:
    """The ambient tracker of the turn a tool runs in; none until a test sets one."""
    ambient: ContextVar[_Tracker | None] = ContextVar("turn_tracker", default=None)
    monkeypatch.setattr(usage_footer, "current_tracker", ambient)
    return ambient


async def test_an_email_sent_inside_a_turn_states_what_the_turn_had_consumed_by_then(
    turn: ContextVar[_Tracker | None], test_user: User
) -> None:
    turn.set(_Tracker("run-1", _held(1_200, 34, model=0.0042)))

    footer = await footer_at_send(test_user.id, language="fr")

    assert footer == (
        "Consommation du tour à l'envoi\u00a0: 1\u00a0200 tokens en entrée, 34 en sortie, "
        "0,0042\u00a0€. Le tour n'était pas terminé quand cet e-mail est parti\u00a0: son total "
        "final peut être plus élevé."
    )


async def test_what_the_turn_already_committed_counts_with_what_it_still_holds(
    turn: ContextVar[_Tracker | None], async_session: AsyncSession, test_user: User
) -> None:
    # A turn resumed after a question: its first part is on its cost row already.
    await _cost_row(async_session, test_user.id, "run-1")
    turn.set(_Tracker("run-1", _held(100, 10, model=0.001)))

    footer = await footer_at_send(test_user.id, language="fr")

    assert footer is not None
    assert "12\u00a0445 tokens en entrée, 688 en sortie, 0,0050\u00a0€" in footer


async def test_the_live_cost_is_everything_the_turn_is_billed(
    turn: ContextVar[_Tracker | None], test_user: User
) -> None:
    turn.set(_Tracker("run-1", _held(10, 5, model=0.001, maps=0.01, images=0.02, speech=0.0005)))

    assert "0,0315\u00a0€" in (await footer_at_send(test_user.id, language="fr") or "")


async def test_another_account_s_committed_row_is_not_added(
    turn: ContextVar[_Tracker | None], async_session: AsyncSession, test_user: User
) -> None:
    await _cost_row(async_session, uuid4(), "run-1")
    turn.set(_Tracker("run-1", _held(100, 10, model=0.001)))

    footer = await footer_at_send(test_user.id, language="fr")

    assert footer is not None and "100 tokens en entrée, 10 en sortie, 0,0010\u00a0€" in footer


async def test_outside_a_tracked_turn_there_is_no_footer(
    turn: ContextVar[_Tracker | None], test_user: User
) -> None:
    assert await footer_at_send(test_user.id, language="fr") is None


async def test_a_turn_that_has_consumed_nothing_yet_states_nothing(
    turn: ContextVar[_Tracker | None], test_user: User
) -> None:
    turn.set(_Tracker("run-1", _held()))

    assert await footer_at_send(test_user.id, language="fr") is None
