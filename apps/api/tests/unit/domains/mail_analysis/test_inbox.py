"""What the inbox holds, read cheaply (``mail_analysis.inbox``).

What must hold: the ids are drained page after page, newest first, up to the bound, and a cut
is said; a page that announces a next one and brings nothing new is a failure — never read as
the end of the inbox, and never an endless loop; an empty inbox is an answer; a new mail is
read at the metadata level, fresh, a few at a time; one that cannot be read is counted and
left for the next read; an undated one is dated when it was seen; LIA's own SMS command e-mail
is recognised by its shape; the subject is held to its bound; whether new mails were answered
is asked of the door in pages of its own bound, so no mail goes unasked, and a command e-mail
is never asked about.
"""

from __future__ import annotations

import asyncio
from collections.abc import Mapping, Sequence
from datetime import UTC, datetime
from typing import Any
from zoneinfo import ZoneInfo

import pytest

from src.core.config import settings
from src.core.constants import (
    GMAIL_FORMAT_METADATA,
    MAIL_ANALYSIS_SUBJECT_MAX_CHARS,
    SMS_SEND_CODE_LENGTH,
)
from src.core.mail_reply_state import ReplyMessage, ReplyState
from src.domains.connectors.clients.mail_refs import MessageRefsPage
from src.domains.mail_analysis import inbox
from src.domains.mail_analysis.inbox import (
    InboxIds,
    InboxListingStalledError,
    InboxMail,
    read_answers,
    read_inbox_ids,
    read_new_mails,
)
from tests.helpers.lia_own_mail import LIA_MAILBOX

pytestmark = pytest.mark.unit

_NOW = datetime(2026, 11, 24, 9, 30, tzinfo=UTC)
#: An account that connected no mailbox for LIA.
_NO_MAILBOX: frozenset[str] = frozenset()


class _Mailbox:
    """A client double: pages of ids, and messages read one at a time."""

    def __init__(
        self,
        pages: Sequence[MessageRefsPage] = (),
        messages: Mapping[str, Mapping[str, Any]] | None = None,
        failing: frozenset[str] = frozenset(),
    ) -> None:
        self._pages = list(pages)
        self._messages = dict(messages or {})
        self._failing = failing
        self.asked_pages: list[tuple[str, int, str | None]] = []
        self.reads: list[tuple[str, str, bool]] = []
        self.in_flight = 0
        self.most_in_flight = 0

    async def list_message_refs(
        self, query: str, *, max_results: int, page_token: str | None = None
    ) -> MessageRefsPage:
        self.asked_pages.append((query, max_results, page_token))
        return self._pages.pop(0)

    async def get_message(
        self,
        message_id: str,
        format: str = "full",
        fields: list[str] | None = None,
        use_cache: bool = True,
        **_: object,
    ) -> dict[str, Any]:
        self.reads.append((message_id, format, use_cache))
        self.in_flight += 1
        self.most_in_flight = max(self.most_in_flight, self.in_flight)
        await asyncio.sleep(0)
        self.in_flight -= 1
        if message_id in self._failing:
            raise RuntimeError("provider refused")
        return dict(self._messages[message_id])


def _page(*ids: str, token: str | None = None) -> MessageRefsPage:
    return MessageRefsPage(ids=ids, next_page_token=token)


class TestTheIds:
    async def test_pages_are_drained_until_the_last(self) -> None:
        mailbox = _Mailbox([_page("m5", "m4", token="t2"), _page("m3", "m2")])

        found = await read_inbox_ids(mailbox, "in:inbox", limit=10)

        assert found == InboxIds(ids=("m5", "m4", "m3", "m2"), complete=True)
        assert [token for _query, _size, token in mailbox.asked_pages] == [None, "t2"]

    async def test_the_bound_cuts_and_says_so(self) -> None:
        mailbox = _Mailbox([_page("m5", "m4", token="t2"), _page("m3", "m2", token="t3")])

        found = await read_inbox_ids(mailbox, "in:inbox", limit=3)

        assert found == InboxIds(ids=("m5", "m4", "m3"), complete=False)
        # The last page asked is only what the bound still allows.
        assert mailbox.asked_pages[-1][1] == 1

    async def test_a_page_that_brings_nothing_new_is_a_failure_never_an_end(self) -> None:
        """Read as « the inbox holds no more », a glitch would hide every row past it."""
        mailbox = _Mailbox([_page("m5", token="t2"), _page("m5", token="t3"), _page("m4")])

        with pytest.raises(InboxListingStalledError):
            await read_inbox_ids(mailbox, "in:inbox", limit=10)
        assert len(mailbox.asked_pages) == 2

    async def test_an_empty_inbox_is_an_answer(self) -> None:
        found = await read_inbox_ids(_Mailbox([_page()]), "in:inbox", limit=10)

        assert found == InboxIds(ids=(), complete=True)


def _raw(**overrides: object) -> dict[str, Any]:
    values: dict[str, Any] = {
        "id": "m1",
        "threadId": "t1",
        "from": '"Dupont, Jeanne" <jeanne@example.com>',
        "to": "me@example.com",
        "subject": "Facture de novembre",
        "internalDate": str(int(datetime(2026, 11, 24, 8, 0, tzinfo=UTC).timestamp() * 1000)),
    }
    values.update(overrides)
    return values


class TestTheNewMails:
    async def test_a_new_mail_is_read_at_the_metadata_level_and_fresh(self) -> None:
        mailbox = _Mailbox(messages={"m1": _raw()})

        read = await read_new_mails(mailbox, ["m1"], now=_NOW, lia_addresses=_NO_MAILBOX)

        (mail,) = read.mails
        assert mailbox.reads == [("m1", GMAIL_FORMAT_METADATA, False)]
        assert (mail.message_id, mail.thread_id) == ("m1", "t1")
        assert (mail.sender_name, mail.sender_address) == ("Dupont, Jeanne", "jeanne@example.com")
        assert mail.subject == "Facture de novembre"
        assert mail.received_at == datetime(2026, 11, 24, 8, 0, tzinfo=UTC)
        assert not mail.lia_traffic
        assert read.unreadable == 0

    async def test_a_mail_that_cannot_be_read_is_counted_and_left(self) -> None:
        mailbox = _Mailbox(messages={"m1": _raw()}, failing=frozenset({"m2"}))

        read = await read_new_mails(mailbox, ["m1", "m2"], now=_NOW, lia_addresses=_NO_MAILBOX)

        assert [mail.message_id for mail in read.mails] == ["m1"]
        assert read.unreadable == 1

    async def test_an_undated_mail_is_dated_when_it_was_seen(self) -> None:
        mailbox = _Mailbox(messages={"m1": _raw(internalDate=None)})

        read = await read_new_mails(mailbox, ["m1"], now=_NOW, lia_addresses=_NO_MAILBOX)

        assert read.mails[0].received_at == _NOW

    async def test_lia_s_own_command_mail_is_recognised(self) -> None:
        command = _raw(subject="A" * SMS_SEND_CODE_LENGTH, to="me@example.com", cc="")
        mailbox = _Mailbox(messages={"m1": command})

        read = await read_new_mails(mailbox, ["m1"], now=_NOW, lia_addresses=_NO_MAILBOX)

        assert read.mails[0].lia_traffic

    async def test_an_e_mail_lia_sent_from_its_own_mailbox_is_recognised(self) -> None:
        """Spec 2026-12-23, § 10: LIA's answer or notification is not mail to sort."""
        mailbox = _Mailbox(messages={"m1": _raw(**{"from": f"LIA <{LIA_MAILBOX}>"})})

        read = await read_new_mails(
            mailbox, ["m1"], now=_NOW, lia_addresses=frozenset({LIA_MAILBOX})
        )

        assert read.mails[0].lia_traffic

    async def test_that_sender_is_anyone_s_for_an_account_with_no_mailbox_for_lia(self) -> None:
        mailbox = _Mailbox(messages={"m1": _raw(**{"from": f"LIA <{LIA_MAILBOX}>"})})

        read = await read_new_mails(mailbox, ["m1"], now=_NOW, lia_addresses=_NO_MAILBOX)

        assert not read.mails[0].lia_traffic

    async def test_the_subject_is_held_to_its_bound(self) -> None:
        mailbox = _Mailbox(
            messages={"m1": _raw(subject="x" * (MAIL_ANALYSIS_SUBJECT_MAX_CHARS * 2))}
        )

        read = await read_new_mails(mailbox, ["m1"], now=_NOW, lia_addresses=_NO_MAILBOX)

        assert len(read.mails[0].subject) <= MAIL_ANALYSIS_SUBJECT_MAX_CHARS

    async def test_mails_are_read_a_few_at_a_time(self) -> None:
        ids = [f"m{index}" for index in range(12)]
        mailbox = _Mailbox(messages={message_id: _raw(id=message_id) for message_id in ids})

        read = await read_new_mails(
            mailbox, ids, now=_NOW, lia_addresses=_NO_MAILBOX, concurrency=3
        )

        assert len(read.mails) == 12
        assert mailbox.most_in_flight <= 3


def _new(message_id: str, *, lia_traffic: bool = False) -> InboxMail:
    return InboxMail(
        message_id=message_id,
        thread_id=f"thread-{message_id}",
        received_at=_NOW,
        sender_name="",
        sender_address=f"{message_id}@example.com",
        subject="",
        lia_traffic=lia_traffic,
    )


class TestTheAnswers:
    async def test_every_new_mail_is_asked_in_pages_of_the_door_s_bound(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        answered_at = datetime(2026, 11, 24, 9, 0, tzinfo=UTC)
        asked: list[list[str]] = []

        async def door(
            _client: object, messages: Sequence[Mapping[str, Any]], **_: object
        ) -> dict[str, ReplyState]:
            asked.append([str(message["id"]) for message in messages])
            return {
                str(message["id"]): ReplyState(
                    status="answered",
                    message=ReplyMessage(message_id="reply", at=answered_at),
                    observed_at=_NOW,
                    valid_until=datetime(2026, 11, 24, 10, 0, tzinfo=UTC),
                )
                for message in messages
                if message["id"] == "m3"
            }

        monkeypatch.setattr(settings, "mail_reply_state_max_messages", 2)
        monkeypatch.setattr(inbox, "reply_states_of", door)
        mails = [_new("m1"), _new("m2"), _new("own", lia_traffic=True), _new("m3")]

        answers = await read_answers(_Mailbox(), mails, zone=ZoneInfo("UTC"))

        assert asked == [["m1", "m2"], ["m3"]]
        assert answers == {"m3": answered_at}
