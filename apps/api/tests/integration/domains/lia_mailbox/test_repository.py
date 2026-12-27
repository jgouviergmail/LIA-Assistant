"""The ledger of LIA's own mailbox, on real PostgreSQL.

One row per e-mail that arrived, one per e-mail LIA sent — ids, instants and outcomes,
never a word of either. What only the database can prove is here: an e-mail is recorded
once whatever arrives twice, a turn is claimed by ONE worker and settled only by the
claim that holds it, a worker that died holding a turn leaves it failed and never
replayed, and deleting what LIA sent keeps the e-mail that answered it.
"""

from __future__ import annotations

from collections.abc import AsyncIterator
from datetime import UTC, datetime, timedelta
from uuid import UUID, uuid4

import pytest
from sqlalchemy import delete, select, text
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession

from src.core.config import settings
from src.core.orphan_work import OrphanWork
from src.core.worker_identity import WORKER_BOOT_ID
from src.domains.lia_mailbox import repository as repository_module
from src.domains.lia_mailbox.models import (
    LiaMailboxMessage,
    LiaMailboxSent,
    ReceivedStatus,
    SentKind,
    SentStatus,
)
from src.domains.lia_mailbox.repository import (
    LiaMailboxMessageRepository,
    LiaMailboxSentRepository,
    release_dead_turns,
)
from src.domains.users.models import User
from src.infrastructure.observability.metrics_conversation_lifecycle import (
    lia_orphan_work_recovered_total,
)
from tests.fixtures.worker_liveness import attester as attester
from tests.fixtures.worker_liveness import database_url_of, living
from tests.helpers.committed_users import commit_owner

pytestmark = pytest.mark.integration

NOW = datetime(2026, 12, 23, 9, 0, tzinfo=UTC)


def _minutes(count: int) -> datetime:
    return NOW + timedelta(minutes=count)


async def _received(
    db: AsyncSession,
    user_id: UUID,
    gmail_id: str,
    *,
    status: ReceivedStatus = ReceivedStatus.PENDING,
    reason: str | None = None,
    at: datetime = NOW,
    answers_sent_id: UUID | None = None,
) -> bool:
    return await LiaMailboxMessageRepository(db).record_received(
        user_id,
        gmail_message_id=gmail_id,
        gmail_thread_id=f"thread-of-{gmail_id}",
        received_at=at,
        status=status,
        reason=reason,
        answers_sent_id=answers_sent_id,
        now=at,
    )


async def _row(db: AsyncSession, user_id: UUID, gmail_id: str) -> LiaMailboxMessage:
    row = await db.scalar(
        select(LiaMailboxMessage)
        .where(LiaMailboxMessage.user_id == user_id, LiaMailboxMessage.gmail_message_id == gmail_id)
        .execution_options(populate_existing=True)
    )
    assert row is not None
    return row


# --- what arrived -----------------------------------------------------------------


async def test_an_email_is_recorded_once_whatever_arrives_twice(
    async_session: AsyncSession, test_user: User
) -> None:
    assert await _received(async_session, test_user.id, "m1") is True
    # The history named it again (an overlapping read): the first judgement stands.
    assert (
        await _received(
            async_session,
            test_user.id,
            "m1",
            status=ReceivedStatus.DISCARDED,
            reason="other_sender",
        )
        is False
    )

    row = await _row(async_session, test_user.id, "m1")
    assert row.status is ReceivedStatus.PENDING and row.reason is None
    assert row.settled_at is None


async def test_what_is_set_aside_is_settled_as_it_is_recorded(
    async_session: AsyncSession, test_user: User
) -> None:
    await _received(
        async_session, test_user.id, "m1", status=ReceivedStatus.DISCARDED, reason="other_sender"
    )

    row = await _row(async_session, test_user.id, "m1")
    assert row.status is ReceivedStatus.DISCARDED and row.reason == "other_sender"
    assert row.settled_at == NOW and row.trashed_at is None


async def test_the_emails_already_recorded_are_told_among_the_persons_own(
    async_session: AsyncSession, test_user: User
) -> None:
    await _received(async_session, test_user.id, "m1")
    await _received(
        async_session, test_user.id, "m2", status=ReceivedStatus.DISCARDED, reason="other_sender"
    )
    someone_else = User(email="other@example.com", hashed_password="x", is_active=True)
    async_session.add(someone_else)
    await async_session.flush()
    await _received(async_session, someone_else.id, "m3")
    await _received(async_session, test_user.id, "not-listed")
    messages = LiaMailboxMessageRepository(async_session)

    # The provider's ids are a mailbox's own: another account's row says nothing here —
    # and only what the read listed is answered, never the account's whole ledger.
    assert await messages.known_ids(test_user.id, ["m1", "m2", "m3", "m4"]) == {"m1", "m2"}
    assert await messages.known_ids(test_user.id, []) == set()


async def test_a_listing_longer_than_a_statement_has_parameters_is_asked_all_the_same(
    async_session: AsyncSession, test_user: User
) -> None:
    await _received(async_session, test_user.id, "m1")
    await _received(async_session, test_user.id, "m39999")
    messages = LiaMailboxMessageRepository(async_session)
    # More ids than the driver binds as separate parameters (32 767): a flood's listing.
    listed = [f"m{number}" for number in range(40_000)]

    assert await messages.known_ids(test_user.id, listed) == {"m1", "m39999"}


async def test_the_oldest_waiting_email_is_claimed_first_and_only_once(
    async_session: AsyncSession, test_user: User
) -> None:
    await _received(async_session, test_user.id, "later", at=_minutes(5))
    await _received(async_session, test_user.id, "first", at=_minutes(1))
    await _received(
        async_session,
        test_user.id,
        "not-theirs",
        status=ReceivedStatus.DISCARDED,
        reason="other_sender",
        at=_minutes(0),
    )
    messages = LiaMailboxMessageRepository(async_session)
    token = uuid4()

    claimed = await messages.claim_next(test_user.id, token=token, now=_minutes(6))

    assert claimed is not None and claimed.gmail_message_id == "first"
    row = await _row(async_session, test_user.id, "first")
    assert row.status is ReceivedStatus.RUNNING
    assert row.claim_token == token and row.claimed_at == _minutes(6)
    assert row.worker_boot_id == WORKER_BOOT_ID
    # Nothing attests this process's boot here: the claim says so, and no worker may
    # ever free it on the server's word.
    assert row.liveness_attested is False


async def test_two_workers_never_claim_the_same_email(
    async_engine: AsyncEngine, committed_user_ids: list[UUID]
) -> None:
    owner = await commit_owner(async_engine, committed_user_ids)
    async with AsyncSession(async_engine) as db:
        await _received(db, owner, "only")
        await db.commit()

    async with AsyncSession(async_engine) as first, AsyncSession(async_engine) as second:
        held = await LiaMailboxMessageRepository(first).claim_next(owner, token=uuid4(), now=NOW)
        # A claim that WAITED for the locked row would hang this test: it fails instead.
        await second.execute(text("SET LOCAL lock_timeout = '2s'"))
        # The first claim is not committed yet: its row is locked, and skipped.
        other = await LiaMailboxMessageRepository(second).claim_next(owner, token=uuid4(), now=NOW)
        assert held is not None and other is None
        await first.commit()
        # Committed, it is running: nothing is left to claim.
        assert (
            await LiaMailboxMessageRepository(second).claim_next(owner, token=uuid4(), now=NOW)
            is None
        )


async def test_only_the_claim_that_holds_a_turn_settles_it(
    async_session: AsyncSession, test_user: User
) -> None:
    await _received(async_session, test_user.id, "m1")
    messages = LiaMailboxMessageRepository(async_session)
    token = uuid4()
    claimed = await messages.claim_next(test_user.id, token=token, now=_minutes(1))
    assert claimed is not None

    stranger = await messages.settle(
        claimed.id, token=uuid4(), status=ReceivedStatus.ANSWERED, now=_minutes(2), run_id="run-x"
    )
    assert stranger is False
    assert (await _row(async_session, test_user.id, "m1")).status is ReceivedStatus.RUNNING

    owner = await messages.settle(
        claimed.id, token=token, status=ReceivedStatus.ANSWERED, now=_minutes(3), run_id="run-1"
    )
    assert owner is True
    row = await _row(async_session, test_user.id, "m1")
    assert row.status is ReceivedStatus.ANSWERED and row.run_id == "run-1"
    assert row.settled_at == _minutes(3)
    assert row.claim_token is None and row.claimed_at is None and row.worker_boot_id is None
    # Settled once: the same claim writes nothing a second time.
    assert (
        await messages.settle(
            claimed.id, token=token, status=ReceivedStatus.FAILED, now=_minutes(4), reason="late"
        )
        is False
    )


async def test_an_email_refused_keeps_why_and_names_no_run(
    async_session: AsyncSession, test_user: User
) -> None:
    await _received(async_session, test_user.id, "m1")
    messages = LiaMailboxMessageRepository(async_session)
    token = uuid4()
    claimed = await messages.claim_next(test_user.id, token=token, now=_minutes(1))
    assert claimed is not None

    assert await messages.settle(
        claimed.id, token=token, status=ReceivedStatus.REFUSED, now=_minutes(2), reason="too_long"
    )

    row = await _row(async_session, test_user.id, "m1")
    assert row.status is ReceivedStatus.REFUSED and row.reason == "too_long"
    assert row.run_id is None and row.settled_at == _minutes(2)


async def test_a_turn_given_back_waits_again(async_session: AsyncSession, test_user: User) -> None:
    await _received(async_session, test_user.id, "m1")
    messages = LiaMailboxMessageRepository(async_session)
    token = uuid4()
    claimed = await messages.claim_next(test_user.id, token=token, now=_minutes(1))
    assert claimed is not None

    assert await messages.release(claimed.id, token=uuid4(), now=_minutes(2)) is False
    assert await messages.release(claimed.id, token=token, now=_minutes(2)) is True

    row = await _row(async_session, test_user.id, "m1")
    assert row.status is ReceivedStatus.PENDING and row.claim_token is None
    again = await messages.claim_next(test_user.id, token=uuid4(), now=_minutes(3))
    assert again is not None and again.id == claimed.id


async def test_what_is_set_aside_is_moved_to_the_trash_once(
    async_session: AsyncSession, test_user: User
) -> None:
    for name in ("a", "b", "c"):
        await _received(
            async_session, test_user.id, name, status=ReceivedStatus.DISCARDED, reason="automatic"
        )
    await _received(async_session, test_user.id, "theirs")
    messages = LiaMailboxMessageRepository(async_session)

    waiting = await messages.untrashed(test_user.id, limit=2)
    assert len(waiting) == 2
    assert await messages.mark_trashed(waiting[0].id, now=_minutes(1)) is True
    # Already said moved: a second word changes nothing.
    assert await messages.mark_trashed(waiting[0].id, now=_minutes(9)) is False

    left = {row.gmail_message_id for row in await messages.untrashed(test_user.id, limit=10)}
    assert left == {"a", "b", "c"} - {waiting[0].gmail_message_id}
    assert (
        await _row(async_session, test_user.id, waiting[0].gmail_message_id)
    ).trashed_at == _minutes(1)
    # An e-mail of the person's is never said moved: nothing sets it aside.
    theirs = await _row(async_session, test_user.id, "theirs")
    assert await messages.mark_trashed(theirs.id, now=_minutes(2)) is False


async def test_the_counts_are_one_exact_reading(
    async_session: AsyncSession, test_user: User
) -> None:
    messages = LiaMailboxMessageRepository(async_session)
    await _received(async_session, test_user.id, "p1")
    await _received(async_session, test_user.id, "p2")
    for name in ("d1", "d2", "d3"):
        await _received(
            async_session,
            test_user.id,
            name,
            status=ReceivedStatus.DISCARDED,
            reason="other_sender",
        )
    await _received(
        async_session, test_user.id, "u1", status=ReceivedStatus.DISCARDED, reason="dmarc_not_pass"
    )

    assert await messages.status_counts(test_user.id) == {
        (ReceivedStatus.PENDING, None): 2,
        (ReceivedStatus.DISCARDED, "other_sender"): 3,
        (ReceivedStatus.DISCARDED, "dmarc_not_pass"): 1,
    }
    assert await messages.status_counts(uuid4()) == {}


# --- a worker that died holding a turn ----------------------------------------------


@pytest.fixture
async def owners(
    async_engine: AsyncEngine, monkeypatch: pytest.MonkeyPatch
) -> AsyncIterator[list[UUID]]:
    """Recovery on; every account a test commits leaves no row behind."""
    monkeypatch.setattr(settings, "orphan_work_recovery_enabled", True)
    prepared: list[UUID] = []
    yield prepared
    async with AsyncSession(async_engine) as db:
        await db.execute(delete(LiaMailboxMessage).where(LiaMailboxMessage.user_id.in_(prepared)))
        await db.commit()


async def _claimed_by(
    engine: AsyncEngine, owner: UUID, gmail_id: str, boot: UUID, monkeypatch: pytest.MonkeyPatch
) -> UUID:
    """A turn claimed through the production code as the worker ``boot`` does."""
    async with AsyncSession(engine, expire_on_commit=False) as db:
        await _received(db, owner, gmail_id)
        with monkeypatch.context() as patch:
            patch.setattr(repository_module, "WORKER_BOOT_ID", boot)
            claimed = await LiaMailboxMessageRepository(db).claim_next(
                owner, token=uuid4(), now=NOW
            )
        await db.commit()
    assert claimed is not None
    return claimed.id


def _recovered() -> float:
    return float(
        lia_orphan_work_recovered_total.labels(work=OrphanWork.LIA_MAILBOX_TURN)._value.get()
    )


async def test_a_turn_a_dead_worker_held_is_failed_and_never_waits_again(
    async_engine: AsyncEngine,
    committed_user_ids: list[UUID],
    owners: list[UUID],
    attester: object,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    owner = await commit_owner(async_engine, committed_user_ids)
    owners.append(owner)
    dead = uuid4()
    async with living(database_url_of(async_engine), dead):
        turn = await _claimed_by(async_engine, owner, "interrupted", dead, monkeypatch)
    before = _recovered()

    assert len(await release_dead_turns()) == 1

    async with AsyncSession(async_engine) as db:
        row = await db.get(LiaMailboxMessage, turn)
        assert row is not None
        # Its outcome is unknown — an answer may have left: it is never run again.
        assert row.status is ReceivedStatus.FAILED and row.reason == "interrupted"
        assert row.claim_token is None and row.settled_at is not None
        assert (
            await LiaMailboxMessageRepository(db).claim_next(owner, token=uuid4(), now=NOW) is None
        )
    assert _recovered() == before + 1
    assert await release_dead_turns() == []


async def test_a_living_workers_turn_is_left_alone(
    async_engine: AsyncEngine,
    committed_user_ids: list[UUID],
    owners: list[UUID],
    attester: object,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    owner = await commit_owner(async_engine, committed_user_ids)
    owners.append(owner)
    alive = uuid4()
    async with living(database_url_of(async_engine), alive):
        turn = await _claimed_by(async_engine, owner, "running", alive, monkeypatch)

        assert await release_dead_turns() == []

        async with AsyncSession(async_engine) as db:
            row = await db.get(LiaMailboxMessage, turn)
            assert row is not None and row.status is ReceivedStatus.RUNNING


async def test_a_turn_no_server_attested_waits_for_an_operator(
    async_engine: AsyncEngine,
    committed_user_ids: list[UUID],
    owners: list[UUID],
    attester: object,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    owner = await commit_owner(async_engine, committed_user_ids)
    owners.append(owner)
    # Claimed by a boot that held no lock: nothing ever attested it alive.
    turn = await _claimed_by(async_engine, owner, "unattested", uuid4(), monkeypatch)

    assert await release_dead_turns() == []

    async with AsyncSession(async_engine) as db:
        row = await db.get(LiaMailboxMessage, turn)
        assert row is not None and row.status is ReceivedStatus.RUNNING
        assert row.liveness_attested is False


async def test_only_the_turns_claimed_under_the_lock_are_closed_when_their_worker_dies(
    async_engine: AsyncEngine,
    committed_user_ids: list[UUID],
    owners: list[UUID],
    attester: object,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    owner = await commit_owner(async_engine, committed_user_ids)
    owners.append(owner)
    boot = uuid4()
    # One turn claimed before the worker held its lock, one while it held it.
    early = await _claimed_by(async_engine, owner, "before-the-lock", boot, monkeypatch)
    async with living(database_url_of(async_engine), boot):
        attested = await _claimed_by(async_engine, owner, "under-the-lock", boot, monkeypatch)

    assert len(await release_dead_turns()) == 1

    async with AsyncSession(async_engine) as db:
        closed = await db.get(LiaMailboxMessage, attested)
        kept = await db.get(LiaMailboxMessage, early)
        assert closed is not None and closed.status is ReceivedStatus.FAILED
        assert kept is not None and kept.status is ReceivedStatus.RUNNING


# --- what LIA sent ------------------------------------------------------------------


async def test_a_send_is_claimed_before_it_leaves_and_closed_from_its_result(
    async_session: AsyncSession, test_user: User
) -> None:
    sent = LiaMailboxSentRepository(async_session)

    sent_id = await sent.claim(
        test_user.id, kind=SentKind.ANSWER, rfc_message_id="<a1@lia.example>", now=NOW, run_id="r1"
    )

    row = await async_session.get(LiaMailboxSent, sent_id)
    assert row is not None and row.status is SentStatus.CLAIMED and row.sent_at is None
    assert (
        await sent.settle(
            sent_id,
            status=SentStatus.SENT,
            now=_minutes(1),
            gmail_message_id="g1",
            gmail_thread_id="t1",
            rfc_message_id="<kept-by-gmail@mail.gmail.com>",
        )
        is True
    )
    await async_session.refresh(row)
    assert row.status is SentStatus.SENT and row.sent_at == _minutes(1)
    assert row.gmail_message_id == "g1" and row.gmail_thread_id == "t1"
    assert row.rfc_message_id == "<kept-by-gmail@mail.gmail.com>"
    # Closed once: a second result writes nothing.
    assert await sent.settle(sent_id, status=SentStatus.FAILED, now=_minutes(2)) is False


async def test_a_send_whose_answer_was_lost_keeps_the_name_it_left_with(
    async_session: AsyncSession, test_user: User
) -> None:
    sent = LiaMailboxSentRepository(async_session)
    sent_id = await sent.claim(
        test_user.id, kind=SentKind.NOTIFICATION, rfc_message_id="<n1@lia.example>", now=NOW
    )

    assert (
        await sent.settle(sent_id, status=SentStatus.UNKNOWN, now=_minutes(1), reason="timeout")
        is True
    )

    row = await async_session.get(LiaMailboxSent, sent_id)
    assert row is not None
    await async_session.refresh(row)
    assert row.status is SentStatus.UNKNOWN and row.reason == "timeout" and row.sent_at is None
    assert row.rfc_message_id == "<n1@lia.example>"
    # A reply that names it proves it arrived: it is still found.
    named = await sent.named_by(test_user.id, ["<n1@lia.example>"])
    assert named is not None and named.id == sent_id


async def test_a_reply_finds_the_email_it_answers_among_the_persons_own(
    async_session: AsyncSession, test_user: User
) -> None:
    sent = LiaMailboxSentRepository(async_session)
    older = await sent.claim(
        test_user.id, kind=SentKind.ANSWER, rfc_message_id="<a1@lia.example>", now=NOW
    )
    question = await sent.claim(
        test_user.id, kind=SentKind.QUESTION, rfc_message_id="<q1@lia.example>", now=_minutes(5)
    )
    someone_else = User(email="other@example.com", hashed_password="x", is_active=True)
    async_session.add(someone_else)
    await async_session.flush()
    await sent.claim(
        someone_else.id, kind=SentKind.ANSWER, rfc_message_id="<theirs@lia.example>", now=NOW
    )

    # A reply names the whole chain: the newest of LIA's e-mails it names is the one answered.
    named = await sent.named_by(test_user.id, ["<a1@lia.example>", "<q1@lia.example>", "<x@y>"])
    assert named is not None and named.id == question
    assert named.id != older
    assert await sent.named_by(test_user.id, ["<theirs@lia.example>"]) is None
    assert await sent.named_by(test_user.id, []) is None


async def test_a_question_is_answered_once(async_session: AsyncSession, test_user: User) -> None:
    sent = LiaMailboxSentRepository(async_session)
    question = await sent.claim(
        test_user.id, kind=SentKind.QUESTION, rfc_message_id="<q1@lia.example>", now=NOW
    )
    answer = await sent.claim(
        test_user.id, kind=SentKind.ANSWER, rfc_message_id="<a1@lia.example>", now=NOW
    )

    assert await sent.settle_question(question, now=_minutes(1)) is True
    assert await sent.settle_question(question, now=_minutes(2)) is False
    # Only a question waits for an answer.
    assert await sent.settle_question(answer, now=_minutes(1)) is False

    row = await async_session.get(LiaMailboxSent, question)
    assert row is not None
    await async_session.refresh(row)
    assert row.question_settled_at == _minutes(1)


async def test_what_was_sent_since_an_instant_is_counted_whatever_became_of_it(
    async_session: AsyncSession, test_user: User
) -> None:
    sent = LiaMailboxSentRepository(async_session)
    await sent.claim(test_user.id, kind=SentKind.ANSWER, rfc_message_id="<1@l>", now=_minutes(-90))
    lost = await sent.claim(
        test_user.id, kind=SentKind.ANSWER, rfc_message_id="<2@l>", now=_minutes(-10)
    )
    await sent.settle(lost, status=SentStatus.UNKNOWN, now=_minutes(-9), reason="timeout")
    await sent.claim(test_user.id, kind=SentKind.NOTICE, rfc_message_id="<3@l>", now=_minutes(-1))
    someone_else = User(email="other@example.com", hashed_password="x", is_active=True)
    async_session.add(someone_else)
    await async_session.flush()
    await sent.claim(
        someone_else.id, kind=SentKind.ANSWER, rfc_message_id="<4@l>", now=_minutes(-1)
    )

    # A claimed send counts before its result: a ceiling is asked before anything leaves.
    assert await sent.claimed_since(test_user.id, _minutes(-60)) == 2
    assert await sent.claimed_since(test_user.id, _minutes(-120)) == 3
    # The bound is inclusive: a send at the very instant asked about is counted.
    assert await sent.claimed_since(test_user.id, _minutes(-1)) == 1
    assert await sent.claimed_since(someone_else.id, _minutes(-120)) == 1


async def test_deleting_what_lia_sent_keeps_the_email_that_answered_it(
    async_session: AsyncSession, test_user: User
) -> None:
    sent = LiaMailboxSentRepository(async_session)
    sent_id = await sent.claim(
        test_user.id, kind=SentKind.ANSWER, rfc_message_id="<a1@lia.example>", now=NOW
    )
    await _received(async_session, test_user.id, "reply", answers_sent_id=sent_id)
    await _received(async_session, test_user.id, "claimed", answers_sent_id=sent_id)
    token = uuid4()
    # A running row holds every column a claim writes: the link must still unbind.
    claimed = await LiaMailboxMessageRepository(async_session).claim_next(
        test_user.id, token=token, now=_minutes(1)
    )
    assert claimed is not None

    await async_session.execute(delete(LiaMailboxSent).where(LiaMailboxSent.id == sent_id))
    await async_session.flush()

    for name in ("reply", "claimed"):
        assert (await _row(async_session, test_user.id, name)).answers_sent_id is None
