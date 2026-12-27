"""Gmail's mail endpoints over an in-memory mailbox, for the real Gmail client.

The client is exercised against what the Gmail API reference documents, served through
``httpx.MockTransport``: it builds its own requests, its own retry loop and error
mapping run, its own normaliser reads the answers. Nothing of the client is replaced.

What is modelled, and where the reference says it:

- « users.getProfile »: the address, the message count and the mailbox's current
  ``historyId``.
- « users.history.list »: the records AFTER ``startHistoryId``, oldest first, a page at
  a time; every page carries the mailbox's CURRENT ``historyId``; a start id the
  mailbox no longer keeps answers 404. Only ``historyTypes=messageAdded`` under
  ``labelId=INBOX`` is scripted. Each record states the labels of the message it adds, and
  a message the mailbox SENT is listed too, labelled ``SENT`` alone: measured on a real
  mailbox for a reply in a thread of the inbox (2026-12-24), played here for every send.
  A reply being WRITTEN there is listed as well, labelled ``DRAFT`` alone: each save is a
  new message that deletes the one before, and the history goes on naming both, though
  the deleted one answers 404 (65 of 250 in a week, measured on 2026-12-26). Whether a
  record states a message's labels as they are or as they were when it arrived was not
  measured: :attr:`GmailMailbox.history_states_arrival` plays both.
- « users.messages.list »: ids, newest first, a page at a time. Four queries are scripted:
  ``in:inbox after:<epoch seconds>``; ``is:unread after:<year/month/day>`` with or
  without ``in:inbox`` (the day read in UTC); ``is:unread in:inbox``; and ``is:unread
  in:anywhere -in:trash -in:spam after:<epoch seconds>`` with or without one word, which
  finds the messages whose headers or text hold it WHOLE. A search that names no place
  covers them all but the trash and the spam.
- « users.messages.get » at ``format=metadata``: ids, labels, ``internalDate`` and the
  headers in the raw message's order (measured on a real mailbox, 2026-12-23); at
  ``format=full``, the same with the text its sender wrote as a ``text/plain`` part and
  one named part per attached file (its ``attachmentId`` and its listed ``size``); an
  unknown id answers 404.
- « users.messages.attachments.get »: the file's bytes as base64url with their ``size``;
  an unknown message or handle answers 404.
- « users.messages.trash »: the message leaves the inbox and carries ``TRASH``; trashing
  it again changes nothing; an unknown id answers 404.
- « users.messages.modify »: the labels named are removed, then added; an unknown id
  answers 404.
- « users.messages.send » through the metadata URI (a JSON body holding the base64url
  ``raw`` message and, for a reply, its ``threadId``): the message is filed under
  ``SENT`` with the headers it was sent with, and can be read back. Gmail gives a sent
  message a ``Message-ID`` of its own in place of the one its caller supplied (measured
  2026-12-24); :attr:`GmailMailbox.keeps_message_id` still plays both answers, the code
  holding either way. A message that carries a file takes the upload URI, in its two
  forms: ``uploadType=media`` (the bare ``message/rfc822``) and ``uploadType=multipart``
  (a ``multipart/related`` of the JSON that names its ``threadId``, then the message).
- « users.labels.list »: the labels the mailbox carries, each with its id and its name.
- « users.labels.delete »: the label is gone and the answer is empty (204); an unknown id
  answers 404.

A status scripted for a route (:meth:`GmailMailbox.fail`) is answered instead, once per
entry. What is not modelled answers 400: a gap in the script fails loudly.
"""

from __future__ import annotations

import base64
import email
import json
import re
from collections.abc import Sequence
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from email.message import Message
from typing import Any, Final
from unittest.mock import AsyncMock, patch
from uuid import UUID

import httpx

from src.domains.connectors.clients.google_lia_mailbox_client import GoogleLiaMailboxClient
from src.domains.connectors.schemas import ConnectorCredentials

_ROOT: Final = "/gmail/v1/users/me"
_UPLOAD_SEND: Final = "/upload/gmail/v1/users/me/messages/send"
_INBOX_SINCE: Final = re.compile(r"in:inbox after:(\d+)")
_UNREAD_SINCE: Final = re.compile(r"is:unread (in:inbox )?after:(\d{4}/\d{2}/\d{2})")
_UNREAD_INBOX: Final = "is:unread in:inbox"
_UNREAD_ANYWHERE: Final = re.compile(
    r"is:unread in:anywhere -in:trash -in:spam after:(\d+)(?: (\w+))?"
)
_INBOX: Final = "INBOX"
_UNREAD: Final = "UNREAD"
_TRASH: Final = "TRASH"
#: Where a search that names no place does not look.
_OUT_OF_SEARCH: Final = frozenset({_TRASH, "SPAM"})

Headers = Sequence[tuple[str, str]]


@dataclass(frozen=True)
class MailboxFile:
    """A file attached to a message that arrives.

    Attributes:
        filename: What its sender called it.
        mime_type: The type its part declares.
        data: Its bytes.
        listed_size: The size the message's listing states, when it is not the bytes'
            own (a file too heavy to build in a test).
    """

    filename: str
    mime_type: str
    data: bytes
    listed_size: int | None = None


def _text_of(message: Message) -> str:
    """The plain text a MIME message carries, as its reader's client would show it."""
    for part in message.walk():
        if part.get_content_type() == "text/plain":
            content = part.get_payload(decode=True)
            return content.decode("utf-8") if isinstance(content, bytes) else ""
    return ""


@dataclass
class GmailMailbox:
    """One Gmail mailbox as the API serves it.

    Attributes:
        address: The mailbox's own address.
        history_page_size: Records a history page holds (small, so a test pages).
        list_page_size: Ids a listing page holds.
        keeps_message_id: Whether a sent message keeps the ``Message-ID`` it was sent
            with; False gives it one of the mailbox's own.
        history_states_arrival: Whether a history record states the labels a message
            arrived with, whatever became of it; False states those it carries now.
        requests: Every request received, in order.
        sent: Every message sent, parsed, in order.
        sent_threads: The ``threadId`` each of them was sent in; None for a new thread.
        labels: The labels the mailbox carries, by id.
    """

    address: str = "lia@example.com"
    history_page_size: int = 500
    list_page_size: int = 500
    keeps_message_id: bool = True
    history_states_arrival: bool = False
    requests: list[httpx.Request] = field(default_factory=list)
    sent: list[Message] = field(default_factory=list)
    sent_threads: list[str | None] = field(default_factory=list)
    labels: dict[str, str] = field(default_factory=dict)
    _history_id: int = 100
    _oldest_kept: int = 0
    _messages: dict[str, dict[str, Any]] = field(default_factory=dict)
    _replaced_drafts: dict[str, dict[str, Any]] = field(default_factory=dict)
    _bodies: dict[str, str] = field(default_factory=dict)
    _files: dict[str, tuple[MailboxFile, ...]] = field(default_factory=dict)
    _records: list[tuple[int, str]] = field(default_factory=list)
    _arrived_with: dict[str, list[str]] = field(default_factory=dict)
    _failures: dict[str, list[int]] = field(default_factory=dict)

    # --- what happens to the mailbox ---------------------------------------------------

    @property
    def history_id(self) -> str:
        """The mailbox's current history id."""
        return str(self._history_id)

    def receive(
        self,
        message_id: str,
        headers: Headers,
        *,
        at: datetime,
        body: str = "",
        files: Sequence[MailboxFile] = (),
        labels: Sequence[str] = (_INBOX, _UNREAD),
    ) -> None:
        """File a message that arrived, in the inbox unless ``labels`` say otherwise."""
        self._history_id += 10
        self._arrived_with[message_id] = list(labels)
        self._bodies[message_id] = body
        self._files[message_id] = tuple(files)
        self._messages[message_id] = {
            "id": message_id,
            "threadId": f"thread-of-{message_id}",
            "labelIds": list(labels),
            "snippet": "",
            "historyId": str(self._history_id),
            "internalDate": str(int(at.timestamp() * 1000)),
            "sizeEstimate": 1024,
            "payload": {
                "mimeType": "multipart/alternative",
                "headers": [{"name": name, "value": value} for name, value in headers],
            },
        }
        self._records.append((self._history_id, message_id))

    def save_draft(self, draft_id: str, *, replacing: str | None = None) -> None:
        """Save a reply being written in a thread of the inbox, as a mail app does.

        Args:
            draft_id: The id of the message this save creates.
            replacing: The save before it, which this one deletes; None for the first.
        """
        self._history_id += 10
        self._messages[draft_id] = {
            "id": draft_id,
            "threadId": "thread-being-answered",
            "labelIds": ["DRAFT"],
            "snippet": "",
            "historyId": self.history_id,
            "internalDate": str(int(datetime.now(UTC).timestamp() * 1000)),
            "payload": {"mimeType": "text/plain", "headers": []},
        }
        self._records.append((self._history_id, draft_id))
        if replacing is not None:
            self._replaced_drafts[replacing] = self._messages.pop(replacing)

    def take_out_of_the_inbox(self, message_id: str, *labels: str) -> None:
        """The person, or a rule of theirs, puts a message away without opening it.

        Args:
            message_id: The message.
            *labels: Where it goes (``TRASH``, ``SPAM``, a label); none archives it.
        """
        message = self._messages[message_id]
        kept = [label for label in message["labelIds"] if label != _INBOX]
        message["labelIds"] = [*kept, *labels]

    def forget_history_before(self, history_id: str) -> None:
        """Make every start id older than ``history_id`` one the mailbox no longer keeps."""
        self._oldest_kept = int(history_id)

    def delete_for_good(self, message_id: str) -> None:
        """Remove a message as its owner emptying the trash does."""
        del self._messages[message_id]

    def without_instant(self, message_id: str) -> None:
        """Serve a message without the instant the mailbox received it."""
        del self._messages[message_id]["internalDate"]

    def fail(self, route: str, *statuses: int) -> None:
        """Answer ``statuses`` to the next requests of ``route``, one each.

        Args:
            route: ``profile``, ``history``, ``list``, ``send``, ``get:<id>``,
                ``trash:<id>`` or ``attachment:<id>`` (the message's id).
            *statuses: The HTTP statuses to answer, in order.
        """
        self._failures.setdefault(route, []).extend(statuses)

    def labels_of(self, message_id: str) -> list[str]:
        """The labels a message carries now."""
        return list(self._messages[message_id]["labelIds"])

    def add_label(self, name: str) -> str:
        """Give the mailbox one more label; its id."""
        label_id = f"Label_{len(self.labels) + 1}"
        self.labels[label_id] = name
        return label_id

    def calls(self, route: str) -> int:
        """How many requests of one route were received (``get``, ``trash``, ``history``…)."""
        return sum(1 for request in self.requests if self._route_of(request)[0] == route)

    # --- the transport -----------------------------------------------------------------

    def transport(self) -> httpx.MockTransport:
        return httpx.MockTransport(self._answer)

    def _route_of(self, request: httpx.Request) -> tuple[str, str]:
        """(route, message id) of a request; an unscripted one is ``("", "")``."""
        if request.method == "POST" and request.url.path == _UPLOAD_SEND:
            return "send", ""
        path = request.url.path.removeprefix(_ROOT)
        if request.method == "DELETE" and (one := re.fullmatch(r"/labels/([^/]+)", path)):
            return "label_delete", one.group(1)
        if request.method == "GET":
            if path in ("/profile", "/history", "/labels"):
                return path[1:], ""
            if path == "/messages":
                return "list", ""
            if one := re.fullmatch(r"/messages/([^/]+)", path):
                return "get", one.group(1)
            if one := re.fullmatch(r"/messages/([^/]+)/attachments/[^/]+", path):
                return "attachment", one.group(1)
        if request.method == "POST" and path == "/messages/send":
            return "send", ""
        if request.method == "POST" and (one := re.fullmatch(r"/messages/([^/]+)/trash", path)):
            return "trash", one.group(1)
        if request.method == "POST" and (one := re.fullmatch(r"/messages/([^/]+)/modify", path)):
            return "modify", one.group(1)
        return "", ""

    def _answer(self, request: httpx.Request) -> httpx.Response:
        self.requests.append(request)
        route, message_id = self._route_of(request)
        scripted = self._failures.get(f"{route}:{message_id}" if message_id else route)
        if scripted:
            return self._refusal(scripted.pop(0), "scripted failure")
        if route == "profile":
            return httpx.Response(
                200,
                json={
                    "emailAddress": self.address,
                    "messagesTotal": len(self._messages),
                    "threadsTotal": len(self._messages),
                    "historyId": self.history_id,
                },
            )
        if route == "history":
            return self._history(request)
        if route == "list":
            return self._listed(request)
        if route == "get":
            return self._one(message_id, request)
        if route == "attachment":
            return self._file(message_id, request)
        if route == "trash":
            return self._trashed(message_id)
        if route == "send":
            return self._sent_now(request)
        if route == "modify":
            return self._relabelled(message_id, request)
        if route == "labels":
            listed = [
                {"id": label_id, "name": name, "type": "user"}
                for label_id, name in self.labels.items()
            ]
            return httpx.Response(200, json={"labels": listed})
        if route == "label_delete":
            # The id of a label rides where a message's does in ``_route_of``.
            if self.labels.pop(message_id, None) is None:
                return self._refusal(404, "Requested entity was not found.")
            return httpx.Response(204)
        return self._refusal(400, f"{request.method} {request.url.path} is not scripted here")

    @staticmethod
    def _refusal(status: int, message: str) -> httpx.Response:
        return httpx.Response(status, json={"error": {"code": status, "message": message}})

    def _history(self, request: httpx.Request) -> httpx.Response:
        params = request.url.params
        scripted = params.get_list("historyTypes") == ["messageAdded"] and (
            params.get("labelId") == _INBOX
        )
        if not scripted:
            return self._refusal(400, "this history read is not scripted here")
        start = int(params["startHistoryId"])
        if start < self._oldest_kept:
            return self._refusal(404, "Requested entity was not found.")
        after = [record for record in self._records if record[0] > start]
        offset = int(params.get("pageToken") or 0)
        size = min(int(params.get("maxResults", self.history_page_size)), self.history_page_size)
        page = after[offset : offset + size]
        body: dict[str, Any] = {
            "history": [
                {
                    "id": str(record_id),
                    "messagesAdded": [{"message": self._recorded(message_id)}],
                }
                for record_id, message_id in page
                if message_id in self._messages or message_id in self._replaced_drafts
            ],
            "historyId": self.history_id,
        }
        if offset + size < len(after):
            body["nextPageToken"] = str(offset + size)
        return httpx.Response(200, json=body)

    def _recorded(self, message_id: str) -> dict[str, Any]:
        """A message as the record of its arrival states it."""
        reference = self._reference(message_id)
        if self.history_states_arrival and message_id in self._arrived_with:
            reference["labelIds"] = self._arrived_with[message_id]
        return reference

    def _reference(self, message_id: str) -> dict[str, Any]:
        message = self._messages.get(message_id) or self._replaced_drafts[message_id]
        return {"id": message_id, "threadId": message["threadId"], "labelIds": message["labelIds"]}

    def _listed(self, request: httpx.Request) -> httpx.Response:
        params = request.url.params
        found = self._found(params.get("q", ""))
        if found is None:
            return self._refusal(400, "this listing is not scripted here")
        offset = int(params.get("pageToken") or 0)
        size = min(int(params.get("maxResults", self.list_page_size)), self.list_page_size)
        body: dict[str, Any] = {
            "messages": [
                {"id": message["id"], "threadId": message["threadId"]}
                for message in found[offset : offset + size]
            ],
            "resultSizeEstimate": len(found),
        }
        if offset + size < len(found):
            body["nextPageToken"] = str(offset + size)
        return httpx.Response(200, json=body)

    def _found(self, query: str) -> list[dict[str, Any]] | None:
        """The messages a query matches, newest first; None for one not scripted here."""
        word = ""
        if query == _UNREAD_INBOX:
            since, wanted, avoided = 0, {_UNREAD, _INBOX}, _OUT_OF_SEARCH
        elif anywhere := _UNREAD_ANYWHERE.fullmatch(query):
            since, wanted, avoided = int(anywhere.group(1)), {_UNREAD}, _OUT_OF_SEARCH
            word = anywhere.group(2) or ""
        elif inbox := _INBOX_SINCE.fullmatch(query):
            since, wanted, avoided = int(inbox.group(1)), {_INBOX}, frozenset[str]()
        elif unread := _UNREAD_SINCE.fullmatch(query):
            day = datetime.strptime(unread.group(2), "%Y/%m/%d").replace(tzinfo=UTC)
            since, avoided = int(day.timestamp()), _OUT_OF_SEARCH
            wanted = {_UNREAD, _INBOX} if unread.group(1) else {_UNREAD}
        else:
            return None
        return sorted(
            (
                message
                for message in self._messages.values()
                if wanted <= set(message["labelIds"])
                and not avoided & set(message["labelIds"])
                and int(message["internalDate"]) > since * 1000
                and (not word or word.casefold() in self._words_of(message))
            ),
            key=lambda message: int(message["internalDate"]),
            reverse=True,
        )

    def _words_of(self, message: dict[str, Any]) -> set[str]:
        """The whole words a search finds a message by: its headers' and its text's."""
        written = [str(header["value"]) for header in message["payload"]["headers"]]
        text = " ".join([*written, self._bodies.get(message["id"], "")])
        return set(re.findall(r"\w+", text.casefold()))

    def _one(self, message_id: str, request: httpx.Request) -> httpx.Response:
        message = self._messages.get(message_id)
        if message is None:
            return self._refusal(404, "Requested entity was not found.")
        wanted = request.url.params.get("format")
        if wanted == "metadata":
            return httpx.Response(200, json=message)
        if wanted != "full":
            return self._refusal(400, "this read is not scripted here")
        # The whole message: its headers, the text its sender wrote, the files it carries.
        written = base64.urlsafe_b64encode(self._bodies.get(message_id, "").encode()).decode()
        parts: list[dict[str, Any]] = [
            {"mimeType": "text/plain", "body": {"data": written.rstrip("=")}}
        ]
        files = self._files.get(message_id, ())
        for number, file in enumerate(files, start=1):
            listed = len(file.data) if file.listed_size is None else file.listed_size
            parts.append(
                {
                    "partId": str(number),
                    "mimeType": file.mime_type,
                    "filename": file.filename,
                    "body": {"attachmentId": f"file-{number}", "size": listed},
                }
            )
        payload = {**message["payload"], "parts": parts}
        if files:
            payload["mimeType"] = "multipart/mixed"
        return httpx.Response(200, json={**message, "payload": payload})

    def _file(self, message_id: str, request: httpx.Request) -> httpx.Response:
        """Serve the bytes of one file a message carries."""
        handle = request.url.path.rpartition("/")[2]
        files = self._files.get(message_id, ())
        found = re.fullmatch(r"file-(\d+)", handle)
        if message_id not in self._messages or found is None or int(found.group(1)) > len(files):
            return self._refusal(404, "Requested entity was not found.")
        data = files[int(found.group(1)) - 1].data
        encoded = base64.urlsafe_b64encode(data).decode().rstrip("=")
        return httpx.Response(200, json={"size": len(data), "data": encoded})

    def _relabelled(self, message_id: str, request: httpx.Request) -> httpx.Response:
        message = self._messages.get(message_id)
        if message is None:
            return self._refusal(404, "Requested entity was not found.")
        change = json.loads(request.content)
        removed = set(change.get("removeLabelIds") or [])
        kept = [label for label in message["labelIds"] if label not in removed]
        added = [label for label in change.get("addLabelIds") or [] if label not in kept]
        message["labelIds"] = [*kept, *added]
        return httpx.Response(200, json=self._reference(message_id))

    def _trashed(self, message_id: str) -> httpx.Response:
        message = self._messages.get(message_id)
        if message is None:
            return self._refusal(404, "Requested entity was not found.")
        kept = [label for label in message["labelIds"] if label not in (_INBOX, _TRASH)]
        message["labelIds"] = [*kept, _TRASH]
        return httpx.Response(200, json=self._reference(message_id))

    @staticmethod
    def _message_sent(request: httpx.Request) -> tuple[Message, str | None] | None:
        """The message a send request carries and the thread it names; None when the
        request is of no form scripted here."""
        if request.url.path != _UPLOAD_SEND:
            body = json.loads(request.content)
            if set(body) - {"raw", "threadId"} or "raw" not in body:
                return None
            # The API takes base64url with or without its padding.
            raw = body["raw"] + "=" * (-len(body["raw"]) % 4)
            return email.message_from_bytes(base64.urlsafe_b64decode(raw)), body.get("threadId")
        form = request.url.params.get("uploadType")
        content_type = request.headers.get("Content-Type", "")
        if form == "media" and content_type == "message/rfc822":
            return email.message_from_bytes(request.content), None
        if form == "multipart" and content_type.startswith("multipart/related;"):
            related = email.message_from_bytes(
                b"Content-Type: " + content_type.encode() + b"\r\n\r\n" + request.content
            )
            named, carried = related.get_payload()
            return carried.get_payload(0), json.loads(named.get_payload()).get("threadId")
        return None

    def _sent_now(self, request: httpx.Request) -> httpx.Response:
        """File a message sent through either URI, and answer as Gmail does."""
        carried = self._message_sent(request)
        if carried is None:
            return self._refusal(400, "this send is not scripted here")
        message, thread_id = carried
        number = len(self.sent) + 1
        sent_id = f"sent-{number}"
        if not self.keeps_message_id:
            del message["Message-ID"]
            message["Message-ID"] = f"<gmail-{number}@mail.gmail.com>"
        self.sent.append(message)
        self.sent_threads.append(thread_id)
        self._bodies[sent_id] = _text_of(message)
        self._history_id += 10
        # Listed by the history of the INBOX all the same, under the label it carries.
        self._records.append((self._history_id, sent_id))
        self._messages[sent_id] = {
            "id": sent_id,
            "threadId": thread_id or f"thread-of-{sent_id}",
            "labelIds": ["SENT"],
            "snippet": "",
            "historyId": self.history_id,
            "internalDate": str(int(datetime.now(UTC).timestamp() * 1000)),
            "sizeEstimate": len(request.content),
            "payload": {
                "mimeType": message.get_content_type(),
                "headers": [{"name": name, "value": value} for name, value in message.items()],
            },
        }
        return httpx.Response(200, json=self._reference(sent_id))


class OpenMailbox:
    """The real client of LIA's mailbox, wired to a :class:`GmailMailbox`.

    An async context manager: the client's own transport is the mailbox's, its rate
    limit and circuit breaker (Redis) are left out, and a retried answer waits nothing.

    Args:
        mailbox: The mailbox to serve.
        user_id: The account the client acts for.
        connectors: The connector service the client reports a refused token to.
    """

    def __init__(self, mailbox: GmailMailbox, user_id: UUID, connectors: Any) -> None:
        credentials = ConnectorCredentials(
            access_token="token",
            refresh_token="refresh",
            expires_at=datetime.now(UTC) + timedelta(hours=1),
        )
        self.client = GoogleLiaMailboxClient(user_id, credentials, connectors)
        self._http = httpx.AsyncClient(transport=mailbox.transport())
        self._patches = (
            patch.object(self.client, "_rate_limit", AsyncMock()),
            patch.object(self.client, "_is_circuit_breaker_enabled", return_value=False),
            patch.object(self.client, "_get_retry_delay", return_value=0.0),
        )

    async def __aenter__(self) -> GoogleLiaMailboxClient:
        self.client._http_client = self._http
        for patched in self._patches:
            patched.start()
        return self.client

    async def __aexit__(self, *_: object) -> None:
        for patched in reversed(self._patches):
            patched.stop()
        await self._http.aclose()


__all__ = ["GmailMailbox", "Headers", "MailboxFile", "OpenMailbox"]
