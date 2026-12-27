"""An iCloud search carries the words the person wrote, whatever their script.

``imap_tools`` writes a search in US-ASCII: « réunion », « Hélène » or a Chinese word raised
``UnicodeEncodeError`` before anything was sent, in every listing of the client (2026-12-27).
A quoted string holds 7-bit characters alone (RFC 3501 §4.3 and its grammar), so such a word
leaves as a LITERAL, its octets counted, under ``CHARSET UTF-8``.

No iCloud account can be measured (ADR-344): the real ``imaplib`` and ``imap_tools`` talk here
to a server that follows the RFC to the letter (``imap_wire``) and may refuse the charset.
What Apple's own servers answer is not known, so a refusal is said, never read as « no mail ».
"""

from __future__ import annotations

import ast
from collections.abc import Awaitable, Callable, Iterator
from dataclasses import dataclass
from datetime import UTC, datetime
from email.message import EmailMessage
from imaplib import IMAP4
from pathlib import Path
from traceback import format_exception
from typing import Any, Final
from unittest.mock import AsyncMock, MagicMock
from uuid import UUID

import pytest
from imap_tools import AND, NOT, MailBox
from imap_tools.errors import MailboxUidsError
from structlog.testing import capture_logs

from src.core.field_names import FIELD_MAILBOX_DRAFT_ID
from src.core.read_budget import ReadCallBudget, ReadCallLimit, read_call_budget
from src.domains.connectors.clients import apple_imap
from src.domains.connectors.clients.apple_email_client import AppleEmailClient
from src.domains.connectors.clients.apple_imap import authenticated_imap_mailbox, search_uids
from src.domains.connectors.clients.mail_folders import SEARCH_CHARACTERS_REFUSED
from src.domains.connectors.clients.normalizers.imap_handles import read_message_handle
from src.domains.connectors.schemas import AppleCredentials
from tests.unit.domains.connectors.clients.imap_wire import WireImapServer, plug_imap_wire

pytestmark = pytest.mark.unit

OWNER: Final = UUID(int=7)
_WHEN: Final = datetime(2026, 12, 8, 9, tzinfo=UTC)
#: 会议 « meeting », 王小明 a name: three octets a character in UTF-8.
_CHINESE_WORD: Final = "\u4f1a\u8bae"
_CHINESE_NAME: Final = "\u738b\u5c0f\u660e"


def _mail(sender: str, subject: str, body: str = "Words.") -> EmailMessage:
    message = EmailMessage()
    message["From"], message["To"] = sender, "jane@icloud.com"
    message["Subject"], message["Date"] = subject, "Tue, 08 Dec 2026 09:00:00 +0000"
    message.set_content(body)
    return message


@dataclass(slots=True)
class _Mailbox:
    """The client under test, the server it talks to and what surrounds it."""

    server: WireImapServer
    client: AppleEmailClient
    breaker: MagicMock
    slept: AsyncMock

    async def search(self, query: str, **options: Any) -> list[int]:
        """The UIDs one page of a search lists, in its order."""
        page = await self.client.search_emails(query, use_cache=False, headers_only=True, **options)
        return [_uid(message["id"]) for message in page["messages"]]


def _uid(message_id: str) -> int:
    location = read_message_handle(message_id.removeprefix("d."))
    assert location is not None
    return int(location.uid)


@pytest.fixture
def icloud(monkeypatch: pytest.MonkeyPatch) -> _Mailbox:
    """An inbox of four mails, read by the real client through the real libraries."""
    server = WireImapServer()
    for uid, message in {
        11: _mail("Hélène Dupré <helene@example.com>", "Réunion de rentrée"),
        12: _mail("Paul <paul@example.com>", "Réunion du 12"),
        13: _mail("Paul <paul@example.com>", "Union meeting"),
        14: _mail(f"{_CHINESE_NAME} <wang@example.com>", f"{_CHINESE_WORD} 12"),
    }.items():
        server.deliver(uid, message, received=_WHEN)
    plug_imap_wire(monkeypatch, server)
    client = AppleEmailClient(
        user_id=OWNER,
        credentials=AppleCredentials(apple_id="jane@icloud.com", app_password="abcd-efgh"),
        connector_service=MagicMock(),
    )
    breaker = MagicMock(check=AsyncMock(), record_success=AsyncMock(), record_failure=AsyncMock())
    slept = AsyncMock()
    monkeypatch.setattr(client, "_rate_limit", AsyncMock())
    monkeypatch.setattr(client, "_get_circuit_breaker", MagicMock(return_value=breaker))
    monkeypatch.setattr("asyncio.sleep", slept)
    return _Mailbox(server, client, breaker, slept)


@pytest.fixture
def session(icloud: _Mailbox) -> Iterator[MailBox]:
    """One open session on that inbox."""
    with authenticated_imap_mailbox(MailBox, "jane@icloud.com", "abcd-efgh") as mailbox:
        yield mailbox


class TestAWordIsFound:
    async def test_with_its_accents(self, icloud: _Mailbox) -> None:
        assert await icloud.search("réunion") == [12, 11]

        # Eight OCTETS for seven characters, asked for before they are sent.
        assert icloud.server.searches() == [
            "UID SEARCH CHARSET UTF-8 (TEXT {8}\r\nréunion)\r\n".encode()
        ]

    async def test_in_chinese(self, icloud: _Mailbox) -> None:
        assert await icloud.search(_CHINESE_WORD) == [14]

    async def test_beside_another_one(self, icloud: _Mailbox) -> None:
        assert await icloud.search("from:Hélène subject:réunion") == [11]

        assert icloud.server.searches() == [
            "UID SEARCH CHARSET UTF-8 (FROM {8}\r\nHélène SUBJECT {8}\r\nréunion)\r\n".encode()
        ]

    async def test_left_out_when_it_is_negated(self, icloud: _Mailbox) -> None:
        assert await icloud.search("-from:Hélène subject:réunion") == [12]

    async def test_among_criteria_that_need_no_literal(self, icloud: _Mailbox) -> None:
        found = await icloud.search("from:paul@example.com after:2026/12/01 subject:réunion")

        assert found == [12]
        assert icloud.server.searches() == [
            b"UID SEARCH CHARSET UTF-8 "
            b'(SINCE 1-Dec-2026 FROM "paul@example.com" SUBJECT {8}\r\nr\xc3\xa9union)\r\n'
        ]

    async def test_with_the_quotes_and_backslashes_it_holds(
        self, icloud: _Mailbox, session: MailBox
    ) -> None:
        """A quoted string escapes them, a literal is the text itself."""
        words = 'le "café" C:\\été'
        icloud.server.deliver(15, _mail("Paul <paul@example.com>", words), received=_WHEN)

        assert search_uids(session, AND(subject=words)) == ["15"]

    async def test_beside_plain_text_that_holds_quotes(
        self, icloud: _Mailbox, session: MailBox
    ) -> None:
        """The plain string stays quoted, and what looks like a string in it opens none."""
        plain = 'the "Bay" ({3}'
        icloud.server.deliver(
            15, _mail("Paul <paul@example.com>", "Été", f"See {plain}"), received=_WHEN
        )

        assert search_uids(session, AND(text=plain, subject="Été")) == ["15"]
        assert search_uids(session, AND(NOT(text=plain), subject="Été")) == []


class TestEveryListing:
    """The three listings of the client share one search (``apple_listing.page_below``)."""

    async def test_the_second_page_goes_on_below_the_first(self, icloud: _Mailbox) -> None:
        first = await icloud.client.search_emails(
            "réunion", max_results=1, use_cache=False, headers_only=True
        )

        assert await icloud.search("réunion", page_token=first["next_page_token"]) == [11]

    async def test_the_ids_of_a_query(self, icloud: _Mailbox) -> None:
        page = await icloud.client.list_message_refs("réunion", max_results=10)

        assert [_uid(message_id) for message_id in page.ids] == [12, 11]

    async def test_the_drafts(self, icloud: _Mailbox) -> None:
        for uid, subject in ((3, "Réunion à préparer"), (4, "Holiday")):
            icloud.server.deliver(uid, _mail("jane", subject), received=_WHEN, folder="Drafts")

        page = await icloud.client.list_drafts("réunion", max_results=10)

        assert [_uid(draft[FIELD_MAILBOX_DRAFT_ID]) for draft in page["messages"]] == [3]
        assert page["resultSizeEstimate"] == 1


async def test_a_plain_search_leaves_as_it_always_did(icloud: _Mailbox) -> None:
    assert await icloud.search('subject:"union meeting" -from:helene@example.com') == [13]

    assert icloud.server.searches() == [
        b"UID SEARCH CHARSET US-ASCII "
        b'(NOT (FROM "helene@example.com") SUBJECT "union meeting")\r\n'
    ]


#: What a server may answer a search it cannot serve in UTF-8 (RFC 3501 §6.4.4).
_DEFINITIVE: Final = (
    "NO [BADCHARSET (US-ASCII)] reunion-word",
    "NO cannot search that charset: reunion-word",
    "BAD could not parse reunion-word",
)


@pytest.mark.parametrize("at_once", [True, False], ids=["for its text", "once whole"])
@pytest.mark.parametrize("answer", _DEFINITIVE, ids=["BADCHARSET", "NO", "BAD"])
class TestAServerThatRefuses:
    @pytest.fixture(autouse=True)
    def _refusal(self, icloud: _Mailbox, answer: str, at_once: bool) -> None:
        icloud.server.utf8_refusal = answer
        icloud.server.refuses_before_the_text = at_once

    async def test_is_told_once_and_the_session_is_closed(self, icloud: _Mailbox) -> None:
        with pytest.raises(ValueError, match="plain ASCII") as refused:
            await icloud.search("réunion")

        assert str(refused.value) == SEARCH_CHARACTERS_REFUSED
        # An answer, not an outage: sent again, it would open the breaker every iCloud
        # mailbox shares.
        assert len(icloud.server.searches()) == 1
        icloud.slept.assert_not_awaited()
        icloud.breaker.record_failure.assert_not_awaited()
        assert icloud.server.commands[-1] == "LOGOUT"

    async def test_leaves_no_word_behind(self, icloud: _Mailbox) -> None:
        """A server may quote the search in its answer: neither a log nor the error does."""
        with capture_logs() as logs, pytest.raises(ValueError) as refused:
            await icloud.search("réunion")

        told = [line for line in logs if line["log_level"] != "debug"]
        assert [line["event"] for line in told] == ["apple_search_characters_refused"]
        assert "reunion-word" not in repr(told)
        assert "reunion-word" not in "".join(format_exception(refused.value))

    async def test_leaves_the_session_fit_for_another_search(self, session: MailBox) -> None:
        with pytest.raises(ValueError):
            search_uids(session, AND(text="réunion"))

        assert session.client.literal is None
        assert search_uids(session, AND(text="meeting")) == ["13"]


async def test_a_server_that_cannot_answer_now_is_asked_again(icloud: _Mailbox) -> None:
    """RFC 5530 names a passing trouble: that one is no refusal of the characters."""
    icloud.server.utf8_refusal = "NO [UNAVAILABLE] try later"

    with pytest.raises(MailboxUidsError):
        await icloud.search("réunion")

    assert len(icloud.server.searches()) == 4
    icloud.breaker.record_failure.assert_awaited_once()


class TestNothingIsLeftHalfSaid:
    def test_a_line_break_reaches_no_command(self, icloud: _Mailbox, session: MailBox) -> None:
        """Sent after a literal, it would end the search and open a command of its own."""
        with pytest.raises(ValueError):
            search_uids(session, AND(subject="été", text="a\r\nX1 UID EXPUNGE 1:*"))

        assert icloud.server.searches() == []

    def test_no_text_waits_for_the_next_command(self, icloud: _Mailbox, session: MailBox) -> None:
        """``imaplib`` keeps a literal it never sent, and appends it to what comes next."""
        session.client.untagged_responses["READ-ONLY"] = [b""]
        with pytest.raises(IMAP4.readonly):
            search_uids(session, AND(text="réunion"))
        del session.client.untagged_responses["READ-ONLY"]

        assert session.client.literal is None
        assert icloud.server.searches() == []

    def test_a_server_asking_for_more_than_the_search_ends_the_session(
        self, icloud: _Mailbox, session: MailBox, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.setattr(icloud.server, "answer", lambda _pieces: b"+ and then?\r\n")

        with pytest.raises(IMAP4.abort):
            search_uids(session, AND(text="réunion"))

        monkeypatch.undo()


class TestABoundedRead:
    """A read of a proactive discussion pays for each frame it sends (``bounded_imap``), and
    its model may write any word: ``imaplib`` sends a literal, then the end of its line."""

    #: CAPABILITY, LOGIN, SELECT, UID SEARCH, the literal, its line end, UID FETCH.
    _FRAMES: Final = 7

    async def test_pays_for_the_text_it_sends(self, icloud: _Mailbox) -> None:
        budget = ReadCallBudget(owner=OWNER, limit=self._FRAMES)
        with read_call_budget(budget):
            assert await icloud.search("réunion") == [12, 11]

        assert budget.calls == self._FRAMES

    @pytest.mark.parametrize("limit", range(3, _FRAMES))
    async def test_stops_where_its_allowance_does(self, icloud: _Mailbox, limit: int) -> None:
        budget = ReadCallBudget(owner=OWNER, limit=limit)
        with read_call_budget(budget), pytest.raises(ReadCallLimit):
            await icloud.search("réunion")

        assert budget.calls == limit


#: The searches of the Apple client outside the door, and what they alone may carry: UIDs,
#: the whole folder, a ``Message-ID``. ``_headers`` is handed UIDs or the names of
#: conversations, which ``conversation_opening`` and ``names_a_conversation`` keep in ASCII.
_ELSEWHERE: Final = {"search_uids", "_headers"}
_PLAIN_KEYS: Final = {"uid", "header"}


def _is_plain(call: ast.Call) -> bool:
    """Whether a search states UIDs, a ``Message-ID`` or the whole folder."""
    if not call.args:
        return any(keyword.arg == "uid_list" for keyword in call.keywords)
    criteria = call.args[0]
    if isinstance(criteria, ast.Constant):
        return criteria.value == "ALL"
    return (
        isinstance(criteria, ast.Call)
        and ast.unparse(criteria.func) == "AND"
        and not criteria.args
        and {keyword.arg for keyword in criteria.keywords} <= _PLAIN_KEYS
    )


def test_what_a_person_wrote_is_searched_through_one_door() -> None:
    """``mailbox.uids`` and ``mailbox.fetch`` encode in US-ASCII: a search holding a person's
    words that called them would fail on the first accent."""
    strays, seen = [], 0
    for module in sorted(Path(apple_imap.__file__).parent.glob("apple_*.py")):
        for function in ast.walk(ast.parse(module.read_text(encoding="utf-8"))):
            if not isinstance(function, ast.FunctionDef | ast.AsyncFunctionDef):
                continue
            for call in ast.walk(function):
                if not (
                    isinstance(call, ast.Call)
                    and ast.unparse(call.func) in {"mailbox.uids", "mailbox.fetch"}
                ):
                    continue
                seen += 1
                if function.name not in _ELSEWHERE and not _is_plain(call):
                    strays.append(f"{module.name}:{call.lineno} {ast.unparse(call)}")

    assert seen > 10
    assert strays == []


_Read = Callable[[AppleEmailClient], Awaitable[Any]]


@pytest.mark.parametrize(
    "read",
    [
        pytest.param(lambda client: client.search_emails("réunion", headers_only=True), id="mail"),
        pytest.param(lambda client: client.list_message_refs("réunion", max_results=5), id="ids"),
        pytest.param(lambda client: client.list_drafts("réunion"), id="drafts"),
    ],
)
async def test_no_listing_reads_a_refusal_as_an_empty_mailbox(
    icloud: _Mailbox, read: _Read
) -> None:
    icloud.server.deliver(3, _mail("jane", "Plan"), received=_WHEN, folder="Drafts")
    icloud.server.utf8_refusal = "NO [BADCHARSET (US-ASCII)] not that one"

    with pytest.raises(ValueError, match="plain ASCII"):
        await read(icloud.client)
