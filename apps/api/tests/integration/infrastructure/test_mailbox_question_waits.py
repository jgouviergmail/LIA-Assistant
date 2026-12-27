"""Whether the account's discussion still waits for the question a run asked.

Read before a reply by e-mail resumes a question: the discussion is the account's Main, on
real PostgreSQL; the pending question is the agents' own door, replaced by a double that
records which discussion it was asked about.
"""

from __future__ import annotations

from uuid import UUID

import pytest
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession

from src.core.exceptions import CacheError
from src.domains.conversations.catalogue_service import ConversationCatalogueService
from src.infrastructure.scheduler import mailbox_turn_run
from src.infrastructure.scheduler.mailbox_turn_run import question_waits
from tests.helpers.lia_mailbox_bench import Bench

pytestmark = pytest.mark.integration


class _Pending:
    """The agents' read of a discussion's pending question, scripted."""

    def __init__(self, run_id: str | None = None, failure: Exception | None = None) -> None:
        self.run_id = run_id
        self.failure = failure
        self.asked: list[str] = []

    async def __call__(self, runtime_id: str) -> str | None:
        self.asked.append(runtime_id)
        if self.failure is not None:
            raise self.failure
        return self.run_id


@pytest.fixture
def bench(async_engine: AsyncEngine, committed_user_ids: list[UUID]) -> Bench:
    return Bench(async_engine, committed_user_ids)


async def _main_runtime(bench: Bench, owner: UUID) -> str:
    """The account's Main discussion, created as its first turn creates it."""
    # As the application's own sessions: a committed row is read without a new query.
    async with AsyncSession(bench.engine, expire_on_commit=False) as db:
        main = await ConversationCatalogueService(db).ensure_primary(owner)
    return str(main.runtime_id)


def _reads(monkeypatch: pytest.MonkeyPatch, pending: _Pending) -> _Pending:
    monkeypatch.setattr(mailbox_turn_run, "pending_run_id", pending)
    return pending


async def test_the_question_a_run_asked_waits_while_it_is_the_discussion_s_pending_one(
    bench: Bench, monkeypatch: pytest.MonkeyPatch
) -> None:
    owner = await bench.connect()
    runtime_id = await _main_runtime(bench, owner)
    pending = _reads(monkeypatch, _Pending("run-that-asked"))

    assert await question_waits(owner, "run-that-asked") is True
    # Asked of the account's own Main, the discussion a mailbox turn runs in.
    assert pending.asked == [runtime_id]


async def test_another_run_s_question_is_not_the_one_a_reply_answers(
    bench: Bench, monkeypatch: pytest.MonkeyPatch
) -> None:
    owner = await bench.connect()
    await _main_runtime(bench, owner)
    _reads(monkeypatch, _Pending("a-question-asked-in-the-app"))

    assert await question_waits(owner, "run-that-asked") is False


async def test_a_question_answered_elsewhere_no_longer_waits(
    bench: Bench, monkeypatch: pytest.MonkeyPatch
) -> None:
    owner = await bench.connect()
    await _main_runtime(bench, owner)
    _reads(monkeypatch, _Pending(None))

    assert await question_waits(owner, "run-that-asked") is False


async def test_an_account_with_no_discussion_waits_for_nothing(
    bench: Bench, monkeypatch: pytest.MonkeyPatch
) -> None:
    owner = await bench.connect()
    pending = _reads(monkeypatch, _Pending("run-that-asked"))

    assert await question_waits(owner, "run-that-asked") is False
    assert pending.asked == []


async def test_a_pending_question_that_cannot_be_read_is_never_read_as_none(
    bench: Bench, monkeypatch: pytest.MonkeyPatch
) -> None:
    owner = await bench.connect()
    await _main_runtime(bench, owner)
    _reads(monkeypatch, _Pending(failure=CacheError(operation="hitl_pending")))

    with pytest.raises(CacheError):
        await question_waits(owner, "run-that-asked")
