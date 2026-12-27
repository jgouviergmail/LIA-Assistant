"""Reading what arrived in LIA's own mailbox since its sweep last stood somewhere (spec §3).

Two provider reads, and no database: the sweep puts its ledger between them, so a message
it already recorded is never read twice (ADR-414).

- :func:`list_arrivals` lists the ids that arrived after a position, oldest first, and
  says where the next read may start. The mailbox's history is read through the one
  history reader (``gmail_history.read_history``), and only what it says carries the
  inbox's label is an arrival: asked for the inbox, the provider also lists what the
  mailbox SENT in one of its threads (measured 2026-12-24), which is nobody's e-mail — never
  read as one, recorded, counted or moved to the trash. A position the provider no longer
  keeps (its 404, and nothing else) falls back on a listing bounded to what arrived since
  the position's instant — never further back, so nothing that was in the mailbox
  before it was connected is ever reached. The new position is read BEFORE that listing:
  what arrives between the two is after the position and may be in the listing too, a
  duplicate the ledger drops; read the other way round it would be in neither.
- :func:`read_arrival` reads one message as its headers, in the raw message's order —
  enough to say who wrote it, and no word of its body.
- :func:`read_whole` reads a message the person wrote with its words and the files they
  attached (:func:`attached_files`); :func:`read_file` reads one of those files.

Every other refusal of the provider is raised to the sweep, which leaves the mailbox as
it found it.
"""

from __future__ import annotations

import re
from collections.abc import Mapping
from dataclasses import dataclass, field
from datetime import UTC, datetime
from http import HTTPStatus
from typing import Any, Final, Protocol

from src.core.constants import GMAIL_FORMAT_FULL, GMAIL_FORMAT_METADATA, MAIL_REFS_PAGE_MAX
from src.core.exceptions import ConnectorAPIError
from src.domains.connectors.clients.gmail_attachments_mixin import decode_gmail_part_body
from src.domains.connectors.clients.gmail_history import HistoryClient, read_history
from src.domains.connectors.clients.gmail_message_text import sender_text
from src.domains.connectors.clients.mail_refs import MessageRefsPage
from src.domains.connectors.lia_mailbox_anchor import MailboxAnchor
from src.infrastructure.email.mailbox_identity import fold_ascii_case

__all__ = [
    "Arrival",
    "ArrivalListing",
    "FileReader",
    "MailFile",
    "MailboxClient",
    "WholeMessage",
    "attached_files",
    "list_arrivals",
    "read_arrival",
    "read_file",
    "read_whole",
]

#: A message id as a reply names it: between angle brackets, with no blank.
_MESSAGE_ID: Final = re.compile(r"<[^<>\s]+>")
#: The most messages a reply is read as naming: the newest of its thread.
_ANSWERED_MAX: Final = 100
#: The fallback listing asks from one second before the position's instant: a search by
#: instant reads whole seconds, and a duplicate costs nothing where a miss is a loss.
_FLOOR_MARGIN_SECONDS: Final = 1
#: The part that holds an HTML body with the pictures it shows (a logo in a signature, an
#: image pasted between two paragraphs): what it holds is the body's, never an attached file.
_BODY_WITH_ITS_PICTURES: Final = "multipart/related"


class FileReader(Protocol):
    """What reading a file of a message asks of the mailbox's client."""

    async def get_attachment(self, message_id: str, attachment_id: str) -> bytes:
        """The bytes of one attached file, by the handle its message listed."""
        ...


class MailboxClient(HistoryClient, FileReader, Protocol):
    """What sweeping a mailbox asks of its client."""

    async def trash_email(self, message_id: str) -> dict[str, Any]:
        """Move a message to the mailbox's trash; moving it again changes nothing."""
        ...

    async def modify_message_labels(
        self,
        message_id: str,
        add_label_ids: list[str] | None = None,
        remove_label_ids: list[str] | None = None,
    ) -> dict[str, Any]:
        """Change a message's labels; the same change applied twice changes nothing more."""
        ...

    async def get_profile(self) -> dict[str, Any]:
        """The mailbox's profile: its current history position."""
        ...

    async def list_message_refs(
        self, query: str, *, max_results: int, page_token: str | None = None
    ) -> MessageRefsPage:
        """One page of the ids a query lists, newest first."""
        ...

    async def get_message(
        self,
        message_id: str,
        format: str = ...,
        fields: list[str] | None = None,
        use_cache: bool = True,
    ) -> dict[str, Any]:
        """One message, at a format."""
        ...


@dataclass(frozen=True, slots=True)
class Arrival:
    """One message that arrived, as what says who wrote it.

    Attributes:
        gmail_message_id: The provider's id of the message.
        gmail_thread_id: The provider's id of its thread.
        received_at: When the mailbox received it (UTC).
        headers: Its headers as (name, value), in the raw message's order.
    """

    gmail_message_id: str
    gmail_thread_id: str
    received_at: datetime
    headers: tuple[tuple[str, str], ...]

    def header(self, name: str) -> str:
        """The first header of a name, on one line; empty when the message has none.

        Args:
            name: The header's name, in any case.

        Returns:
            Its value.
        """
        wanted = fold_ascii_case(name)
        for held, value in self.headers:
            if fold_ascii_case(held) == wanted:
                return " ".join(value.split())
        return ""

    @property
    def answered_ids(self) -> tuple[str, ...]:
        """The messages this one answers: the one it replies to, then its thread's newest.

        Returns:
            The ``Message-ID``s its ``In-Reply-To`` and ``References`` name, each once,
            the most recent first, :data:`_ANSWERED_MAX` at most; empty for a new thread.
        """
        replied: list[str] = []
        thread: list[str] = []
        for name, value in self.headers:
            folded = fold_ascii_case(name)
            if folded == "in-reply-to":
                replied.extend(_MESSAGE_ID.findall(value))
            elif folded == "references":
                thread.extend(_MESSAGE_ID.findall(value))
        return tuple(dict.fromkeys([*replied, *reversed(thread)]))[:_ANSWERED_MAX]


@dataclass(frozen=True, slots=True)
class ArrivalListing:
    """What arrived since a position, and where the next read may start.

    Attributes:
        message_ids: The ids that arrived, oldest first, each once.
        resume: The position to keep once every listed id is recorded; None when the
            read learnt none, or listed only part of what arrived (the position stays
            where it is).
    """

    message_ids: tuple[str, ...]
    resume: MailboxAnchor | None


async def list_arrivals(
    client: MailboxClient, anchor: MailboxAnchor, *, pages_max: int, now: datetime
) -> ArrivalListing:
    """List what arrived in the inbox after a position.

    Args:
        client: The mailbox's client.
        anchor: The position the read starts after.
        pages_max: The most pages read, of the history or of the fallback listing.
        now: The instant this read starts: what the new position is dated.

    Returns:
        The ids and the next position: the mailbox's own after a whole read of its
        history; the last record seen after a read cut at ``pages_max``, dated as the
        position it started from (what the cut left arrived no later).

    Raises:
        ConnectorAPIError: The provider refused the read (anything but an expired position).
    """
    try:
        read = await read_history(client, anchor.history_id, pages_max=pages_max)
    except ConnectorAPIError as refused:
        if refused.status_code != HTTPStatus.NOT_FOUND:
            raise
        return await _listed_since(client, anchor, pages_max=pages_max, now=now)
    # What LIA sent is listed with what arrived, labelled SENT: it is nobody's e-mail.
    ids = tuple(read.added_message_ids())
    if read.complete:
        return ArrivalListing(ids, _position(read.history_id, now))
    return ArrivalListing(ids, _position(read.last_record_id, anchor.anchored_at))


def _position(history_id: str | None, at: datetime) -> MailboxAnchor | None:
    return MailboxAnchor(history_id, at) if history_id else None


async def _listed_since(
    client: MailboxClient, anchor: MailboxAnchor, *, pages_max: int, now: datetime
) -> ArrivalListing:
    """List what arrived since the instant of a position the provider no longer keeps.

    Bounded to ``pages_max`` pages of the newest arrivals still in the inbox — a flood is
    never read whole. A listing that did not reach everything gives NO position to resume
    from: the next read lists again from the same instant, and since the sweep moves what
    it sets aside out of the inbox, each listing reaches further back until one is whole.
    """
    profile = await client.get_profile()
    floor = int(anchor.anchored_at.timestamp()) - _FLOOR_MARGIN_SECONDS
    newest_first: list[str] = []
    token: str | None = None
    for _ in range(max(1, pages_max)):
        page = await client.list_message_refs(
            f"in:inbox after:{floor}", max_results=MAIL_REFS_PAGE_MAX, page_token=token
        )
        newest_first.extend(page.ids)
        token = page.next_page_token
        if not token:
            break
    ids = tuple(dict.fromkeys(reversed(newest_first)))
    if token:
        # A page was left unread: moving the position would leave what it holds behind.
        return ArrivalListing(ids, None)
    return ArrivalListing(ids, _position(str(profile.get("historyId") or ""), now))


def _received_at(internal_date: object, fallback: datetime) -> datetime:
    """The instant the mailbox received a message, from its epoch milliseconds."""
    try:
        return datetime.fromtimestamp(int(str(internal_date)) / 1000, UTC)
    except ValueError, OverflowError, OSError:
        return fallback


async def _read(
    client: MailboxClient, message_id: str, *, form: str, now: datetime
) -> tuple[Arrival, dict[str, Any]] | None:
    """One message fresh from the provider, with what it answered; None when it is gone."""
    try:
        message = await client.get_message(message_id, format=form, use_cache=False)
    except ConnectorAPIError as refused:
        if refused.status_code != HTTPStatus.NOT_FOUND:
            raise
        return None
    payload: dict[str, Any] = message.get("payload") or {}
    arrival = Arrival(
        gmail_message_id=message_id,
        gmail_thread_id=str(message.get("threadId") or message_id),
        received_at=_received_at(message.get("internalDate"), now),
        headers=tuple(
            (str(header.get("name", "")), str(header.get("value", "")))
            for header in payload.get("headers") or []
        ),
    )
    return arrival, payload


async def read_arrival(client: MailboxClient, message_id: str, *, now: datetime) -> Arrival | None:
    """Read one message as its headers, fresh from the provider.

    Args:
        client: The mailbox's client.
        message_id: The provider's id of the message.
        now: The instant of this read: what a message that states no instant is dated.

    Returns:
        The message, or None when it is gone (deleted since it was listed).

    Raises:
        ConnectorAPIError: The provider refused the read.
    """
    read = await _read(client, message_id, form=GMAIL_FORMAT_METADATA, now=now)
    return read[0] if read is not None else None


@dataclass(frozen=True, slots=True)
class MailFile:
    """A file attached to a message, as the mailbox lists it.

    Attributes:
        filename: What its sender called it.
        mime_type: The type its part declares (what it IS is decided from its bytes).
        size: Its size as listed; None when the provider states none.
        attachment_id: The handle its bytes are downloaded by; None when they came with
            the message.
        body: The part's own body, as the provider served it: what :func:`read_file` reads
            when the bytes came with the message.
    """

    filename: str
    mime_type: str
    size: int | None
    attachment_id: str | None
    body: Mapping[str, Any] = field(default_factory=dict, compare=False, repr=False)


def attached_files(payload: Mapping[str, Any]) -> tuple[MailFile, ...]:
    """The files a message carries, in its order.

    A file is a part that has a name. A picture the BODY shows travels inside the
    ``multipart/related`` that holds the HTML and is none: read as files, the logo of a
    signature would be handed to LIA with every e-mail of its sender.

    Args:
        payload: The message's part tree, at the full format.

    Returns:
        The attached files; empty for a message that is only its words.
    """
    files: list[MailFile] = []
    pending: list[Mapping[str, Any]] = [payload]
    while pending:
        part = pending.pop()
        if fold_ascii_case(str(part.get("mimeType") or "")) == _BODY_WITH_ITS_PICTURES:
            continue
        body = part.get("body")
        body = body if isinstance(body, Mapping) else {}
        if part.get("filename"):
            size, handle = body.get("size"), body.get("attachmentId")
            files.append(
                MailFile(
                    filename=str(part["filename"]),
                    mime_type=str(part.get("mimeType") or ""),
                    size=size if type(size) is int else None,
                    attachment_id=str(handle) if handle else None,
                    body=body,
                )
            )
            # A named part IS the file (a message attached as one): what it holds inside
            # is not attached a second time.
            continue
        children = part.get("parts")
        pending.extend(reversed(children if isinstance(children, list) else []))
    return tuple(files)


async def read_file(client: FileReader, message_id: str, file: MailFile) -> bytes:
    """The bytes of a file a message carries.

    Read right after the listing that named it: a provider's handle does not outlive it.

    Args:
        client: The mailbox's client.
        message_id: The provider's id of the message.
        file: The file, as :func:`attached_files` listed it.

    Returns:
        Its bytes, of the size the provider publishes.

    Raises:
        ConnectorAPIError: The provider refused the read, or served bytes that are not
            the size it published.
    """
    if file.attachment_id:
        return await client.get_attachment(message_id, file.attachment_id)
    return decode_gmail_part_body(dict(file.body))


@dataclass(frozen=True, slots=True)
class WholeMessage:
    """One message with the words it carries.

    Attributes:
        arrival: Its ids, its instant and its headers, in the raw message's order.
        body: The text its sender wrote, as written (``text/plain`` first): its quoted
            history and signature still in it.
        files: The files its sender attached, in the message's order.
    """

    arrival: Arrival
    body: str
    files: tuple[MailFile, ...] = ()


async def read_whole(
    client: MailboxClient, message_id: str, *, now: datetime
) -> WholeMessage | None:
    """Read one message with its words, fresh from the provider.

    Args:
        client: The mailbox's client.
        message_id: The provider's id of the message.
        now: The instant of this read: what a message that states no instant is dated.

    Returns:
        The message, or None when it is gone.

    Raises:
        ConnectorAPIError: The provider refused the read.
    """
    read = await _read(client, message_id, form=GMAIL_FORMAT_FULL, now=now)
    if read is None:
        return None
    arrival, payload = read
    return WholeMessage(arrival=arrival, body=sender_text(payload), files=attached_files(payload))
