"""The sweep of LIA's own mailbox, on real PostgreSQL and the real Gmail client.

The client reads an in-memory mailbox through its own transport
(``tests/helpers/gmail_mailbox``); the ledger and the connector are real rows. What only
the whole can prove is here: the person's e-mail waits and is never moved, anything else
is recorded BEFORE it is moved to the trash and moved once, the position moves only when
everything it covers is recorded, a flood is read at the sweep's pace without one message
read twice, and a mailbox whose token was revoked is left as it was found.
"""

from __future__ import annotations

from collections.abc import Callable
from datetime import UTC, datetime
from typing import Any
from uuid import UUID, uuid4

import pytest
from sqlalchemy import delete, select, update
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession

from src.core.config import settings
from src.domains.connectors.lia_mailbox_anchor import anchor_of
from src.domains.connectors.models import Connector, ConnectorStatus
from src.domains.lia_mailbox import capability as capability_switch
from src.domains.lia_mailbox.models import (
    LiaMailboxSent,
    ReceivedStatus,
    SentKind,
)
from src.domains.lia_mailbox.repository import (
    LiaMailboxMessageRepository,
    LiaMailboxSentRepository,
    forget_exchanges,
)
from src.domains.users.models import User
from src.infrastructure.observability.metrics_lia_mailbox import (
    lia_mailbox_arrivals_total,
    lia_mailbox_reads_total,
    lia_mailbox_sweeps_total,
    lia_mailbox_trash_total,
)
from src.infrastructure.scheduler import lia_mailbox_sweep as sweep
from src.infrastructure.scheduler.lia_mailbox_sweep import (
    SweepOutcome,
    run_lia_mailbox_sweep,
    sweep_account,
)
from tests.helpers.lia_mailbox_bench import Bench, at
from tests.helpers.lia_mailbox_headers import from_someone_else

pytestmark = pytest.mark.integration

NOW = datetime(2026, 12, 23, 9, 30, tzinfo=UTC)


@pytest.fixture
async def bench(
    async_engine: AsyncEngine, committed_user_ids: list[UUID], monkeypatch: pytest.MonkeyPatch
) -> Bench:
    """The sweep's door opens the REAL client, on the account's in-memory mailbox.

    Answering is another module's, with tests of its own (``test_lia_mailbox_answers``):
    here a pass reads, records and trashes, and its two answering steps do nothing.
    """
    built = Bench(async_engine, committed_user_ids)

    async def answers_nothing(*_: Any) -> None:
        return None

    async def tells_nobody() -> int:
        return 0

    monkeypatch.setattr(sweep, "open_client_by_type", built.door())
    monkeypatch.setattr(sweep, "answer_one", answers_nothing)
    monkeypatch.setattr(sweep, "tell_interrupted", tells_nobody)
    monkeypatch.setattr(sweep, "_now", lambda: NOW)
    monkeypatch.setattr(settings, "lia_mailbox_enabled", True)
    return built


@pytest.fixture
def capability(monkeypatch: pytest.MonkeyPatch) -> Callable[[bool], None]:
    """Set what the operator's switch answers (on unless a test says otherwise)."""

    def switch(offered: bool) -> None:
        async def answer(*_: Any) -> bool:
            return offered

        monkeypatch.setattr(capability_switch, "is_capability_enabled", answer)

    switch(True)
    return switch


PER_SWEEP = settings.lia_mailbox_messages_per_sweep


# --- the person's e-mail, and everything else -----------------------------------------


async def test_the_persons_email_waits_and_is_never_moved(
    bench: Bench, capability: Callable[[bool], None]
) -> None:
    owner = await bench.connect()
    bench.person_writes(owner, "theirs")

    report = await sweep_account(owner)

    row = (await bench.rows(owner))["theirs"]
    assert row.status is ReceivedStatus.PENDING and row.reason is None
    assert row.gmail_thread_id == "thread-of-theirs" and row.received_at == at(1)
    assert row.answers_sent_id is None and row.trashed_at is None
    assert "INBOX" in bench.mailboxes[owner].labels_of("theirs")
    assert bench.mailboxes[owner].calls("trash") == 0
    assert (report.outcome, report.waiting, report.set_aside) == (SweepOutcome.READ, 1, 0)


async def test_a_reply_keeps_the_email_of_lias_it_answers(
    bench: Bench, capability: Callable[[bool], None]
) -> None:
    owner = await bench.connect()
    async with AsyncSession(bench.engine) as db:
        asked = await LiaMailboxSentRepository(db).claim(
            owner, kind=SentKind.QUESTION, rfc_message_id="<asked@mail.example.com>", now=NOW
        )
        await db.commit()
    bench.person_writes(
        owner,
        "reply",
        ("References", "<older@mail.example.com> <asked@mail.example.com>"),
        ("In-Reply-To", "<asked@mail.example.com>"),
    )
    bench.person_writes(owner, "another-thread", ("In-Reply-To", "<unknown@mail.example.com>"))

    await sweep_account(owner)

    rows = await bench.rows(owner)
    assert rows["reply"].answers_sent_id == asked
    assert rows["another-thread"].answers_sent_id is None


async def test_somebody_elses_email_is_never_bound_to_an_email_of_lias(
    bench: Bench, capability: Callable[[bool], None]
) -> None:
    owner = await bench.connect()
    async with AsyncSession(bench.engine) as db:
        await LiaMailboxSentRepository(db).claim(
            owner, kind=SentKind.QUESTION, rfc_message_id="<asked@mail.example.com>", now=NOW
        )
        await db.commit()
    # A stranger who knows the identifier of LIA's question answers nothing.
    headers = from_someone_else(extra=[("In-Reply-To", "<asked@mail.example.com>")])
    bench.mailboxes[owner].receive("forged-reply", headers, at=at(1))

    await sweep_account(owner)

    row = (await bench.rows(owner))["forged-reply"]
    assert row.status is ReceivedStatus.DISCARDED and row.answers_sent_id is None


async def test_somebody_elses_email_is_recorded_then_moved_to_the_trash_once(
    bench: Bench, capability: Callable[[bool], None]
) -> None:
    owner = await bench.connect()
    bench.stranger_writes(owner, "theirs-not")
    mailbox = bench.mailboxes[owner]

    report = await sweep_account(owner)

    row = (await bench.rows(owner))["theirs-not"]
    assert row.status is ReceivedStatus.DISCARDED and row.reason == "not_owner_address"
    assert row.trashed_at == NOW
    assert mailbox.labels_of("theirs-not") == ["UNREAD", "TRASH"]
    assert (report.set_aside, report.trashed) == (1, 1)

    again = await sweep_account(owner)

    # Recorded and moved: neither read nor moved a second time.
    assert (mailbox.calls("get"), mailbox.calls("trash")) == (1, 1)
    assert again.outcome is SweepOutcome.IDLE


async def test_the_persons_own_automatic_reply_runs_no_turn(
    bench: Bench, capability: Callable[[bool], None]
) -> None:
    owner = await bench.connect()
    bench.person_writes(owner, "away", ("Auto-Submitted", "auto-replied"))

    await sweep_account(owner)

    row = (await bench.rows(owner))["away"]
    assert row.status is ReceivedStatus.DISCARDED and row.reason == "auto_submitted"
    assert row.trashed_at == NOW


async def test_an_email_of_the_accounts_former_address_is_no_longer_theirs(
    bench: Bench, capability: Callable[[bool], None]
) -> None:
    owner = await bench.connect()
    bench.person_writes(owner, "from-the-old-address")
    async with AsyncSession(bench.engine) as db:
        await db.execute(
            update(User).where(User.id == owner).values(email=f"new-{owner.hex}@example.org")
        )
        await db.commit()

    await sweep_account(owner)

    row = (await bench.rows(owner))["from-the-old-address"]
    assert row.status is ReceivedStatus.DISCARDED and row.reason == "not_owner_address"


# --- the trash ---------------------------------------------------------------------------


async def test_a_move_to_the_trash_that_fails_is_tried_again(
    bench: Bench, capability: Callable[[bool], None]
) -> None:
    owner = await bench.connect()
    bench.stranger_writes(owner, "spam")
    mailbox = bench.mailboxes[owner]
    mailbox.fail("trash:spam", 403)

    first = await sweep_account(owner)

    row = (await bench.rows(owner))["spam"]
    assert row.status is ReceivedStatus.DISCARDED and row.trashed_at is None
    assert "INBOX" in mailbox.labels_of("spam") and first.trashed == 0

    second = await sweep_account(owner)

    assert (await bench.rows(owner))["spam"].trashed_at == NOW
    assert second.trashed == 1 and mailbox.calls("trash") == 2
    # The row was written once: only the move was owed.
    assert mailbox.calls("get") == 1


async def test_an_email_deleted_for_good_meanwhile_has_nothing_left_to_move(
    bench: Bench, capability: Callable[[bool], None]
) -> None:
    owner = await bench.connect()
    bench.stranger_writes(owner, "spam")
    mailbox = bench.mailboxes[owner]
    mailbox.fail("trash:spam", 403)
    await sweep_account(owner)
    mailbox.delete_for_good("spam")

    await sweep_account(owner)
    await sweep_account(owner)

    assert (await bench.rows(owner))["spam"].trashed_at == NOW
    assert mailbox.calls("trash") == 2


async def test_a_token_revoked_while_moving_to_the_trash_stops_there(
    bench: Bench, capability: Callable[[bool], None]
) -> None:
    owner = await bench.connect()
    mailbox = bench.mailboxes[owner]
    for name in ("first", "second", "third"):
        bench.stranger_writes(owner, name)
    mailbox.fail("trash:second", 401)

    report = await sweep_account(owner)

    rows = await bench.rows(owner)
    # What was moved is said; the rest waits for the reconnection, recorded.
    assert rows["first"].trashed_at == NOW
    assert rows["second"].trashed_at is None and rows["third"].trashed_at is None
    assert mailbox.calls("trash") == 2 and report.trashed == 1
    assert (await bench.connector(owner)).status is ConnectorStatus.ERROR


async def test_a_provider_that_refuses_every_move_is_not_asked_again_and_again(
    bench: Bench, capability: Callable[[bool], None]
) -> None:
    owner = await bench.connect()
    mailbox = bench.mailboxes[owner]
    for number in range(6):
        bench.stranger_writes(owner, f"s{number}")
        mailbox.fail(f"trash:s{number}", 403)

    report = await sweep_account(owner)

    assert mailbox.calls("trash") == 3 and report.trashed == 0
    assert all(row.trashed_at is None for row in (await bench.rows(owner)).values())


# --- the position ------------------------------------------------------------------------


async def test_the_position_moves_once_everything_it_covers_is_recorded(
    bench: Bench, capability: Callable[[bool], None]
) -> None:
    owner = await bench.connect()
    mailbox = bench.mailboxes[owner]
    connected_at = await bench.position(owner)
    count = PER_SWEEP * 2 + 3
    for number in range(count):
        bench.stranger_writes(owner, f"s{number}")

    first = await sweep_account(owner)

    # A flood is read at the sweep's pace, the oldest first; the position waits.
    assert len(await bench.rows(owner)) == PER_SWEEP == first.set_aside == first.trashed
    assert set(await bench.rows(owner)) == {f"s{number}" for number in range(PER_SWEEP)}
    assert await bench.position(owner) == connected_at

    await sweep_account(owner)
    assert len(await bench.rows(owner)) == PER_SWEEP * 2
    assert await bench.position(owner) == connected_at

    await sweep_account(owner)

    assert len(await bench.rows(owner)) == count
    assert await bench.position(owner) == mailbox.history_id
    # No message was read twice, and every one was moved.
    assert mailbox.calls("get") == count == mailbox.calls("trash")


async def test_an_idle_sweep_reads_the_history_and_writes_nothing(
    bench: Bench, capability: Callable[[bool], None]
) -> None:
    owner = await bench.connect()
    before = await bench.connector(owner)

    report = await sweep_account(owner)

    after = await bench.connector(owner)
    assert report.outcome is SweepOutcome.IDLE
    assert after.connector_metadata == before.connector_metadata
    assert after.updated_at == before.updated_at
    assert [request.url.path.rsplit("/", 1)[-1] for request in bench.mailboxes[owner].requests] == [
        "history"
    ]


async def test_a_position_gmail_no_longer_keeps_reads_what_arrived_since_its_instant(
    bench: Bench, capability: Callable[[bool], None]
) -> None:
    owner = await bench.connect()
    mailbox = bench.mailboxes[owner]
    bench.person_writes(owner, "theirs")
    bench.stranger_writes(owner, "spam")
    mailbox.forget_history_before(mailbox.history_id)

    report = await sweep_account(owner)

    rows = await bench.rows(owner)
    assert rows["theirs"].status is ReceivedStatus.PENDING
    assert rows["spam"].status is ReceivedStatus.DISCARDED
    assert report.outcome is SweepOutcome.READ
    connector = await bench.connector(owner)
    anchor = anchor_of(connector.connector_metadata)
    assert anchor is not None
    assert (anchor.history_id, anchor.anchored_at) == (mailbox.history_id, NOW)


async def test_a_backlog_longer_than_the_bounded_listing_is_read_window_after_window(
    bench: Bench, capability: Callable[[bool], None], monkeypatch: pytest.MonkeyPatch
) -> None:
    owner = await bench.connect()
    mailbox = bench.mailboxes[owner]
    connected_at = await bench.position(owner)
    # The person's e-mail is the OLDEST of nine: three windows away from the newest.
    bench.person_writes(owner, "theirs")
    for number in range(8):
        bench.stranger_writes(owner, f"s{number}")
    mailbox.forget_history_before(mailbox.history_id)
    mailbox.list_page_size = 3
    monkeypatch.setattr(settings, "lia_mailbox_history_pages_max", 1)

    first = await sweep_account(owner)

    # A listing that did not reach everything is no position to resume from.
    assert set(await bench.rows(owner)) == {"s5", "s6", "s7"} and first.trashed == 3
    assert await bench.position(owner) == connected_at

    await sweep_account(owner)
    assert await bench.position(owner) == connected_at
    await sweep_account(owner)

    # What was set aside left the inbox, so each listing reached further back: all read.
    rows = await bench.rows(owner)
    assert len(rows) == 9 and rows["theirs"].status is ReceivedStatus.PENDING
    assert await bench.position(owner) == mailbox.history_id
    assert (await sweep_account(owner)).outcome is SweepOutcome.IDLE


async def test_an_email_gone_before_it_is_read_holds_nothing_back(
    bench: Bench, capability: Callable[[bool], None]
) -> None:
    owner = await bench.connect()
    mailbox = bench.mailboxes[owner]
    bench.stranger_writes(owner, "kept")
    bench.stranger_writes(owner, "gone")
    mailbox.fail("get:gone", 404)

    await sweep_account(owner)

    assert set(await bench.rows(owner)) == {"kept"}
    assert await bench.position(owner) == mailbox.history_id


async def test_an_email_gmail_refuses_to_serve_is_tried_again_and_stops_nothing_else(
    bench: Bench, capability: Callable[[bool], None]
) -> None:
    owner = await bench.connect()
    mailbox = bench.mailboxes[owner]
    connected_at = await bench.position(owner)
    bench.stranger_writes(owner, "refused")
    bench.person_writes(owner, "theirs")
    mailbox.fail("get:refused", 403)

    first = await sweep_account(owner)

    # What can be read is recorded; the position waits for the one that could not.
    assert set(await bench.rows(owner)) == {"theirs"}
    assert await bench.position(owner) == connected_at
    assert first.outcome is SweepOutcome.READ and first.unread == 1

    await sweep_account(owner)

    assert set(await bench.rows(owner)) == {"theirs", "refused"}
    assert await bench.position(owner) == mailbox.history_id
    assert mailbox.calls("get") == 3


async def test_a_sweep_whose_only_read_is_refused_is_a_failed_one(
    bench: Bench, capability: Callable[[bool], None]
) -> None:
    owner = await bench.connect()
    bench.stranger_writes(owner, "refused")
    bench.mailboxes[owner].fail("get:refused", 403)

    report = await sweep_account(owner)

    # Nothing recorded, nothing moved: neither « read » nor « nothing new ».
    assert (report.outcome, report.unread) == (SweepOutcome.FAILED, 1)
    assert await bench.rows(owner) == {}


async def test_a_provider_that_refuses_every_read_is_not_asked_again_and_again(
    bench: Bench, capability: Callable[[bool], None]
) -> None:
    owner = await bench.connect()
    mailbox = bench.mailboxes[owner]
    for number in range(6):
        bench.stranger_writes(owner, f"s{number}")
        mailbox.fail(f"get:s{number}", 403)

    report = await sweep_account(owner)

    # Three refusals, and the rest waits for the next sweep with them.
    assert mailbox.calls("get") == 3
    assert (report.outcome, report.unread) == (SweepOutcome.FAILED, 6)
    assert await bench.rows(owner) == {}


async def test_an_email_recorded_meanwhile_keeps_its_first_judgement(
    bench: Bench, capability: Callable[[bool], None], monkeypatch: pytest.MonkeyPatch
) -> None:
    owner = await bench.connect()
    bench.stranger_writes(owner, "seen")
    async with AsyncSession(bench.engine) as db:
        await LiaMailboxMessageRepository(db).record_received(
            owner,
            gmail_message_id="seen",
            gmail_thread_id="thread-of-seen",
            received_at=at(1),
            status=ReceivedStatus.PENDING,
            now=at(1),
        )
        await db.commit()

    async def none_known(*_: Any) -> set[str]:
        # As if another sweep had written the row right after this one asked.
        return set()

    monkeypatch.setattr(LiaMailboxMessageRepository, "known_ids", none_known)

    report = await sweep_account(owner)

    row = (await bench.rows(owner))["seen"]
    assert row.status is ReceivedStatus.PENDING and row.trashed_at is None
    assert (report.waiting, report.set_aside, report.trashed) == (0, 0, 0)
    assert "INBOX" in bench.mailboxes[owner].labels_of("seen")


# --- a mailbox that cannot be swept -----------------------------------------------------------


async def test_a_token_revoked_during_the_sweep_leaves_the_mailbox_as_it_was(
    bench: Bench, capability: Callable[[bool], None]
) -> None:
    owner = await bench.connect()
    mailbox = bench.mailboxes[owner]
    connected_at = await bench.position(owner)
    bench.stranger_writes(owner, "first")
    bench.stranger_writes(owner, "second")
    mailbox.fail("get:second", 401)

    report = await sweep_account(owner)

    # The connector waits for its reconnection, and nothing was lost or moved twice.
    connector = await bench.connector(owner)
    assert connector.status is ConnectorStatus.ERROR
    assert report.outcome is SweepOutcome.UNAVAILABLE
    assert set(await bench.rows(owner)) == {"first"}
    assert await bench.position(owner) == connected_at
    assert mailbox.calls("trash") == 0

    again = await sweep_account(owner)

    assert again.outcome is SweepOutcome.UNAVAILABLE
    assert mailbox.calls("history") == 1


async def test_a_token_refused_at_the_first_read_leaves_everything(
    bench: Bench, capability: Callable[[bool], None]
) -> None:
    owner = await bench.connect()
    bench.stranger_writes(owner, "first")
    bench.mailboxes[owner].fail("history", 401)

    report = await sweep_account(owner)

    assert report.outcome is SweepOutcome.UNAVAILABLE
    assert await bench.rows(owner) == {}
    assert (await bench.connector(owner)).status is ConnectorStatus.ERROR


async def test_a_refused_history_is_a_failed_sweep_that_changes_nothing(
    bench: Bench, capability: Callable[[bool], None]
) -> None:
    owner = await bench.connect()
    bench.stranger_writes(owner, "first")
    bench.mailboxes[owner].fail("history", 403)

    report = await sweep_account(owner)

    assert report.outcome is SweepOutcome.FAILED
    assert await bench.rows(owner) == {}
    assert (await bench.connector(owner)).status is ConnectorStatus.ACTIVE


async def test_an_account_with_no_verified_address_is_not_swept(
    bench: Bench, capability: Callable[[bool], None]
) -> None:
    owner = await bench.connect(verified=False)
    bench.stranger_writes(owner, "first")

    report = await sweep_account(owner)

    # Nobody to judge a sender against: nothing is read, so nothing is set aside wrongly.
    assert report.outcome is SweepOutcome.UNVERIFIED
    assert bench.mailboxes[owner].requests == [] and await bench.rows(owner) == {}


async def test_a_mailbox_with_no_readable_position_is_not_swept(
    bench: Bench, capability: Callable[[bool], None]
) -> None:
    owner = await bench.connect()
    async with AsyncSession(bench.engine) as db:
        await db.execute(
            update(Connector).where(Connector.user_id == owner).values(connector_metadata={})
        )
        await db.commit()

    report = await sweep_account(owner)

    assert report.outcome is SweepOutcome.NO_POSITION
    assert bench.mailboxes[owner].requests == []


async def test_an_account_with_no_mailbox_is_not_swept(
    bench: Bench, capability: Callable[[bool], None]
) -> None:
    assert (await sweep_account(uuid4())).outcome is SweepOutcome.UNAVAILABLE


# --- every mailbox --------------------------------------------------------------------------


async def test_one_mailbox_that_fails_stops_no_other(
    bench: Bench, capability: Callable[[bool], None]
) -> None:
    failing, working = await bench.connect(), await bench.connect()
    bench.mailboxes[failing].fail("history", 403)
    bench.stranger_writes(working, "spam")

    await run_lia_mailbox_sweep()

    assert set(await bench.rows(working)) == {"spam"}
    assert await bench.rows(failing) == {}


async def test_a_defect_in_one_sweep_stops_no_other(
    bench: Bench, capability: Callable[[bool], None], monkeypatch: pytest.MonkeyPatch
) -> None:
    broken, working = await bench.connect(), await bench.connect()
    bench.stranger_writes(working, "spam")
    real = sweep.sweep_account

    async def sometimes_broken(user_id: UUID) -> Any:
        if user_id == broken:
            raise RuntimeError("a defect")
        return await real(user_id)

    monkeypatch.setattr(sweep, "sweep_account", sometimes_broken)

    await run_lia_mailbox_sweep()

    assert set(await bench.rows(working)) == {"spam"}


async def test_a_switched_off_capability_sweeps_nobody(
    bench: Bench, capability: Callable[[bool], None], monkeypatch: pytest.MonkeyPatch
) -> None:
    owner = await bench.connect()
    bench.stranger_writes(owner, "spam")

    capability(False)
    await run_lia_mailbox_sweep()
    assert bench.mailboxes[owner].requests == []

    capability(True)
    monkeypatch.setattr(settings, "lia_mailbox_enabled", False)
    await run_lia_mailbox_sweep()
    assert bench.mailboxes[owner].requests == []

    monkeypatch.setattr(settings, "lia_mailbox_enabled", True)
    await run_lia_mailbox_sweep()
    assert set(await bench.rows(owner)) == {"spam"}


async def test_a_switched_off_capability_reads_not_even_the_directory(
    bench: Bench, capability: Callable[[bool], None], monkeypatch: pytest.MonkeyPatch
) -> None:
    async def never(*_: Any) -> list[UUID]:
        raise AssertionError("the directory was read while the capability is off")

    monkeypatch.setattr(sweep, "swept_accounts", never)
    capability(False)

    await run_lia_mailbox_sweep()


async def test_a_capability_switched_off_during_a_pass_serves_nobody_after(
    bench: Bench, capability: Callable[[bool], None], monkeypatch: pytest.MonkeyPatch
) -> None:
    first, second = await bench.connect(), await bench.connect()
    for owner in (first, second):
        bench.stranger_writes(owner, "spam")
    real = sweep.sweep_account
    served: list[UUID] = []

    async def then_switched_off(user_id: UUID) -> Any:
        served.append(user_id)
        capability(False)
        return await real(user_id)

    monkeypatch.setattr(sweep, "sweep_account", then_switched_off)

    await run_lia_mailbox_sweep()

    assert len(served) == 1
    untouched = second if served == [first] else first
    assert bench.mailboxes[untouched].requests == []


def _count(counter: Any, **labels: str) -> float:
    return float(counter.labels(**labels)._value.get())


async def test_a_pass_counts_what_came_of_each_mailbox_and_each_email(
    bench: Bench, capability: Callable[[bool], None]
) -> None:
    owner = await bench.connect()
    mailbox = bench.mailboxes[owner]
    bench.person_writes(owner, "theirs")
    bench.stranger_writes(owner, "spam")
    bench.stranger_writes(owner, "gone")
    bench.stranger_writes(owner, "refused")
    mailbox.fail("get:gone", 404)
    mailbox.fail("get:refused", 403)
    before = {
        "sweeps": _count(lia_mailbox_sweeps_total, outcome="read"),
        "theirs": _count(lia_mailbox_arrivals_total, verdict="person", reason="none"),
        "spam": _count(
            lia_mailbox_arrivals_total, verdict="other_sender", reason="not_owner_address"
        ),
        "read": _count(lia_mailbox_reads_total, outcome="read"),
        "gone": _count(lia_mailbox_reads_total, outcome="gone"),
        "failed": _count(lia_mailbox_reads_total, outcome="failed"),
        "moved": _count(lia_mailbox_trash_total, outcome="moved"),
    }

    await run_lia_mailbox_sweep()

    assert _count(lia_mailbox_sweeps_total, outcome="read") == before["sweeps"] + 1
    assert (
        _count(lia_mailbox_arrivals_total, verdict="person", reason="none") == before["theirs"] + 1
    )
    assert (
        _count(lia_mailbox_arrivals_total, verdict="other_sender", reason="not_owner_address")
        == before["spam"] + 1
    )
    assert _count(lia_mailbox_reads_total, outcome="read") == before["read"] + 2
    assert _count(lia_mailbox_reads_total, outcome="gone") == before["gone"] + 1
    assert _count(lia_mailbox_reads_total, outcome="failed") == before["failed"] + 1
    assert _count(lia_mailbox_trash_total, outcome="moved") == before["moved"] + 1


async def test_a_move_that_fails_or_finds_nothing_is_counted_as_such(
    bench: Bench, capability: Callable[[bool], None]
) -> None:
    owner = await bench.connect()
    mailbox = bench.mailboxes[owner]
    bench.stranger_writes(owner, "refused")
    bench.stranger_writes(owner, "deleted")
    mailbox.fail("trash:refused", 403)
    mailbox.fail("trash:deleted", 404)
    failed = _count(lia_mailbox_trash_total, outcome="failed")
    gone = _count(lia_mailbox_trash_total, outcome="gone")
    unavailable = _count(lia_mailbox_sweeps_total, outcome="failed")

    await run_lia_mailbox_sweep()

    assert _count(lia_mailbox_trash_total, outcome="failed") == failed + 1
    assert _count(lia_mailbox_trash_total, outcome="gone") == gone + 1
    assert _count(lia_mailbox_sweeps_total, outcome="failed") == unavailable


async def test_nothing_lia_sent_is_touched_by_a_sweep(
    bench: Bench, capability: Callable[[bool], None]
) -> None:
    owner = await bench.connect()
    async with AsyncSession(bench.engine) as db:
        await LiaMailboxSentRepository(db).claim(
            owner, kind=SentKind.ANSWER, rfc_message_id="<a@mail.example.com>", now=NOW
        )
        await db.commit()
    bench.stranger_writes(owner, "spam")

    await sweep_account(owner)

    async with AsyncSession(bench.engine) as db:
        sent = (
            await db.scalars(select(LiaMailboxSent).where(LiaMailboxSent.user_id == owner))
        ).all()
    assert len(sent) == 1 and sent[0].gmail_message_id is None


# --- a mailbox disconnected while it is being read ------------------------------------------------


async def test_a_mailbox_disconnected_while_it_was_read_is_written_nothing(
    bench: Bench, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The rows belong to the connection: a sweep that read a mailbox before its unlink
    writes nothing after it — or a later connection would start with e-mails to answer and
    to move that arrived before it."""
    owner = await bench.connect()
    bench.person_writes(owner, "m1", body="Quelle heure est-il ?")
    bench.stranger_writes(owner, "spam")
    listed = sweep.list_arrivals

    async def listed_then_unlinked(*args: Any, **kwargs: Any) -> Any:
        listing = await listed(*args, **kwargs)
        # The person disconnects the mailbox between the sweep's read and its record.
        async with AsyncSession(bench.engine) as db:
            await forget_exchanges(db, owner)
            await db.execute(delete(Connector).where(Connector.user_id == owner))
            await db.commit()
        return listing

    monkeypatch.setattr(sweep, "list_arrivals", listed_then_unlinked)

    report = await sweep_account(owner)

    assert await bench.rows(owner) == {}
    assert (report.waiting, report.set_aside, report.trashed) == (0, 0, 0)
    # Nothing of the mailbox was moved either: what is set aside is moved from its row.
    assert bench.mailboxes[owner].calls("trash") == 0


async def test_a_mailbox_that_is_still_connected_is_recorded_as_before(bench: Bench) -> None:
    """The same sweep, with nobody disconnecting: the guard changes nothing of it."""
    owner = await bench.connect()
    bench.person_writes(owner, "m1", body="Quelle heure est-il ?")
    bench.stranger_writes(owner, "spam")

    report = await sweep_account(owner)

    rows = await bench.rows(owner)
    assert {key: row.status for key, row in rows.items()} == {
        "m1": ReceivedStatus.PENDING,
        "spam": ReceivedStatus.DISCARDED,
    }
    assert (report.waiting, report.set_aside, report.trashed) == (1, 1, 1)
