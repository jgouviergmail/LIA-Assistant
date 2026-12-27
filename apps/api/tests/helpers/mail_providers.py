"""One person's mailbox, served by the three mail clients LIA ships.

A rule that must hold on every provider is proven on the real clients, each over a transport
that pages the way its provider does, never on a double written to agree with the rule:

- Gmail: a list of ids, then one read per hit; every request says its own page size, a FULL
  page names a next one even when nothing is left (the last page came back empty), and a
  token names the message where the page stopped, never a place: the list one message
  shorter, the next page starts where it did (both measured on a real mailbox, 2026-12-25);
- Graph: one listing of heads, holding only the fields it was asked (``$select``), sorted
  and filtered on the date it was asked; a word search takes neither, and lists the newest
  first. Its own continuation is a url that repeats the request and counts places
  (``$skip``): the FIRST request's page size, whatever the next asks. A listing of every
  folder says of a message the id of its folder, never the folder's role. A request Graph
  documents as refused fails the test;
- IMAP: a search of the folder's numbers, then the messages fetched by number
  (``imap_fakes.FakeImap``).

The mailbox lives between two readings, as a real one does: a message is archived, another
arrives (:meth:`MailServer.archive`, :meth:`MailServer.receive`), and each keeps its id.
"""

from __future__ import annotations

import re
from collections.abc import Iterator, Mapping, Sequence
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from email import message_from_bytes
from email.message import EmailMessage
from typing import Any, Final
from unittest.mock import AsyncMock, MagicMock
from urllib.parse import parse_qs, unquote, urlencode, urlsplit
from uuid import uuid4

import pytest

from src.core.config import settings
from src.core.constants import MAIL_SEARCH_PAGES_MAX, MICROSOFT_GRAPH_BASE_URL
from src.domains.connectors.clients.apple_email_client import AppleEmailClient
from src.domains.connectors.clients.google_gmail_client import GoogleGmailClient
from src.domains.connectors.clients.mail_moves import UnreadCounts
from src.domains.connectors.clients.microsoft_outlook_client import MicrosoftOutlookClient
from src.domains.connectors.clients.protocols import EmailClientProtocol
from src.domains.connectors.schemas import AppleCredentials, ConnectorCredentials
from tests.unit.domains.connectors.clients.imap_fakes import FakeImap

#: Every mail provider LIA serves; a suite parametrises over it.
PROVIDERS: Final = ("google", "microsoft", "apple")

ME: Final = "jeanne@example.org"
#: More messages to pass over than one search ever reads, whatever a page costs.
BEYOND_ANY_READING: Final = MAIL_SEARCH_PAGES_MAX * settings.api_max_items_per_request
_APPLE: Final = "src.domains.connectors.clients.apple_email_client"
#: The module that opens a session on the drafts, by its own name for the library's mailbox.
_APPLE_DRAFTS: Final = "src.domains.connectors.clients.apple_drafts_mixin"
_DATE: Final = "Tue, 08 Dec 2026 09:00:00 +0000"
#: The folder each provider keeps a message in, by whether the person sent it.
_GRAPH_FOLDERS: Final = {"inbox": (False,), "sentitems": (True,), "": (False, True)}
_GRAPH_FOLDER_IDS: Final = {False: "id-of-inbox", True: "id-of-sentitems"}
_IMAP_FOLDERS: Final = {False: "INBOX", True: "Sent Messages"}
_IMAP_DRAFTS: Final = "Drafts"
#: When the mailbox opened: its first message came a minute later, the next a minute after.
_OPENED: Final = datetime(2026, 12, 8, 9, 0, tzinfo=UTC)
_GRAPH_DATES: Final = frozenset({"receivedDateTime", "lastModifiedDateTime"})
_GRAPH_CLAUSE: Final = re.compile(r"(\S+) (ge|lt|eq) (.+)")
#: The largest page Graph documents for a listing of messages.
_GRAPH_PAGE_MAX: Final = 1000


@dataclass(frozen=True, slots=True)
class Mail:
    """One message of the mailbox, as its headers say it.

    Attributes:
        subject: Its subject, which is how a test names it: each provider has its own ids.
        sender: Its ``From`` header.
        to: Its ``To`` header.
        bcc: Its ``Bcc`` header, which the sender's own copy keeps; empty for none.
        sent: Whether the person sent it (it is then in their Sent folder).
        saved: The last save of a DRAFT, which sits in the Drafts folder alone; empty for
            a message received or sent. Gmail serves none here.
        received: When it arrived, for Graph alone, which sorts and filters on it; a minute
            after the message before it when left out.
        filed: The id of the folder the person, or a rule of theirs, filed it in, for Graph
            alone; empty for one still in the inbox (or in the Sent folder).
        read: Whether the person opened it, for Graph alone.
        message_id: Its ``Message-ID`` header, which follows it wherever it is filed; for
            Graph and IMAP. Graph gives one of its own when left out.
    """

    subject: str
    sender: str = "Paul <paul@example.org>"
    to: str = ME
    bcc: str = ""
    sent: bool = False
    saved: str = ""
    received: str = ""
    filed: str = ""
    read: bool = False
    message_id: str = ""


#: What a listing is not about, and the answer that leaves it out of a test.
_ASIDE: Final[dict[str, object]] = {
    "list_labels": {},
    "conversations_of": {},
    "unread_counts": UnreadCounts(roles={}, folders={}, complete=False),
    "_mail_cache_scope": None,
}


class MailServer:
    """What a provider was asked: the listings, and the messages read one by one."""

    def __init__(self, mails: Sequence[Mail]) -> None:
        #: Newest first, as every provider lists them: each under the number of its arrival,
        #: which is its id for good.
        self._held = [(len(mails) - rank, mail) for rank, mail in enumerate(mails)]
        self._arrived = len(mails)
        self.listings = 0
        self.reads = 0
        #: Graph alone: the folders asked by their role, for their id.
        self.folders: list[str] = []

    def archive(self, *subjects: str) -> None:
        """The person files these messages away: no folder read here lists them any more."""
        self._held = [(number, mail) for number, mail in self._held if mail.subject not in subjects]

    def receive(self, mail: Mail) -> None:
        """A message arrives, the newest of them all."""
        self._arrived += 1
        self._held.insert(0, (self._arrived, mail))

    def _in(self, *sent: bool) -> list[tuple[str, Mail]]:
        """The messages of the folders named: received, sent, or both; never a draft."""
        return [
            (f"m{number}", mail)
            for number, mail in self._held
            if mail.sent in sent and not mail.saved
        ]

    def _drafts(self) -> list[tuple[str, Mail]]:
        """The person's drafts, the last saved first."""
        return [(f"m{number}", mail) for number, mail in self._held if mail.saved]

    def _named(self, key: str) -> Mail:
        return dict(self._held)[int(key.removeprefix("m"))]


class _Gmail(MailServer):
    """``users.messages.list`` and ``users.messages.get``."""

    async def request(
        self, _method: str, endpoint: str, params: dict[str, Any] | None = None, **_: Any
    ) -> dict[str, Any]:
        asked = params or {}
        if endpoint != "/users/me/messages":
            self.reads += 1
            return self._message(endpoint.rsplit("/", 1)[-1])
        self.listings += 1
        query = str(asked.get("q"))
        # A search that names no place covers them all.
        placed = "in:sent" in query or "in:inbox" in query
        held = self._in("in:sent" in query) if placed else self._in(True, False)
        size, stopped_at = int(asked["maxResults"]), int(asked.get("pageToken") or 0)
        older = [one for one in held if not stopped_at or int(one[0][1:]) < stopped_at]
        page = older[:size]
        answer: dict[str, Any] = {
            "messages": [{"id": key, "threadId": key} for key, _ in page],
            "resultSizeEstimate": len(held),
        }
        if len(page) == size:
            answer["nextPageToken"] = page[-1][0][1:].zfill(20)
        return answer

    def _message(self, key: str) -> dict[str, Any]:
        mail = self._named(key)
        headers = {"From": mail.sender, "To": mail.to, "Subject": mail.subject, "Date": _DATE}
        if mail.bcc:
            headers["Bcc"] = mail.bcc
        return {
            "id": key,
            "threadId": key,
            "labelIds": ["SENT"] if mail.sent else ["INBOX", "UNREAD"],
            "snippet": mail.subject,
            "internalDate": "1789493085929",
            "payload": {
                "mimeType": "text/plain",
                "headers": [{"name": name, "value": value} for name, value in headers.items()],
                "body": {"size": 0},
            },
        }


def _graph_people(header: str) -> list[dict[str, Any]]:
    return [
        {"emailAddress": {"address": one.strip().rstrip(">").rsplit("<", 1)[-1]}}
        for one in header.split(",")
        if one.strip()
    ]


def _graph_holds(clause: str, message: Mapping[str, Any]) -> bool:
    """Whether a message meets one clause of a ``$filter``.

    Raises:
        AssertionError: A clause nothing here reads: a gap in the double fails loudly.
    """
    read = _GRAPH_CLAUSE.fullmatch(clause)
    assert read is not None, f"not a clause: {clause}"
    name, operator, value = read.groups()
    if name in _GRAPH_DATES:
        dated, bound = datetime.fromisoformat(message[name]), datetime.fromisoformat(value)
        return dated >= bound if operator == "ge" else dated < bound
    if name in {"isRead", "hasAttachments"}:
        return bool(message[name]) is (value == "true")
    if name == "from/emailAddress/address":
        return bool(message["from"]["emailAddress"]["address"] == value.strip("'"))
    raise AssertionError(f"no message is checked on this here: {clause}")


def _graph_listed(
    messages: Sequence[dict[str, Any]], asked: Mapping[str, Any]
) -> list[dict[str, Any]]:
    """What a request lists of a folder, in its order, under the constraints Graph documents."""
    if "$search" in asked:
        assert not {"$filter", "$orderby"} & set(asked), "a word search takes neither"
        return list(messages)
    sorted_on = str(asked["$orderby"]).removesuffix(" desc")
    clauses = str(asked["$filter"]).split(" and ") if "$filter" in asked else []
    assert not clauses or clauses[0].startswith(f"{sorted_on} "), "InefficientFilter"
    held = [one for one in messages if all(_graph_holds(clause, one) for clause in clauses)]
    return sorted(held, key=lambda one: datetime.fromisoformat(one[sorted_on]), reverse=True)


class _Graph(MailServer):
    """The listings of a folder, their continuations, and one message read by its id."""

    async def request(
        self, _method: str, endpoint: str, params: dict[str, Any] | None = None, **_: Any
    ) -> dict[str, Any]:
        asked = params or {}
        if endpoint.startswith("/me/messages/"):
            self.reads += 1
            key = endpoint.rsplit("/", 1)[-1]
            return self._message(key, self._named(key))
        if not endpoint.endswith("/messages"):
            role = endpoint.rsplit("/", 1)[-1]
            self.folders.append(role)
            return {"id": f"id-of-{role}"}
        return self._page(endpoint, asked)

    async def follow(self, _method: str, url: str, *_: Any, **__: Any) -> dict[str, Any]:
        """A continuation: every parameter is the url's, never the caller's."""
        asked = {name: values[0] for name, values in parse_qs(urlsplit(url).query).items()}
        base = urlsplit(MICROSOFT_GRAPH_BASE_URL).path
        return self._page(urlsplit(url).path.removeprefix(base), asked)

    def _page(self, endpoint: str, asked: Mapping[str, Any]) -> dict[str, Any]:
        self.listings += 1
        start, size = int(asked.get("$skip") or 0), int(asked["$top"])
        assert 1 <= size <= _GRAPH_PAGE_MAX, f"not a page Graph serves: {size}"
        fields = {"id", *str(asked["$select"]).split(",")}
        listed = _graph_listed(self._folder(endpoint), asked)
        page: dict[str, Any] = {
            "value": [
                {name: value for name, value in message.items() if name in fields}
                for message in listed[start : start + size]
            ]
        }
        if start + size < len(listed):
            following = urlencode({**asked, "$skip": start + size})
            page["@odata.nextLink"] = f"{MICROSOFT_GRAPH_BASE_URL}{endpoint}?{following}"
        return page

    def _folder(self, endpoint: str) -> list[dict[str, Any]]:
        """The messages an endpoint lists; one naming a folder by its id is the inbox's."""
        folder = "" if endpoint == "/me/messages" else unquote(endpoint.split("/")[3])
        if folder == "drafts":
            return [self._message(key, mail) for key, mail in self._drafts()]
        held = self._in(*_GRAPH_FOLDERS.get(folder, (False,)))
        # Only a listing of the whole mailbox holds what left the inbox for another folder.
        messages = [self._message(key, mail) for key, mail in held if not (folder and mail.filed)]
        if folder in _GRAPH_FOLDERS:
            return messages
        return [{**message, "parentFolderId": folder} for message in messages]

    @staticmethod
    def _message(key: str, mail: Mail) -> dict[str, Any]:
        arrived = _OPENED + timedelta(minutes=int(key.removeprefix("m")))
        received = mail.received or arrived.strftime("%Y-%m-%dT%H:%M:%SZ")
        return {
            "id": key,
            "conversationId": key,
            "internetMessageId": mail.message_id or f"<{key}@mail.example.org>",
            "subject": mail.subject,
            "from": _graph_people(mail.sender)[0],
            "toRecipients": _graph_people(mail.to),
            "ccRecipients": [],
            "bccRecipients": _graph_people(mail.bcc),
            "bodyPreview": mail.subject,
            "body": {"contentType": "text", "content": mail.subject},
            "receivedDateTime": received,
            "lastModifiedDateTime": mail.saved or received,
            "isDraft": bool(mail.saved),
            "isRead": mail.sent or mail.read,
            "hasAttachments": False,
            "parentFolderId": mail.filed or _GRAPH_FOLDER_IDS[mail.sent],
        }


class _CountingImap(FakeImap):
    """The IMAP double, telling the server what each session listed and read."""

    def __init__(self, server: MailServer) -> None:
        super().__init__()
        self._server = server

    def uids(
        self, criteria: Any = "ALL", charset: str = "US-ASCII", *args: Any, **kwargs: Any
    ) -> list[str]:
        # As the library does it: a search is written in that charset before it is sent, and
        # a word the charset has no letter for fails there.
        str(criteria).encode(charset)
        self._server.listings += 1
        return super().uids(criteria, *args, **kwargs)

    def fetch(self, criteria: Any = "ALL", *args: Any, **kwargs: Any) -> Iterator[Any]:
        if named := kwargs.get("uid_list"):
            self._server.reads += len(named)
        elif "UID " in str(criteria):
            self._server.reads += 1
        else:
            self._server.listings += 1
        return super().fetch(criteria, *args, **kwargs)


class _Icloud(MailServer):
    """The same mailbox kept in an IMAP server's folders, a UID per message."""

    def __init__(self, mails: Sequence[Mail]) -> None:
        super().__init__(())
        self.imap = _CountingImap(self)
        for mail in reversed(mails):
            self.receive(mail)

    def archive(self, *subjects: str) -> None:
        for uids in self.imap.store.values():
            for uid in [uid for uid, held in uids.items() if self._subject(held[0]) in subjects]:
                del uids[uid]

    def receive(self, mail: Mail) -> None:
        message = EmailMessage()
        message["From"], message["To"] = mail.sender, mail.to
        message["Subject"], message["Date"] = mail.subject, _DATE
        if mail.bcc:
            message["Bcc"] = mail.bcc
        if mail.message_id:
            message["Message-ID"] = mail.message_id
        message.set_content(mail.subject)
        self.imap.put(_IMAP_DRAFTS if mail.saved else _IMAP_FOLDERS[mail.sent], message)

    @staticmethod
    def _subject(raw: bytes) -> str:
        return str(message_from_bytes(raw)["Subject"])


def _apple(server: _Icloud, monkeypatch: pytest.MonkeyPatch) -> AppleEmailClient:
    client = AppleEmailClient(
        user_id=uuid4(),
        credentials=AppleCredentials(apple_id=ME, app_password="abcd-efgh-ijkl-mnop"),
        connector_service=MagicMock(),
    )
    breaker = MagicMock(check=AsyncMock(), record_success=AsyncMock(), record_failure=AsyncMock())
    for module in (_APPLE, _APPLE_DRAFTS):
        monkeypatch.setattr(f"{module}.MailBox", server.imap)
    empty_cache = AsyncMock(get=AsyncMock(return_value=None))
    monkeypatch.setattr(f"{_APPLE}.get_redis_session", AsyncMock(return_value=empty_cache))
    monkeypatch.setattr(client, "_rate_limit", AsyncMock())
    monkeypatch.setattr(client, "_get_circuit_breaker", MagicMock(return_value=breaker))
    return client


def open_mailbox(
    provider: str, mails: Sequence[Mail], monkeypatch: pytest.MonkeyPatch
) -> tuple[EmailClientProtocol, MailServer]:
    """The provider's own client over a mailbox holding these messages.

    Args:
        provider: One of :data:`PROVIDERS`.
        mails: The messages, newest first.
        monkeypatch: The test's patcher (the transport is restored with it).

    Returns:
        The client, and the server that counts what it is asked. No page cache is kept: every
        page comes from the server. The mailbox names no label, tells no reply state and gives
        no unread figure: none is what a listing is about.
    """
    client, server = _opened(provider, mails, monkeypatch)
    for aside, answer in _ASIDE.items():
        monkeypatch.setattr(client, aside, AsyncMock(return_value=answer), raising=False)
    return client, server


def _opened(
    provider: str, mails: Sequence[Mail], monkeypatch: pytest.MonkeyPatch
) -> tuple[EmailClientProtocol, MailServer]:
    if provider == "google":
        gmail = GoogleGmailClient.__new__(GoogleGmailClient)
        gmail.user_id, gmail.credentials = uuid4(), ConnectorCredentials(access_token="test")
        google = _Gmail(mails)
        monkeypatch.setattr(gmail, "_make_request", google.request, raising=False)
        return gmail, google
    if provider == "microsoft":
        outlook = MicrosoftOutlookClient(
            uuid4(), ConnectorCredentials(access_token="test"), MagicMock()
        )
        graph = _Graph(mails)
        monkeypatch.setattr(outlook, "_make_request", graph.request, raising=False)
        monkeypatch.setattr(outlook, "_make_request_full_url", graph.follow, raising=False)
        return outlook, graph
    server = _Icloud(mails)
    return _apple(server, monkeypatch), server


def subjects(messages: Sequence[Any]) -> list[str]:
    """The messages by the name the tests give them, in their order."""
    return [str(message["subject"]) for message in messages]
