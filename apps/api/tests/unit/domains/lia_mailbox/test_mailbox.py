"""Reading what arrived in LIA's mailbox since the sweep last stood somewhere.

The real Gmail client reads an in-memory mailbox through its own transport
(``tests/helpers/gmail_mailbox``). What these tests hold: a read lists what arrived after
its position, oldest first, and says where the next read may start; a position Gmail no
longer keeps falls back on a listing bounded to what arrived since the position's
instant, never further back; and a message is read as its headers, in their order.
"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from unittest.mock import MagicMock
from uuid import uuid4

import pytest

from src.core.exceptions import ConnectorAPIError
from src.domains.connectors.lia_mailbox_anchor import MailboxAnchor
from src.domains.lia_mailbox.mailbox import Arrival, list_arrivals, read_arrival
from tests.helpers.gmail_mailbox import GmailMailbox, OpenMailbox
from tests.helpers.lia_mailbox_headers import from_someone_else, from_the_person, written

pytestmark = pytest.mark.unit

CONNECTED_AT = datetime(2026, 12, 23, 8, 0, tzinfo=UTC)
NOW = datetime(2026, 12, 23, 9, 30, tzinfo=UTC)
USER = uuid4()


def _at(minutes: int) -> datetime:
    return CONNECTED_AT + timedelta(minutes=minutes)


def _mailbox(**sizes: int) -> tuple[GmailMailbox, MailboxAnchor]:
    """A mailbox, and the position a connection gave its sweep."""
    mailbox = GmailMailbox(**sizes)
    return mailbox, MailboxAnchor(mailbox.history_id, CONNECTED_AT)


def _fill(mailbox: GmailMailbox, count: int) -> list[str]:
    ids = [f"m{number}" for number in range(1, count + 1)]
    for number, message_id in enumerate(ids, start=1):
        mailbox.receive(message_id, from_someone_else(), at=_at(number))
    return ids


async def _listed(mailbox: GmailMailbox, anchor: MailboxAnchor, pages_max: int = 4):
    async with OpenMailbox(mailbox, USER, MagicMock()) as client:
        return await list_arrivals(client, anchor, pages_max=pages_max, now=NOW)


# --- the history ---------------------------------------------------------------------


async def test_what_arrived_since_the_position_is_listed_oldest_first() -> None:
    mailbox, anchor = _mailbox()
    ids = _fill(mailbox, 3)

    listing = await _listed(mailbox, anchor)

    assert listing.message_ids == tuple(ids)
    # A whole read: the next one starts at the mailbox's position, as of this read.
    assert listing.resume == MailboxAnchor(mailbox.history_id, NOW)
    assert mailbox.calls("history") == 1 and mailbox.calls("get") == 0


async def test_nothing_new_lists_nothing() -> None:
    mailbox, anchor = _mailbox()

    listing = await _listed(mailbox, anchor)

    assert listing.message_ids == ()
    assert listing.resume == MailboxAnchor(anchor.history_id, NOW)


async def test_what_arrived_before_the_position_is_never_listed() -> None:
    mailbox = GmailMailbox()
    _fill(mailbox, 2)
    anchor = MailboxAnchor(mailbox.history_id, CONNECTED_AT)
    mailbox.receive("after", from_the_person(), at=_at(9))

    listing = await _listed(mailbox, anchor)

    assert listing.message_ids == ("after",)


async def test_every_page_of_the_history_is_read() -> None:
    mailbox, anchor = _mailbox(history_page_size=2)
    ids = _fill(mailbox, 5)

    listing = await _listed(mailbox, anchor)

    assert listing.message_ids == tuple(ids)
    assert listing.resume == MailboxAnchor(mailbox.history_id, NOW)
    assert mailbox.calls("history") == 3


async def test_a_read_cut_at_its_pages_resumes_after_the_last_record_it_saw() -> None:
    mailbox, anchor = _mailbox(history_page_size=2)
    ids = _fill(mailbox, 5)

    listing = await _listed(mailbox, anchor, pages_max=2)

    assert listing.message_ids == tuple(ids[:4])
    # The position is the last record read, as of the instant the reader already held:
    # what the cut left behind arrived no later than that.
    assert listing.resume is not None
    assert listing.resume.anchored_at == CONNECTED_AT
    assert listing.resume.history_id not in (anchor.history_id, mailbox.history_id)

    after = await _listed(mailbox, listing.resume)
    assert after.message_ids == (ids[4],)


async def test_a_refusal_of_the_history_that_is_no_expiry_is_raised() -> None:
    mailbox, anchor = _mailbox()
    mailbox.fail("history", 403)

    with pytest.raises(ConnectorAPIError) as refused:
        await _listed(mailbox, anchor)

    assert refused.value.status_code == 403
    assert mailbox.calls("list") == 0


# --- a position Gmail no longer keeps ---------------------------------------------------


async def test_an_expired_position_falls_back_on_what_arrived_since_its_instant() -> None:
    mailbox = GmailMailbox()
    mailbox.receive("before", from_someone_else(), at=CONNECTED_AT - timedelta(hours=1))
    anchor = MailboxAnchor(mailbox.history_id, CONNECTED_AT)
    ids = _fill(mailbox, 3)
    mailbox.forget_history_before(mailbox.history_id)

    listing = await _listed(mailbox, anchor)

    # Never further back than the position's instant, and oldest first.
    assert listing.message_ids == tuple(ids)
    assert listing.resume == MailboxAnchor(mailbox.history_id, NOW)
    # A listing that fits one page asks for one.
    assert mailbox.calls("list") == 1


async def test_what_arrived_at_the_very_instant_of_the_position_is_listed() -> None:
    mailbox, anchor = _mailbox()
    mailbox.receive("on-the-second", from_the_person(), at=CONNECTED_AT)
    mailbox.forget_history_before(mailbox.history_id)

    listing = await _listed(mailbox, anchor)

    # A search by instant reads whole seconds: a duplicate costs nothing, a miss is a loss.
    assert listing.message_ids == ("on-the-second",)


async def test_the_new_position_is_read_before_the_listing_it_covers() -> None:
    mailbox, anchor = _mailbox()
    _fill(mailbox, 1)
    mailbox.forget_history_before(mailbox.history_id)

    await _listed(mailbox, anchor)

    # What arrives between the two is after the position AND may be in the listing:
    # read the other way round, it would be in neither.
    routes = [request.url.path.rsplit("/", 1)[-1] for request in mailbox.requests]
    assert routes == ["history", "profile", "messages"]


async def test_the_fallback_listing_is_bounded_and_keeps_the_newest() -> None:
    mailbox, anchor = _mailbox(list_page_size=2)
    ids = _fill(mailbox, 5)
    mailbox.forget_history_before(mailbox.history_id)

    listing = await _listed(mailbox, anchor, pages_max=2)

    assert listing.message_ids == tuple(ids[1:])
    assert mailbox.calls("list") == 2
    # Bounded, and a listing that left a page unread is NO position to resume from:
    # moving past it would leave behind what that page holds.
    assert listing.resume is None


async def test_a_fallback_listing_that_ends_on_its_last_allowed_page_is_whole() -> None:
    mailbox, anchor = _mailbox(list_page_size=2)
    ids = _fill(mailbox, 4)
    mailbox.forget_history_before(mailbox.history_id)

    listing = await _listed(mailbox, anchor, pages_max=2)

    # Two full pages and nothing after them: everything was reached, the position moves.
    assert listing.message_ids == tuple(ids)
    assert listing.resume == MailboxAnchor(mailbox.history_id, NOW)


async def test_a_message_that_left_the_inbox_is_not_in_the_fallback_listing() -> None:
    mailbox, anchor = _mailbox()
    _fill(mailbox, 2)
    mailbox.forget_history_before(mailbox.history_id)
    async with OpenMailbox(mailbox, USER, MagicMock()) as client:
        await client.trash_email("m1")

        listing = await list_arrivals(client, anchor, pages_max=4, now=NOW)

    assert listing.message_ids == ("m2",)


async def test_a_refused_listing_is_raised() -> None:
    mailbox, anchor = _mailbox()
    mailbox.forget_history_before("1000")
    mailbox.fail("list", 403)

    with pytest.raises(ConnectorAPIError):
        await _listed(mailbox, anchor)


async def test_a_bound_of_no_page_still_reads_one() -> None:
    mailbox, anchor = _mailbox()
    ids = _fill(mailbox, 2)
    mailbox.forget_history_before(mailbox.history_id)

    # A position that moved past a listing nobody read would lose what it covers.
    listing = await _listed(mailbox, anchor, pages_max=0)

    assert listing.message_ids == tuple(ids)


# --- one message -------------------------------------------------------------------------


async def test_a_message_is_read_as_its_headers_in_their_order() -> None:
    mailbox, _ = _mailbox()
    headers = from_the_person()
    mailbox.receive("m1", headers, at=_at(7))

    async with OpenMailbox(mailbox, USER, MagicMock()) as client:
        arrival = await read_arrival(client, "m1", now=NOW)

    assert arrival == Arrival(
        gmail_message_id="m1",
        gmail_thread_id="thread-of-m1",
        received_at=_at(7),
        headers=tuple(headers),
    )
    assert mailbox.requests[-1].url.params["format"] == "metadata"


async def test_a_message_that_states_no_instant_is_dated_by_its_read() -> None:
    mailbox, _ = _mailbox()
    mailbox.receive("m1", from_the_person(), at=_at(7))
    mailbox.without_instant("m1")

    async with OpenMailbox(mailbox, USER, MagicMock()) as client:
        arrival = await read_arrival(client, "m1", now=NOW)

    assert arrival is not None and arrival.received_at == NOW


async def test_a_message_gone_meanwhile_is_none() -> None:
    mailbox, _ = _mailbox()

    async with OpenMailbox(mailbox, USER, MagicMock()) as client:
        assert await read_arrival(client, "gone", now=NOW) is None


async def test_a_refused_read_of_a_message_is_raised() -> None:
    mailbox, _ = _mailbox()
    mailbox.receive("m1", from_the_person(), at=_at(1))
    mailbox.fail("get:m1", 403)

    async with OpenMailbox(mailbox, USER, MagicMock()) as client:
        with pytest.raises(ConnectorAPIError):
            await read_arrival(client, "m1", now=NOW)


# --- what a message answers ---------------------------------------------------------------


def _arrival(*extra: tuple[str, str]) -> Arrival:
    return Arrival("m1", "t1", NOW, tuple(written(extra=extra)))


def test_a_new_thread_names_no_message() -> None:
    assert _arrival().answered_ids == ()


def test_a_reply_names_the_message_it_answers_then_its_thread() -> None:
    arrival = _arrival(
        ("References", "<first@mail.example.com>\r\n <second@mail.example.com>"),
        ("In-Reply-To", "<second@mail.example.com>"),
    )

    # The message answered first, each named once.
    assert arrival.answered_ids == ("<second@mail.example.com>", "<first@mail.example.com>")


def test_header_names_are_read_whatever_their_case() -> None:
    arrival = _arrival(("in-reply-to", "<a@mail.example.com>"), ("REFERENCES", "<b@x.example>"))

    assert arrival.answered_ids == ("<a@mail.example.com>", "<b@x.example>")


def test_what_is_no_message_id_names_nothing() -> None:
    arrival = _arrival(("In-Reply-To", "your message of yesterday <> < > <a b@x>"))

    assert arrival.answered_ids == ()


def test_a_thread_of_any_length_names_a_bounded_number_of_messages() -> None:
    thread = " ".join(f"<m{number}@mail.example.com>" for number in range(500))

    named = _arrival(
        ("References", thread), ("In-Reply-To", "<m499@mail.example.com>")
    ).answered_ids

    # The newest of the thread are kept: they are the ones a reply answers.
    assert named[0] == "<m499@mail.example.com>"
    assert len(named) == 100 and "<m0@mail.example.com>" not in named
    assert "<m498@mail.example.com>" in named
