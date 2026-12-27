"""The mail a routine awaits, wherever the person's mailbox keeps it (ADR-322).

« Tell me when Marie replies » read the ten newest unread messages of the INBOX. A reply that
a rule of the person's had filed as it arrived was never announced: the push wake brought the
check forward for it, and the check answered « not met ». Nor was one that ten newer unread
messages hid. So the check reads the inbox as it did, then every folder for the last days.

The three real clients run here, each over a mailbox that answers as its provider does.
"""

from __future__ import annotations

import asyncio
from collections.abc import Callable, Sequence
from datetime import datetime, timedelta
from types import SimpleNamespace
from typing import Any
from uuid import uuid4

import httpx
import pytest
from structlog.testing import capture_logs

from src.core.constants import ROUTINE_MAIL_WATCH_WINDOW_DAYS, ROUTINE_WATCH_MAX_ITEMS
from src.core.exceptions import ConnectorAPIError, ExternalServiceError
from src.domains.briefing.awaited_mail import AwaitedMail, fetch_awaited_mail
from src.domains.briefing.exceptions import ConnectorAccessError, ConnectorNotConfiguredError
from src.domains.connectors.active_client import ClientUnavailable
from tests.helpers.gmail_mailbox import GmailMailbox
from tests.helpers.mail_providers import Mail, open_mailbox
from tests.helpers.owner_identity import FICTIONAL_OWNER
from tests.helpers.watched_mailbox import CHECKED_AT, checked_gmail, serve_checks

pytestmark = pytest.mark.unit

_ME = "robin@example.test"
_MARIE = "Marie Dupont <marie@example.org>"
_AN_HOUR_AGO = CHECKED_AT - timedelta(hours=1)
_BEFORE_THE_WINDOW = CHECKED_AT - timedelta(days=ROUTINE_MAIL_WATCH_WINDOW_DAYS, hours=1)


async def _awaited(query: str) -> list[AwaitedMail]:
    return await fetch_awaited_mail(user=SimpleNamespace(id=uuid4()), query=query)


def _receive(
    mailbox: GmailMailbox,
    message_id: str,
    subject: str = "Re: le devis",
    *,
    sender: str = _MARIE,
    to: str = _ME,
    at: datetime = _AN_HOUR_AGO,
    labels: Sequence[str] = ("INBOX", "UNREAD"),
) -> None:
    headers = [
        ("From", sender),
        ("To", to),
        ("Subject", subject),
        ("Message-ID", f"<{message_id}@mail.example.org>"),
    ]
    mailbox.receive(message_id, headers, at=at, labels=labels)


def _bury(mailbox: GmailMailbox, count: int) -> None:
    """More unread mail than a reading looks at, all of it newer than the reply."""
    for rank in range(count):
        _receive(
            mailbox,
            f"newer-{rank}",
            f"Newsletter {rank}",
            sender="News <news@vendor.example>",
            at=CHECKED_AT - timedelta(minutes=1 + rank / 60),
        )


def _wider_searches(mailbox: GmailMailbox) -> list[str]:
    """The searches of every folder the mailbox was asked."""
    asked = [request.url.params.get("q", "") for request in mailbox.requests]
    return [query for query in asked if "in:anywhere" in query]


@pytest.fixture
def mailbox() -> GmailMailbox:
    return GmailMailbox(address=_ME)


class TestWhereTheReplyIsKept:
    """A mail put away is one the person still awaits, unless they have dealt with it."""

    @pytest.mark.parametrize("filed_under", [(), ("Label_clients",)], ids=["archived", "filed"])
    async def test_a_reply_a_rule_took_out_of_the_inbox_is_a_fact(
        self, mailbox: GmailMailbox, filed_under: tuple[str, ...]
    ) -> None:
        _receive(mailbox, "reply")
        mailbox.take_out_of_the_inbox("reply", *filed_under)

        async with checked_gmail(mailbox):
            assert await _awaited("marie") == [
                AwaitedMail(identity="reply", subject="Re: le devis")
            ]

    @pytest.mark.parametrize(
        "labels",
        [("UNREAD", "TRASH"), ("UNREAD", "SPAM"), ("Label_clients",)],
        ids=["trashed", "spam", "read"],
    )
    async def test_a_mail_the_person_is_done_with_is_none(
        self, mailbox: GmailMailbox, labels: tuple[str, ...]
    ) -> None:
        _receive(mailbox, "reply", labels=labels)

        async with checked_gmail(mailbox):
            assert await _awaited("marie") == []

    async def test_a_mail_filed_before_the_window_is_none(self, mailbox: GmailMailbox) -> None:
        """A folder of old unread mail does not fire whole the day the watch is posted."""
        _receive(mailbox, "reply", at=_BEFORE_THE_WINDOW, labels=("UNREAD",))

        async with checked_gmail(mailbox):
            assert await _awaited("marie") == []

    async def test_the_inbox_has_no_window(self, mailbox: GmailMailbox) -> None:
        _receive(mailbox, "reply", at=_BEFORE_THE_WINDOW)

        async with checked_gmail(mailbox):
            assert [mail.identity for mail in await _awaited("marie")] == ["reply"]

    async def test_what_the_person_wrote_to_somebody_else_is_none(
        self, mailbox: GmailMailbox
    ) -> None:
        _receive(mailbox, "mine", "Le devis", sender=_ME, to=_MARIE, labels=("SENT", "UNREAD"))

        async with checked_gmail(mailbox):
            assert await _awaited("devis") == []

    async def test_a_note_the_person_sent_themself_is_a_fact(self, mailbox: GmailMailbox) -> None:
        _receive(mailbox, "note", "Le devis", sender=_ME, labels=("SENT", "UNREAD"))

        async with checked_gmail(mailbox):
            assert [mail.identity for mail in await _awaited("devis")] == ["note"]


class TestWhatHidesAReply:
    @pytest.mark.parametrize("newer", [12, ROUTINE_WATCH_MAX_ITEMS + 5])
    async def test_newer_unread_mail_hides_none(self, mailbox: GmailMailbox, newer: int) -> None:
        _receive(mailbox, "reply")
        _bury(mailbox, newer)

        async with checked_gmail(mailbox):
            assert [mail.identity for mail in await _awaited("Marie")] == ["reply"]

    async def test_a_mail_both_readings_find_is_one_fact(self, mailbox: GmailMailbox) -> None:
        _receive(mailbox, "reply")

        async with checked_gmail(mailbox):
            assert [mail.identity for mail in await _awaited("Marie")] == ["reply"]

    async def test_a_part_of_a_word_is_found_in_the_inbox_alone(
        self, mailbox: GmailMailbox
    ) -> None:
        """The limit of a search by whole words, stated: the inbox is read without one."""
        _receive(mailbox, "in-the-inbox", "Les factures de mars")
        _receive(mailbox, "filed", "Les factures d'avril", labels=("UNREAD",))

        async with checked_gmail(mailbox):
            assert [mail.identity for mail in await _awaited("factur")] == ["in-the-inbox"]

    async def test_more_than_a_check_reads_is_said_as_a_count(self, mailbox: GmailMailbox) -> None:
        for rank in range(ROUTINE_WATCH_MAX_ITEMS + 1):
            _receive(mailbox, f"reply-{rank}", labels=("UNREAD",))

        async with checked_gmail(mailbox):
            with capture_logs() as logs:
                assert len(await _awaited("marie")) == ROUTINE_WATCH_MAX_ITEMS

        [cut] = [log for log in logs if log["event"] == "awaited_mail_window_cut"]
        assert cut["read"] == ROUTINE_WATCH_MAX_ITEMS
        assert "marie" not in str(cut).lower()


class TestTheWordSearched:
    """The query is the person's words: never a search the mailbox would obey."""

    @pytest.mark.parametrize(
        ("query", "word"),
        [
            ("Marie", "marie"),
            ("devis signé", "devis"),
            ("in:trash", "trash"),
            ("-foobar", "foobar"),
            ('"devis"', "devis"),
            ("{a facture}", "facture"),
            ("is:read OR facture", "facture"),
            ("marie@example.org", "example"),
        ],
    )
    async def test_its_longest_plain_word_narrows_the_search(
        self, mailbox: GmailMailbox, query: str, word: str
    ) -> None:
        async with checked_gmail(mailbox):
            await _awaited(query)

        [searched] = _wider_searches(mailbox)
        since = int((CHECKED_AT - timedelta(days=ROUTINE_MAIL_WATCH_WINDOW_DAYS)).timestamp())
        assert searched == f"is:unread in:anywhere -in:trash -in:spam after:{since} {word}"

    @pytest.mark.parametrize("query", ["OR", "not", "réunion", "re\u0301union", "l'été", "会议"])
    async def test_one_with_no_plain_word_narrows_nothing(
        self, mailbox: GmailMailbox, query: str
    ) -> None:
        """A piece of « réunion » (« union ») would exclude the very mail awaited."""
        _receive(mailbox, "reply", f"Objet : {query}", labels=("UNREAD",))

        async with checked_gmail(mailbox):
            assert [mail.identity for mail in await _awaited(query)] == ["reply"]

        [searched] = _wider_searches(mailbox)
        assert searched.rpartition(" ")[2].startswith("after:")


class TestWhatACheckCosts:
    async def test_an_unmatched_mailbox_reads_the_inbox_and_searches_once_more(
        self, mailbox: GmailMailbox
    ) -> None:
        _bury(mailbox, 4)

        async with checked_gmail(mailbox):
            assert await _awaited("marie") == []

        assert (mailbox.calls("list"), mailbox.calls("get")) == (2, 4)

    async def test_filed_mail_is_read_by_its_headers_alone(self, mailbox: GmailMailbox) -> None:
        _receive(mailbox, "reply", labels=("UNREAD",))

        async with checked_gmail(mailbox):
            assert len(await _awaited("marie")) == 1

        asked = [request.url.params.get("format") for request in mailbox.requests]
        assert [form for form in asked if form] == ["metadata"]

    async def test_an_empty_query_opens_nothing(self, mailbox: GmailMailbox) -> None:
        async with checked_gmail(mailbox):
            assert await _awaited("  ") == []

        assert mailbox.requests == []


def _refusing_the_wider_search(
    mailbox: GmailMailbox, answer: Callable[[httpx.Request], httpx.Response]
) -> httpx.MockTransport:
    """The mailbox, but for its search of every folder."""
    serves = mailbox.transport()

    def handle(request: httpx.Request) -> httpx.Response:
        if "in:anywhere" in request.url.params.get("q", ""):
            return answer(request)
        return serves.handle_request(request)

    return httpx.MockTransport(handle)


def _forbidden(_request: httpx.Request) -> httpx.Response:
    return httpx.Response(403, json={"error": {"code": 403, "message": "scripted"}})


def _unreachable(request: httpx.Request) -> httpx.Response:
    raise httpx.ConnectError("scripted", request=request)


class TestAReadingThatFails:
    """« Not met » is said of a mailbox read whole, never of one half read."""

    @pytest.mark.parametrize(
        ("answer", "failure"),
        [(_forbidden, ConnectorAPIError), (_unreachable, ExternalServiceError)],
    )
    async def test_with_nothing_found_the_check_could_not_tell(
        self,
        mailbox: GmailMailbox,
        answer: Callable[[httpx.Request], httpx.Response],
        failure: type[Exception],
    ) -> None:
        _bury(mailbox, 1)

        async with checked_gmail(mailbox, transport=_refusing_the_wider_search(mailbox, answer)):
            with pytest.raises(failure):
                await _awaited("marie")

    @pytest.mark.parametrize("answer", [_forbidden, _unreachable])
    async def test_what_the_inbox_holds_is_served_and_the_failure_logged(
        self, mailbox: GmailMailbox, answer: Callable[[httpx.Request], httpx.Response]
    ) -> None:
        _receive(mailbox, "reply")

        async with checked_gmail(mailbox, transport=_refusing_the_wider_search(mailbox, answer)):
            with capture_logs() as logs:
                assert [mail.identity for mail in await _awaited("marie")] == ["reply"]

        [failed] = [log for log in logs if log["event"] == "awaited_mail_wider_reading_failed"]
        assert failed["log_level"] == "warning"
        assert failed["error_type"] in {"ConnectorAPIError", "ExternalServiceError"}
        assert "marie" not in str(failed).lower()

    async def test_a_check_cancelled_meanwhile_is_cancelled(self, mailbox: GmailMailbox) -> None:
        def cancelled(_request: httpx.Request) -> httpx.Response:
            raise asyncio.CancelledError

        _receive(mailbox, "reply")

        async with checked_gmail(mailbox, transport=_refusing_the_wider_search(mailbox, cancelled)):
            with pytest.raises(asyncio.CancelledError):
                await _awaited("marie")

    @pytest.mark.parametrize("listing", ["/me/mailFolders/inbox/messages", "/me/messages"])
    async def test_a_transport_failure_is_the_connector_s(
        self, monkeypatch: pytest.MonkeyPatch, listing: str
    ) -> None:
        """What a client lets through is classified as the briefing's own reading is."""
        client, server = open_mailbox("microsoft", [], monkeypatch)
        asked: list[str] = []

        async def timed_out(method: str, endpoint: str, *rest: Any, **named: Any) -> dict[str, Any]:
            asked.append(endpoint)
            if endpoint == listing:
                raise TimeoutError
            return await server.request(method, endpoint, *rest, **named)

        monkeypatch.setattr(client, "_make_request", timed_out)
        serve_checks(monkeypatch, client)

        with pytest.raises(ConnectorAccessError) as refused:
            await _awaited("marie")
        assert (refused.value.source, refused.value.error_code) == ("email", "connector_network")
        assert asked[-1] == listing

    async def test_no_mailbox_and_no_credentials_are_two_answers(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        serve_checks(monkeypatch, ClientUnavailable.NO_CREDENTIALS)
        with pytest.raises(ConnectorAccessError) as refused:
            await _awaited("marie")
        assert refused.value.error_code == "connector_oauth_expired"

        serve_checks(monkeypatch, None)
        with pytest.raises(ConnectorNotConfiguredError):
            await _awaited("marie")


#: The day the messages of ``mail_providers`` arrived, once the last of them has.
_OUTLOOK_NOW = datetime.fromisoformat("2026-12-08T18:00:00+00:00")
_REPLY = Mail("Re: le devis", sender=_MARIE, to=_ME, message_id="<reply@example.org>")


def _kept_in(folder: str, *, read: bool = False, received: str = "") -> Mail:
    """Marie's reply, in a folder Graph names by its id."""
    return Mail(
        _REPLY.subject,
        sender=_REPLY.sender,
        to=_ME,
        message_id=_REPLY.message_id,
        filed=folder,
        read=read,
        received=received,
    )


class TestOutlook:
    """One request lists a page whatever its size: the window is read whole, with no word."""

    async def test_a_reply_a_rule_filed_is_a_fact(self, monkeypatch: pytest.MonkeyPatch) -> None:
        client, _server = open_mailbox("microsoft", [_kept_in("id-of-clients")], monkeypatch)
        serve_checks(monkeypatch, client, now=_OUTLOOK_NOW)

        assert [mail.subject for mail in await _awaited("marie")] == ["Re: le devis"]

    @pytest.mark.parametrize(
        "mail",
        [
            _kept_in("id-of-deleteditems"),
            _kept_in("id-of-junkemail"),
            _kept_in("id-of-clients", read=True),
            _kept_in("id-of-clients", received="2026-12-05T17:59:00Z"),
        ],
        ids=["trashed", "junk", "read", "before the window"],
    )
    async def test_a_mail_the_person_is_done_with_is_none(
        self, monkeypatch: pytest.MonkeyPatch, mail: Mail
    ) -> None:
        client, _server = open_mailbox("microsoft", [mail], monkeypatch)
        serve_checks(monkeypatch, client, now=_OUTLOOK_NOW)

        assert await _awaited("marie") == []

    async def test_newer_unread_mail_hides_none(self, monkeypatch: pytest.MonkeyPatch) -> None:
        newer = [Mail(f"Newsletter {rank}") for rank in range(60)]
        client, _server = open_mailbox("microsoft", [*newer, _REPLY], monkeypatch)
        serve_checks(monkeypatch, client, now=_OUTLOOK_NOW)

        assert [mail.subject for mail in await _awaited("marie")] == ["Re: le devis"]

    async def test_no_word_is_searched(self, monkeypatch: pytest.MonkeyPatch) -> None:
        """A word would trade the date and the order for Graph's own ranking, and a count of
        places between two pages."""
        client, server = open_mailbox("microsoft", [_kept_in("id-of-clients")], monkeypatch)
        serve_checks(monkeypatch, client, now=_OUTLOOK_NOW)
        asked: list[dict[str, Any]] = []

        async def request(
            method: str, endpoint: str, params: dict[str, Any] | None = None, **named: Any
        ) -> dict[str, Any]:
            if endpoint == "/me/messages":
                asked.append(params or {})
            return await server.request(method, endpoint, params, **named)

        monkeypatch.setattr(client, "_make_request", request)
        assert len(await _awaited("marie")) == 1

        [listing] = asked
        assert "$search" not in listing
        assert listing["$filter"] == "receivedDateTime ge 2026-12-05T18:00:00Z and isRead eq false"

    async def test_a_mail_filed_once_announced_is_not_a_new_one(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """Graph gives a message another id when it moves."""
        identities = []
        for mails in ([_REPLY], [_kept_in("id-of-clients"), Mail("Bonjour")]):
            client, server = open_mailbox("microsoft", mails, monkeypatch)
            serve_checks(monkeypatch, client, now=_OUTLOOK_NOW)
            [found] = await _awaited("marie")
            identities.append(found.identity)
            assert server.reads == 0

        assert identities == ["<reply@example.org>"] * 2


class TestIcloud:
    """IMAP searches one folder at a time: a check reads the inbox, further than it did."""

    @pytest.mark.parametrize("query", ["marie", "devis", "Réunion"])
    async def test_the_inbox_is_read_past_the_newest(
        self, monkeypatch: pytest.MonkeyPatch, query: str
    ) -> None:
        reply = Mail("Réunion : le devis", sender=_MARIE, to=_ME, message_id="<reply@example.org>")
        newer = [Mail(f"Newsletter {rank}") for rank in range(12)]
        client, _server = open_mailbox("apple", [*newer, reply], monkeypatch)
        serve_checks(monkeypatch, client, now=_OUTLOOK_NOW)

        assert await _awaited(query) == [
            AwaitedMail(identity="<reply@example.org>", subject="Réunion : le devis")
        ]


def test_the_person_of_these_tests_is_the_fictional_one() -> None:
    """Who wrote a mail is read from the identity: the mailbox's address must be theirs."""
    assert _ME in FICTIONAL_OWNER.addresses
