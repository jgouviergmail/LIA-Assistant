"""Journal history and activity aggregate the account while preserving dialogue boundaries.

The history the consolidation reads is the EXCHANGE history (ADR-416 amendment
2026-12-10): what was said over the last days, kept beyond a reset, read as one block
under a share of the slot's window.
"""

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from datetime import UTC, datetime, timedelta
from uuid import UUID, uuid4
from zoneinfo import ZoneInfo

import pytest
from sqlalchemy import delete, select, update
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession

from src.core.constants import JOURNAL_CONSOLIDATION_HISTORY_MESSAGE_MAX_CHARS
from src.core.conversation_target import ConversationKind
from src.domains.conversations.exchange_history_models import ExchangeAuthor, ExchangeRecord
from src.domains.conversations.models import Conversation, ConversationMessage
from src.domains.journals import conversation_sources
from src.domains.journals.constants import JOURNAL_TOKEN_PROXY_MODEL
from src.domains.users.models import User
from src.infrastructure.llm.providers.token_counter import OpenAITokenCounter
from tests.fixtures.learning_sources import Sources
from tests.fixtures.learning_sources import sources as sources
from tests.helpers.committed_users import commit_owner

pytestmark = pytest.mark.integration

_UTC = ZoneInfo("UTC")
#: Wide enough for every block of these tests: the share is told apart where a test is about it.
_ROOMY = 100_000


def _kept(
    owner: UUID,
    discussion: UUID,
    author: ExchangeAuthor,
    words: str,
    at: datetime,
    *,
    automated: bool = False,
    run_id: str | None = None,
    row_id: UUID | None = None,
    kind: str | None = None,
) -> ExchangeRecord:
    """One exchange as the archive door keeps it beside its message."""
    return ExchangeRecord(
        id=row_id or uuid4(),
        user_id=owner,
        message_id=uuid4(),
        conversation_id=discussion,
        run_id=run_id,
        author=author,
        kind=kind,
        automated=automated,
        words=words,
        written_at=at,
    )


@pytest.fixture
async def history(
    async_engine: AsyncEngine,
    sources: Sources,
    committed_user_ids: list[UUID],
    monkeypatch: pytest.MonkeyPatch,
) -> Sources:
    """Interleave two topics; a routine's turn, a hidden brief and a foreign row are never read."""
    foreign = await commit_owner(async_engine, committed_user_ids)
    owner = sources.main.owner_id
    now = datetime.now(UTC)
    person, lia = ExchangeAuthor.PERSON, ExchangeAuthor.LIA
    async with AsyncSession(async_engine) as db:
        db.add(
            Conversation(
                id=foreign, user_id=foreign, kind=ConversationKind.MAIN, runtime_id=foreign
            )
        )
        await db.flush()
        messages = [
            (sources.main.id, "user", "MAIN QUESTION", False),
            (sources.annex.id, "user", "ANNEX QUESTION", False),
            (sources.main.id, "assistant", "MAIN ANSWER", False),
            (sources.annex.id, "assistant", "ANNEX ANSWER", False),
            (sources.annex.id, "user", "HIDDEN BRIEF", True),
            (foreign, "user", "FOREIGN QUESTION", False),
        ]
        for index, (identity, role, content, hidden) in enumerate(messages):
            db.add(
                ConversationMessage(
                    conversation_id=identity,
                    role=role,
                    content=content,
                    hidden=hidden,
                    created_at=now - timedelta(minutes=len(messages) - index),
                )
            )
        # What the history keeps of the same exchanges: no hidden brief, and each
        # account's own. A routine replayed an instruction in the annex meanwhile.
        db.add_all(
            [
                _kept(owner, sources.main.id, person, "MAIN QUESTION", now - timedelta(minutes=6)),
                _kept(
                    owner, sources.annex.id, person, "ANNEX QUESTION", now - timedelta(minutes=5)
                ),
                _kept(owner, sources.main.id, lia, "MAIN ANSWER", now - timedelta(minutes=4)),
                _kept(owner, sources.annex.id, lia, "ANNEX ANSWER", now - timedelta(minutes=3)),
                _kept(
                    owner,
                    sources.annex.id,
                    person,
                    "ROUTINE INSTRUCTION",
                    now - timedelta(minutes=2),
                    automated=True,
                    run_id="run-routine",
                ),
                _kept(
                    owner,
                    sources.annex.id,
                    lia,
                    "ROUTINE ANSWER",
                    now - timedelta(minutes=1),
                    run_id="run-routine",
                ),
                _kept(foreign, foreign, person, "FOREIGN QUESTION", now - timedelta(minutes=1)),
            ]
        )
        await db.commit()

    @asynccontextmanager
    async def session() -> AsyncIterator[AsyncSession]:
        async with AsyncSession(async_engine) as db:
            yield db

    monkeypatch.setattr("src.domains.journals.conversation_sources.get_db_context", session)
    return sources


async def _block(
    owner: UUID, *, max_exchanges: int = 50, budget_tokens: int = _ROOMY
) -> conversation_sources.HistoryBlock:
    return await conversation_sources.load_conversation_history(
        owner, zone=_UTC, max_days=7, max_exchanges=max_exchanges, budget_tokens=budget_tokens
    )


async def _history(owner: UUID, *, max_exchanges: int = 50, budget_tokens: int = _ROOMY) -> str:
    return (await _block(owner, max_exchanges=max_exchanges, budget_tokens=budget_tokens)).text


async def _words_of(
    engine: AsyncEngine, block: conversation_sources.HistoryBlock
) -> dict[str, str]:
    """What each reference of a block names, read back from the history."""
    async with AsyncSession(engine) as db:
        result = await db.execute(
            select(ExchangeRecord.id, ExchangeRecord.words).where(
                ExchangeRecord.id.in_([cited.exchange_id for cited in block.refs.values()])
            )
        )
        rows: dict[UUID, str] = dict(result.tuples().all())
    return {ref: rows[cited.exchange_id] for ref, cited in block.refs.items()}


async def test_journal_history_has_one_global_limit_and_separates_topics(history: Sources) -> None:
    text = await _history(history.main.owner_id, max_exchanges=3)

    # The newest three of the four exchanges read; the routine's turn is left out, and said.
    assert "the past 7 days" in text
    assert "the 3 most recent of 4 exchanges" in text
    assert "2 more were replayed by routines" in text
    # A text shorter than the bound is read whole, and never said to be cut.
    assert "[excerpt cut]" not in text
    assert "MAIN QUESTION" not in text
    assert "ROUTINE INSTRUCTION" not in text and "ROUTINE ANSWER" not in text
    assert "HIDDEN BRIEF" not in text and "FOREIGN QUESTION" not in text
    assert text.count("ANNEX QUESTION") == text.count("ANNEX ANSWER") == 1
    assert text.count("MAIN ANSWER") == 1
    assert "PERSON [x1]: ANNEX QUESTION" in text and "LIA: ANNEX ANSWER" in text
    # Each block belongs to one discussion, even when timestamps interleave.
    assert str(history.main.id) in text and str(history.annex.id) in text
    assert text.index("ANNEX QUESTION") < text.index("ANNEX ANSWER")
    assert not text.index("ANNEX QUESTION") < text.index("MAIN ANSWER") < text.index("ANNEX ANSWER")


async def test_the_block_survives_the_reset_of_its_discussions(
    async_engine: AsyncEngine, history: Sources
) -> None:
    """What a reset removes from the archive, the history still holds: the block reads it."""
    async with AsyncSession(async_engine) as db:
        await db.execute(
            delete(ConversationMessage).where(
                ConversationMessage.conversation_id.in_([history.main.id, history.annex.id])
            )
        )
        await db.commit()

    text = await _history(history.main.owner_id)

    assert "the 4 most recent of 4 exchanges" in text
    assert "MAIN QUESTION" in text and "ANNEX ANSWER" in text


async def test_a_share_of_the_window_keeps_the_newest_exchanges_that_fit_and_says_the_cut(
    async_engine: AsyncEngine, history: Sources
) -> None:
    whole = await _history(history.main.owner_id)
    counter = OpenAITokenCounter()
    # One token short of the whole block: the oldest exchange no longer fits.
    budget = counter.count(whole, JOURNAL_TOKEN_PROXY_MODEL) - 1

    block = await _block(history.main.owner_id, budget_tokens=budget)
    text = block.text

    assert counter.count(text, JOURNAL_TOKEN_PROXY_MODEL) <= budget
    assert "the 3 most recent of 4 exchanges" in text
    assert "MAIN QUESTION" not in text and "ANNEX ANSWER" in text
    # A reference names only a line the block SHOWS.
    assert await _words_of(async_engine, block) == {"x1": "ANNEX QUESTION"}
    # A share too small for a single exchange gives no block, rather than a header alone.
    empty = await _block(history.main.owner_id, budget_tokens=5)
    assert (empty.text, empty.refs) == ("", {})


async def test_the_person_s_lines_carry_references_and_lia_s_none(
    async_engine: AsyncEngine, history: Sources
) -> None:
    """A recurrence cites what the PERSON said: LIA's own words prove nothing of them."""
    block = await _block(history.main.owner_id)

    # The main discussion reads first: its first exchange is the oldest.
    assert "PERSON [x1]: MAIN QUESTION" in block.text
    assert "PERSON [x2]: ANNEX QUESTION" in block.text
    assert "LIA: MAIN ANSWER" in block.text and "LIA: ANNEX ANSWER" in block.text
    assert block.text.index("[x1]") < block.text.index("[x2]")
    assert await _words_of(async_engine, block) == {"x1": "MAIN QUESTION", "x2": "ANNEX QUESTION"}


async def test_every_line_is_dated_in_the_person_s_own_time(history: Sources) -> None:
    """Kiritimati is UTC+14: an exchange said now reads as said tomorrow morning there."""
    zone = ZoneInfo("Pacific/Kiritimati")
    there = datetime.now(UTC).astimezone(zone)

    block = await conversation_sources.load_conversation_history(
        history.main.owner_id, zone=zone, max_days=7, max_exchanges=50, budget_tokens=_ROOMY
    )
    text = block.text

    assert "Pacific/Kiritimati" in text
    assert f"{there.day:02d} " in text.split("ANNEX ANSWER")[0].splitlines()[-1]


async def test_a_history_switched_off_gives_no_block(
    async_engine: AsyncEngine, history: Sources
) -> None:
    async with AsyncSession(async_engine) as db:
        await db.execute(
            update(User)
            .where(User.id == history.main.owner_id)
            .values(exchange_history_enabled=False)
        )
        await db.commit()

    assert await _history(history.main.owner_id) == ""


async def test_usage_counts_visible_human_messages_from_every_discussion(history: Sources) -> None:
    text = await conversation_sources.build_usage_patterns_section(history.main.owner_id)
    assert "User messages: 2." in text


async def test_the_block_publishes_text_cuts_and_orders_tied_dates_by_id(
    async_engine: AsyncEngine, history: Sources
) -> None:
    low, high = sorted((uuid4(), uuid4()))
    cap = JOURNAL_CONSOLIDATION_HISTORY_MESSAGE_MAX_CHARS
    now = datetime.now(UTC)
    owner = history.main.owner_id
    async with AsyncSession(async_engine) as db:
        db.add_all(
            [
                _kept(owner, history.main.id, ExchangeAuthor.PERSON, "Older tie", now, row_id=low),
                _kept(
                    owner,
                    history.annex.id,
                    ExchangeAuthor.LIA,
                    "x" * (cap + 5),
                    now,
                    row_id=high,
                ),
            ]
        )
        await db.commit()

    result = await _history(owner, max_exchanges=1)

    assert "the 1 most recent of 6 exchanges" in result
    assert f"each text limited to {cap} characters" in result
    assert "Older tie" not in result
    assert "x" * cap in result and "x" * (cap + 1) not in result
    # The mark follows the words after a space, never glued to them.
    assert f"{'x' * cap} [excerpt cut]" in result


async def test_what_lia_said_on_its_own_is_named_with_its_kind(
    async_engine: AsyncEngine, history: Sources
) -> None:
    """A reminder LIA sent is LIA's words too, but not an answer: the line says which."""
    owner = history.main.owner_id
    async with AsyncSession(async_engine) as db:
        db.add(
            _kept(
                owner,
                history.main.id,
                ExchangeAuthor.LIA,
                "Time to water the plants",
                datetime.now(UTC),
                kind="reminder",
            )
        )
        await db.commit()

    text = await _history(owner)

    assert "LIA (on its own, reminder): Time to water the plants" in text
    assert "LIA: MAIN ANSWER" in text


async def test_only_the_period_is_read_and_an_empty_one_gives_no_block(
    async_engine: AsyncEngine, history: Sources, committed_user_ids: list[UUID]
) -> None:
    """What was said before the period is not read; a period with nothing said is no block."""
    owner = await commit_owner(async_engine, committed_user_ids)
    discussion = uuid4()
    now = datetime.now(UTC)
    async with AsyncSession(async_engine) as db:
        db.add(_kept(owner, discussion, ExchangeAuthor.PERSON, "Long ago", now - timedelta(days=8)))
        await db.commit()

    assert await _history(owner) == ""

    async with AsyncSession(async_engine) as db:
        db.add(_kept(owner, discussion, ExchangeAuthor.PERSON, "Lately", now - timedelta(days=6)))
        await db.commit()

    text = await _history(owner)
    assert "Lately" in text and "Long ago" not in text
    assert "the 1 most recent of 1 exchanges" in text


async def test_unreadable_history_is_not_reported_as_empty(
    history: Sources, monkeypatch: pytest.MonkeyPatch
) -> None:
    @asynccontextmanager
    async def failed_session() -> AsyncIterator[AsyncSession]:
        raise SQLAlchemyError("Injected read failure")
        yield  # pragma: no cover - makes the failure a context-manager entry

    monkeypatch.setattr("src.domains.journals.conversation_sources.get_db_context", failed_session)
    block = await _block(history.main.owner_id, max_exchanges=3)
    assert "unavailable" in block.text.lower()
    # A history that could not be read shows no line, so nothing may be cited from it.
    assert block.refs == {}
    usage = await conversation_sources.build_usage_patterns_section(history.main.owner_id)
    assert "unavailable" in usage.lower()
