"""The one door an e-mail leaves LIA's mailbox through — real PostgreSQL, real Gmail client.

What only the whole can prove: the recipient is the account's verified address, read at
every send; a send is claimed before it leaves and its row closed from what the mailbox
answered; a ceiling holds under two senders at once; a send whose answer is lost is said
unknown and never sent again; a stop in the middle closes the row all the same.
"""

from __future__ import annotations

import asyncio
from datetime import UTC, datetime, timedelta
from typing import Any
from uuid import UUID

import pytest
from prometheus_client import REGISTRY
from sqlalchemy import update
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession

from src.core.config import settings
from src.core.field_names import FIELD_OAUTH_ACCOUNT_EMAIL
from src.domains.connectors.clients.google_lia_mailbox_client import (
    AnsweredMessage,
    GoogleLiaMailboxClient,
)
from src.domains.connectors.models import Connector, ConnectorStatus
from src.domains.connectors.removal_commands import locked_connector_for_removal
from src.domains.lia_mailbox import capability as capability_switch
from src.domains.lia_mailbox import sending
from src.domains.lia_mailbox.models import SentKind, SentStatus
from src.domains.lia_mailbox.repository import LiaMailboxSentRepository, forget_exchanges
from src.domains.lia_mailbox.sending import SendRefusal, SentMail, send_to_owner
from src.domains.users.models import User
from tests.helpers.lia_mailbox_bench import Bench

pytestmark = pytest.mark.integration

NOW = datetime(2026, 12, 23, 9, 30, tzinfo=UTC)


@pytest.fixture
async def bench(
    async_engine: AsyncEngine, committed_user_ids: list[UUID], monkeypatch: pytest.MonkeyPatch
) -> Bench:
    """The door opens the REAL client, on the account's in-memory mailbox."""
    built = Bench(async_engine, committed_user_ids)

    async def offered(*_: Any) -> bool:
        return True

    monkeypatch.setattr(sending, "open_client_by_type", built.door())
    monkeypatch.setattr(sending, "_now", lambda: NOW)
    monkeypatch.setattr(settings, "lia_mailbox_enabled", True)
    monkeypatch.setattr(capability_switch, "is_capability_enabled", offered)
    return built


async def _send(owner: UUID, **overrides: Any) -> SentMail | SendRefusal:
    request: dict[str, Any] = {
        "kind": SentKind.NOTIFICATION,
        "subject": "Courses",
        "markdown": "C'est **noté**.",
    }
    request.update(overrides)
    return await send_to_owner(owner, **request)


async def _set_account(bench: Bench, owner: UUID, **values: Any) -> None:
    async with AsyncSession(bench.engine) as db:
        await db.execute(update(User).where(User.id == owner).values(**values))
        await db.commit()


# --- an e-mail that leaves ---------------------------------------------------------------


async def test_an_email_leaves_to_the_account_s_verified_address_and_its_row_says_so(
    bench: Bench,
) -> None:
    owner = await bench.connect()
    mailbox = bench.mailboxes[owner]

    sent = await _send(owner, footer="Coût : 0,01 €", run_id="run-9")

    assert isinstance(sent, SentMail)
    (message,) = mailbox.sent
    assert message["To"] == bench.addresses[owner]
    assert message["From"] == f"LIA <{mailbox.address}>"
    assert message["Cc"] is None and message["Bcc"] is None
    text, html = message.get_payload()
    assert "<strong>noté</strong>" in html.get_payload(decode=True).decode("utf-8")
    # The footer under the signature separator: what a reader of the e-mail leaves out.
    assert text.get_payload(decode=True).decode("utf-8") == "C'est noté.\n\n-- \nCoût : 0,01 €"
    (row,) = await bench.sent_rows(owner)
    assert (row.id, row.kind, row.status) == (sent.sent_id, SentKind.NOTIFICATION, SentStatus.SENT)
    assert (row.sent_at, row.run_id, row.reason) == (NOW, "run-9", None)
    assert (row.gmail_message_id, row.gmail_thread_id) == ("sent-1", "thread-of-sent-1")
    # The identifier a reply will name is the one the message carries in the mailbox.
    assert row.rfc_message_id == message["Message-ID"] == sent.rfc_message_id
    assert row.rfc_message_id.endswith("@example.org>")


async def test_the_address_is_read_at_every_send(bench: Bench) -> None:
    owner = await bench.connect()

    await _send(owner)
    await _set_account(bench, owner, email=f"new-{owner.hex}@example.org")
    await _send(owner)

    first, second = bench.mailboxes[owner].sent
    assert first["To"] == bench.addresses[owner]
    assert second["To"] == f"new-{owner.hex}@example.org"


async def test_a_reply_goes_in_the_thread_of_what_it_answers(bench: Bench) -> None:
    owner = await bench.connect()
    answered = AnsweredMessage("thread-1", "<theirs@mail.example.com>", "")

    sent = await _send(owner, kind=SentKind.ANSWER, subject="Re: Courses", answering=answered)

    assert isinstance(sent, SentMail) and sent.gmail_thread_id == "thread-1"
    mailbox = bench.mailboxes[owner]
    assert mailbox.sent_threads == ["thread-1"]
    assert mailbox.sent[0]["In-Reply-To"] == "<theirs@mail.example.com>"
    assert (await bench.sent_rows(owner))[0].gmail_thread_id == "thread-1"


# --- whether the mailbox keeps the identifier it was given (not measured) ---------------------


async def test_the_row_keeps_the_identifier_the_mailbox_gave_the_message(bench: Bench) -> None:
    owner = await bench.connect()
    bench.mailboxes[owner].keeps_message_id = False

    sent = await _send(owner)

    assert isinstance(sent, SentMail) and sent.rfc_message_id == "<gmail-1@mail.gmail.com>"
    (row,) = await bench.sent_rows(owner)
    assert row.rfc_message_id == "<gmail-1@mail.gmail.com>"
    async with AsyncSession(bench.engine) as db:
        named = await LiaMailboxSentRepository(db).named_by(owner, ["<gmail-1@mail.gmail.com>"])
    assert named is not None and named.id == sent.sent_id


async def test_an_identifier_that_cannot_be_read_back_stays_the_one_sent(bench: Bench) -> None:
    owner = await bench.connect()
    mailbox = bench.mailboxes[owner]
    mailbox.fail("get:sent-1", 500, 500, 500, 500, 500)

    sent = await _send(owner)

    # The e-mail left: a read that fails afterwards never turns it into a failure.
    assert isinstance(sent, SentMail)
    (row,) = await bench.sent_rows(owner)
    assert row.status is SentStatus.SENT
    assert row.rfc_message_id == mailbox.sent[0]["Message-ID"] == sent.rfc_message_id


# --- who is never written to ---------------------------------------------------------------


async def test_an_account_with_no_verified_address_is_written_nothing(bench: Bench) -> None:
    owner = await bench.connect(verified=False)

    assert await _send(owner) is SendRefusal.OWNER_ADDRESS_UNVERIFIED
    assert bench.mailboxes[owner].requests == [] and await bench.sent_rows(owner) == []


@pytest.mark.parametrize(
    "shape",
    [
        # A list would reach someone else beside the person.
        "{own}, other@example.net",
        # A name is something to interpret.
        "Paul <{own}>",
        # A line break would write a second header.
        "{own}\nBcc: other@example.net",
    ],
)
async def test_an_account_whose_address_is_not_one_plain_address_is_written_nothing(
    bench: Bench, shape: str
) -> None:
    owner = await bench.connect()
    await _set_account(bench, owner, email=shape.format(own=bench.addresses[owner]))

    assert await _send(owner) is SendRefusal.OWNER_ADDRESS_UNVERIFIED
    assert bench.mailboxes[owner].requests == [] and await bench.sent_rows(owner) == []


async def test_an_account_whose_address_is_the_mailbox_s_own_is_written_nothing(
    bench: Bench,
) -> None:
    owner = await bench.connect()
    await _set_account(bench, owner, email=bench.mailboxes[owner].address.upper())

    assert await _send(owner) is SendRefusal.SAME_ADDRESS
    assert bench.mailboxes[owner].requests == [] and await bench.sent_rows(owner) == []


@pytest.mark.parametrize(
    "stored",
    [
        # The connection recorded no address.
        None,
        # Not a text at all.
        42,
        # Two addresses: which one LIA writes from is nobody's guess.
        "lia@example.org, other@example.net",
    ],
)
async def test_a_mailbox_whose_own_address_cannot_be_read_sends_nothing(
    bench: Bench, stored: object
) -> None:
    owner = await bench.connect()
    kept = dict((await bench.connector(owner)).connector_metadata or {})
    kept.pop(FIELD_OAUTH_ACCOUNT_EMAIL)
    if stored is not None:
        kept[FIELD_OAUTH_ACCOUNT_EMAIL] = stored
    async with AsyncSession(bench.engine) as db:
        await db.execute(
            update(Connector).where(Connector.user_id == owner).values(connector_metadata=kept)
        )
        await db.commit()

    # Without its own address LIA could neither sign the e-mail nor tell it from the
    # person's: the mailbox is as good as not connected.
    assert await _send(owner) is SendRefusal.NOT_CONNECTED
    assert bench.mailboxes[owner].requests == [] and await bench.sent_rows(owner) == []


@pytest.mark.parametrize("status", [ConnectorStatus.ERROR, ConnectorStatus.REVOKED])
async def test_a_mailbox_that_is_not_active_sends_nothing(
    bench: Bench, status: ConnectorStatus
) -> None:
    owner = await bench.connect()
    async with AsyncSession(bench.engine) as db:
        await db.execute(update(Connector).where(Connector.user_id == owner).values(status=status))
        await db.commit()

    assert await _send(owner) is SendRefusal.NOT_CONNECTED
    assert bench.mailboxes[owner].requests == [] and await bench.sent_rows(owner) == []


async def test_a_send_claimed_while_the_mailbox_is_unlinked_writes_nothing(bench: Bench) -> None:
    """A send's row belongs to the connection: one claimed while an unlink removes it waits
    for the unlink's answer, and is written nothing behind it."""
    owner = await bench.connect()
    connector_id = (await bench.connector(owner)).id

    async with AsyncSession(bench.engine) as unlinking:
        held = await locked_connector_for_removal(unlinking, owner, connector_id)
        await forget_exchanges(unlinking, owner)
        await unlinking.delete(held)
        await unlinking.flush()
        leaving = asyncio.create_task(_send(owner))
        await asyncio.sleep(0.3)
        assert not leaving.done()

        await unlinking.commit()

    assert await asyncio.wait_for(leaving, timeout=10) is SendRefusal.NOT_CONNECTED
    assert bench.mailboxes[owner].requests == [] and await bench.sent_rows(owner) == []


async def test_a_switched_off_capability_sends_nothing(
    bench: Bench, monkeypatch: pytest.MonkeyPatch
) -> None:
    owner = await bench.connect()
    monkeypatch.setattr(settings, "lia_mailbox_enabled", False)

    assert await _send(owner) is SendRefusal.SWITCHED_OFF
    assert bench.mailboxes[owner].requests == [] and await bench.sent_rows(owner) == []


# --- the daily ceiling ----------------------------------------------------------------------


async def test_past_the_day_s_ceiling_nothing_leaves(
    bench: Bench, monkeypatch: pytest.MonkeyPatch
) -> None:
    owner = await bench.connect()
    monkeypatch.setattr(settings, "lia_mailbox_sent_per_day", 2)
    async with AsyncSession(bench.engine) as db:
        # Set out a day and one second ago: outside the window the ceiling counts over.
        await LiaMailboxSentRepository(db).claim(
            owner,
            kind=SentKind.NOTICE,
            rfc_message_id="<old@example.org>",
            now=NOW - timedelta(hours=24, seconds=1),
        )
        await db.commit()

    first, second, third = [await _send(owner) for _ in range(3)]

    assert isinstance(first, SentMail) and isinstance(second, SentMail)
    assert third is SendRefusal.DAILY_CAP
    assert bench.mailboxes[owner].calls("send") == 2
    assert len(await bench.sent_rows(owner)) == 3


async def test_the_ceiling_counts_the_whole_day_behind_the_send(
    bench: Bench, monkeypatch: pytest.MonkeyPatch
) -> None:
    owner = await bench.connect()
    monkeypatch.setattr(settings, "lia_mailbox_sent_per_day", 1)
    async with AsyncSession(bench.engine) as db:
        # Set out a day ago less one second: still inside the window.
        await LiaMailboxSentRepository(db).claim(
            owner,
            kind=SentKind.NOTICE,
            rfc_message_id="<earlier@example.org>",
            now=NOW - timedelta(hours=24) + timedelta(seconds=1),
        )
        await db.commit()

    assert await _send(owner) is SendRefusal.DAILY_CAP
    assert bench.mailboxes[owner].calls("send") == 0
    assert len(await bench.sent_rows(owner)) == 1


async def test_two_senders_at_once_never_both_take_the_last_place(
    bench: Bench, monkeypatch: pytest.MonkeyPatch
) -> None:
    owner = await bench.connect()
    monkeypatch.setattr(settings, "lia_mailbox_sent_per_day", 1)

    outcomes = await asyncio.gather(*[_send(owner) for _ in range(4)])

    assert sum(isinstance(outcome, SentMail) for outcome in outcomes) == 1
    assert sum(outcome is SendRefusal.DAILY_CAP for outcome in outcomes) == 3
    assert bench.mailboxes[owner].calls("send") == 1


# --- what the mailbox answers -----------------------------------------------------------------


async def test_a_send_the_mailbox_refuses_is_said_failed(bench: Bench) -> None:
    owner = await bench.connect()
    bench.mailboxes[owner].fail("send", 403)

    assert await _send(owner) is SendRefusal.PROVIDER
    (row,) = await bench.sent_rows(owner)
    assert (row.status, row.reason, row.sent_at) == (SentStatus.FAILED, "refused", None)
    assert row.gmail_message_id is None


async def test_a_send_whose_answer_is_lost_is_unknown_and_never_sent_again(bench: Bench) -> None:
    owner = await bench.connect()
    mailbox = bench.mailboxes[owner]
    mailbox.fail("send", 503, 503, 503)

    # Said apart from a refusal: a caller with another way to write must not take it.
    assert await _send(owner) is SendRefusal.UNKNOWN
    (row,) = await bench.sent_rows(owner)
    # It may have left: the row says so, and one request was made.
    assert (row.status, row.reason, row.sent_at) == (SentStatus.UNKNOWN, "answer_lost", None)
    assert mailbox.calls("send") == 1


async def test_a_refused_token_leaves_the_row_failed_and_the_mailbox_to_reconnect(
    bench: Bench,
) -> None:
    owner = await bench.connect()
    bench.mailboxes[owner].fail("send", 401)

    assert await _send(owner) is SendRefusal.NOT_CONNECTED
    (row,) = await bench.sent_rows(owner)
    assert (row.status, row.reason) == (SentStatus.FAILED, "no_mailbox")
    assert (await bench.connector(owner)).status is ConnectorStatus.ERROR


# --- a stop in the middle -----------------------------------------------------------------------


async def test_a_stop_during_the_send_closes_its_row_as_unknown(
    bench: Bench, monkeypatch: pytest.MonkeyPatch
) -> None:
    owner = await bench.connect()
    started = asyncio.Event()

    async def never_answers(*_: Any, **__: Any) -> dict[str, Any]:
        started.set()
        await asyncio.Event().wait()
        return {}

    monkeypatch.setattr(GoogleLiaMailboxClient, "send_owner_mail", never_answers)
    sending_now = asyncio.create_task(_send(owner))
    await started.wait()

    sending_now.cancel()
    with pytest.raises(asyncio.CancelledError):
        await sending_now

    (row,) = await bench.sent_rows(owner)
    # The request had left: nobody knows what the mailbox did with it.
    assert (row.status, row.reason, row.sent_at) == (SentStatus.UNKNOWN, "interrupted", None)


async def test_a_defect_during_the_send_closes_its_row_too(
    bench: Bench, monkeypatch: pytest.MonkeyPatch
) -> None:
    owner = await bench.connect()

    async def broken(*_: Any, **__: Any) -> dict[str, Any]:
        raise RuntimeError("defect")

    monkeypatch.setattr(GoogleLiaMailboxClient, "send_owner_mail", broken)

    with pytest.raises(RuntimeError):
        await _send(owner)

    (row,) = await bench.sent_rows(owner)
    assert (row.status, row.reason) == (SentStatus.UNKNOWN, "interrupted")


# --- what the door counts (spec §12) --------------------------------------------------------------


def _counted(kind: SentKind, result: str) -> float:
    """How many sends of one kind the door counted under one result."""
    labels = {"kind": kind.value, "result": result}
    return REGISTRY.get_sample_value("lia_mailbox_sent_total", labels) or 0.0


def _every_counted() -> float:
    return sum(
        sample.value
        for family in REGISTRY.collect()
        if family.name == "lia_mailbox_sent"
        for sample in family.samples
        if sample.name == "lia_mailbox_sent_total"
    )


async def test_an_email_that_left_is_counted_by_its_kind(bench: Bench) -> None:
    owner = await bench.connect()
    counted, in_all = _counted(SentKind.ANSWER, "sent"), _every_counted()

    assert isinstance(await _send(owner, kind=SentKind.ANSWER), SentMail)

    assert _counted(SentKind.ANSWER, "sent") == counted + 1
    # One send, one count: nothing is filed twice on the way.
    assert _every_counted() == in_all + 1


async def test_a_send_refused_before_its_row_is_counted_with_why(bench: Bench) -> None:
    owner = await bench.connect(verified=False)
    counted, in_all = _counted(SentKind.TOOL, "owner_address_unverified"), _every_counted()

    assert await _send(owner, kind=SentKind.TOOL) is SendRefusal.OWNER_ADDRESS_UNVERIFIED

    assert _counted(SentKind.TOOL, "owner_address_unverified") == counted + 1
    assert _every_counted() == in_all + 1


async def test_a_send_under_the_switch_is_counted_as_switched_off(
    bench: Bench, monkeypatch: pytest.MonkeyPatch
) -> None:
    owner = await bench.connect()
    monkeypatch.setattr(settings, "lia_mailbox_enabled", False)
    counted = _counted(SentKind.NOTIFICATION, "switched_off")

    assert await _send(owner) is SendRefusal.SWITCHED_OFF

    assert _counted(SentKind.NOTIFICATION, "switched_off") == counted + 1


async def test_past_the_ceiling_a_send_is_counted_as_capped(
    bench: Bench, monkeypatch: pytest.MonkeyPatch
) -> None:
    owner = await bench.connect()
    monkeypatch.setattr(settings, "lia_mailbox_sent_per_day", 0)
    counted = _counted(SentKind.NOTIFICATION, "daily_cap")

    assert await _send(owner) is SendRefusal.DAILY_CAP

    assert _counted(SentKind.NOTIFICATION, "daily_cap") == counted + 1


@pytest.mark.parametrize(
    ("statuses", "result"),
    [
        ((403,), "provider"),
        ((401,), "not_connected"),
        # It may have left: counted apart from a refusal, as the door says it.
        ((503, 503, 503), "unknown"),
    ],
)
async def test_what_the_mailbox_answers_a_send_is_counted_as_the_door_says_it(
    bench: Bench, statuses: tuple[int, ...], result: str
) -> None:
    owner = await bench.connect()
    bench.mailboxes[owner].fail("send", *statuses)
    counted, in_all = _counted(SentKind.NOTICE, result), _every_counted()

    refusal = await _send(owner, kind=SentKind.NOTICE)

    assert isinstance(refusal, SendRefusal) and refusal.value == result
    assert _counted(SentKind.NOTICE, result) == counted + 1
    assert _every_counted() == in_all + 1


async def test_a_send_that_breaks_is_counted_as_unknown(
    bench: Bench, monkeypatch: pytest.MonkeyPatch
) -> None:
    owner = await bench.connect()

    async def broken(*_: Any, **__: Any) -> dict[str, Any]:
        raise RuntimeError("defect")

    monkeypatch.setattr(GoogleLiaMailboxClient, "send_owner_mail", broken)
    counted, in_all = _counted(SentKind.QUESTION, "unknown"), _every_counted()

    with pytest.raises(RuntimeError):
        await _send(owner, kind=SentKind.QUESTION)

    # The request may have left: the row says unknown, and so does the count.
    assert _counted(SentKind.QUESTION, "unknown") == counted + 1
    assert _every_counted() == in_all + 1


async def test_a_send_stopped_midway_is_counted_once(
    bench: Bench, monkeypatch: pytest.MonkeyPatch
) -> None:
    owner = await bench.connect()
    started = asyncio.Event()

    async def never_answers(*_: Any, **__: Any) -> dict[str, Any]:
        started.set()
        await asyncio.Event().wait()
        return {}

    monkeypatch.setattr(GoogleLiaMailboxClient, "send_owner_mail", never_answers)
    counted, in_all = _counted(SentKind.NOTIFICATION, "unknown"), _every_counted()
    sending_now = asyncio.create_task(_send(owner))
    await started.wait()

    sending_now.cancel()
    with pytest.raises(asyncio.CancelledError):
        await sending_now

    assert _counted(SentKind.NOTIFICATION, "unknown") == counted + 1
    assert _every_counted() == in_all + 1
