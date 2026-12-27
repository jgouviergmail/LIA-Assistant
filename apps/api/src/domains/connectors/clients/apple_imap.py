"""What an IMAP session on an Apple mailbox needs, shared by the client and its drafts.

A folder is found by its ROLE (RFC 6154 special-use: ``\\Drafts``, ``\\Trash``,
``\\Sent``), never by a name typed in the code: the trash was moved to a folder
literally named « Trash », while iCloud names its own « Deleted Messages » — a
name read from the server's own flags cannot be wrong. The names remain a
fallback for a server that does not flag its folders. A search reads its
folder the same way (``in:trash`` looked for « Trash » too), and a folder of
the person's own by its name, whatever its case (``mail_folders``).

A message is found again in the folder its id names (``imap_handles``): a UID
names a message within ONE folder, so no read ever guesses the folder.

A search holding what a person wrote goes through ONE door (``search_uids``): the
library writes every search in US-ASCII, and « réunion » failed before anything
was sent (2026-12-27).
"""

from __future__ import annotations

import hashlib
import json
import re
import ssl
from collections import UserString
from collections.abc import Callable, Iterator, Mapping, Sequence
from contextlib import contextmanager
from imaplib import IMAP4
from typing import Any, Final, Protocol, cast
from uuid import UUID

import structlog
from imap_tools import MailBox
from imap_tools.errors import MailboxDeleteError, MailboxExpungeError, MailboxUidsError
from imap_tools.utils import check_command_status

from src.core.config import settings
from src.core.mail_vocabulary import SENT_LABEL, add_label
from src.core.read_budget import current_read_owner
from src.domains.connectors.clients.bounded_imap import BoundedMailBox
from src.domains.connectors.clients.mail_folders import (
    SEARCH_CHARACTERS_REFUSED,
    MailFolder,
    find_mail_folder,
)
from src.domains.connectors.clients.mailbox_drafts import (
    MailboxDraftNotFoundError,
    MailboxFolderUnavailableError,
    MailboxOperationUnavailableError,
)
from src.domains.connectors.clients.normalizers.imap_handles import (
    INBOX,
    MessageLocation,
    folder_digest,
    is_uid,
    principal_digest,
    read_message_handle,
    scope_digest,
)

logger = structlog.get_logger(__name__)


class ImapMessageNotFoundError(LookupError, ValueError):
    """The message an id names is not where the id says, or the id names none.

    A ``LookupError`` the workbench reads as « gone since it was listed »
    (ADR-369); still a ``ValueError`` for the readers that caught the bare
    one before the message had a type of its own.
    """


DRAFTS_ROLE: Final = "\\Drafts"
TRASH_ROLE: Final = "\\Trash"
SENT_ROLE: Final = "\\Sent"
JUNK_ROLE: Final = "\\Junk"
ARCHIVE_ROLE: Final = "\\Archive"

#: The names a role's folder goes by on a server that flags nothing.
_ROLE_NAMES: Final[dict[str, tuple[str, ...]]] = {
    DRAFTS_ROLE: ("Drafts",),
    TRASH_ROLE: ("Deleted Messages", "Trash"),
    SENT_ROLE: ("Sent Messages", "Sent"),
    JUNK_ROLE: ("Junk", "Spam"),
    ARCHIVE_ROLE: ("Archive",),
}

#: Every folder name a role is found under, the inbox included — what a folder
#: pane draws as a system place rather than a second time among the person's own.
ROLE_FOLDER_NAMES: Final[frozenset[str]] = frozenset(
    {INBOX, *(name for names in _ROLE_NAMES.values() for name in names)}
)

#: The locations a query names in Gmail's words (``in:trash``, ``label:SENT``),
#: by what finds them on any server: the INBOX by its name, the rest by role.
_SEARCH_LOCATIONS: Final[dict[str, str]] = {
    "inbox": INBOX,
    "sent": SENT_ROLE,
    "trash": TRASH_ROLE,
    "drafts": DRAFTS_ROLE,
    "draft": DRAFTS_ROLE,
    "spam": JUNK_ROLE,
    "junk": JUNK_ROLE,
    "archive": ARCHIVE_ROLE,
}

#: One quoted string of a search, and what a backslash protects in it (RFC 3501 §9).
_QUOTED_STRING: Final = re.compile(r'"((?:[^"\\]|\\.)*)"', re.DOTALL)
_ESCAPED: Final = re.compile(r"\\(.)", re.DOTALL)
#: What would end a command, or cannot be in one: ``imaplib`` refuses it in an argument and
#: looks at no literal.
_COMMAND_BREAKS: Final = re.compile(r"[\x00\r\n]")
#: How a tagged NO opens when it names its reason (``[BADCHARSET (US-ASCII)]``).
_RESPONSE_CODE: Final = re.compile(rb"\s*\[([A-Za-z-]+)")


class _FolderInfo(Protocol):
    name: str
    delim: str
    flags: tuple[str, ...]


class _FolderManager(Protocol):
    def list(self) -> list[_FolderInfo]: ...

    def set(self, folder: str) -> object: ...


class _SelectedConnection(Protocol):
    @property
    def untagged_responses(self) -> Mapping[str, Sequence[bytes | None]]: ...


class _Session(Protocol):
    @property
    def folder(self) -> _FolderManager: ...

    @property
    def client(self) -> _SelectedConnection: ...


class _LiteralConnection(Protocol):
    """``imaplib``'s connection as its ``_command`` reads it: the stubs know of one literal,
    a text, and of text arguments."""

    literal: Callable[[bytes], bytes] | None

    def uid(self, command: str, *args: str | bytes) -> tuple[str, Sequence[bytes | None]]: ...


def open_imap_mailbox(factory: Callable[..., MailBox]) -> MailBox:
    """Authenticate only after certificate/hostname validation, with a bounded socket."""
    selected = (
        BoundedMailBox if current_read_owner() is not None and factory is MailBox else factory
    )
    return selected(
        settings.apple_imap_host,
        settings.apple_imap_port,
        ssl_context=ssl.create_default_context(),
        timeout=settings.apple_connection_timeout,
    )


@contextmanager
def authenticated_imap_mailbox(
    factory: Callable[..., MailBox], apple_id: str, app_password: str
) -> Iterator[MailBox]:
    """Own the verified connection before LOGIN/SELECT so every refusal closes it."""
    original: BaseException | None = None
    try:
        with open_imap_mailbox(factory) as mailbox:
            try:
                mailbox.login(apple_id, app_password)
                yield mailbox
            except BaseException as error:
                original = error
                raise
    except BaseException as error:
        if original is None or error is original:
            raise
        # The SDK's __exit__ can fail too; retain the operation's typed refusal.
        logger.warning("apple_imap_close_failed", error_type=type(error).__name__)
        logger.debug("apple_imap_close_error", error=str(error))
        raise original from error


def special_folder(mailbox: _Session, role: str) -> str:
    """The name of the folder holding ``role`` on this server.

    Args:
        mailbox: An open IMAP session.
        role: One of the ``*_ROLE`` constants.

    Returns:
        The folder flagged with the role, else the first known name present.

    Raises:
        MailboxFolderUnavailableError: The server has no such folder.
    """
    folders = mailbox.folder.list()
    for info in folders:
        if role.casefold() in {flag.casefold() for flag in info.flags}:
            return info.name
    present = {info.name for info in folders}
    for name in _ROLE_NAMES[role]:
        if name in present:
            return name
    raise MailboxFolderUnavailableError(role)


def is_sent_folder(mailbox: _Session, folder: str) -> bool:
    """Whether ``folder`` is this server's Sent folder (RFC 6154 ``\\Sent``, ADR-412).

    The INBOX never is, so ruling it out sends no command — a bounded read of the
    INBOX pays nothing for it; any other folder costs one ``LIST``. A server with no
    Sent folder holds none of the person's sent mail.

    Args:
        mailbox: An open IMAP session.
        folder: The folder a message was read in.

    Returns:
        True when every message of ``folder`` is one the person sent.
    """
    if folder == INBOX:
        return False
    try:
        return special_folder(mailbox, SENT_ROLE) == folder
    except MailboxFolderUnavailableError:
        return False


def requests_sent_folder(requested: str | None) -> bool:
    """Whether a query's ``label:`` / ``in:`` value names the Sent folder by its role."""
    return requested is not None and _SEARCH_LOCATIONS.get(requested.casefold()) == SENT_ROLE


def reads_sent_folder(mailbox: _Session, requested: str | None, folder: str) -> bool:
    """Whether a search reads the Sent folder (ADR-412).

    Asked by its role, it costs nothing; the INBOX is ruled out without a command; any
    other folder costs one ``LIST`` (``is_sent_folder``).

    Args:
        mailbox: An open IMAP session.
        requested: The query's ``label:`` / ``in:`` value, or None.
        folder: The folder the search reads (``search_folder``).

    Returns:
        True when every message the search finds is one the person sent.
    """
    return requests_sent_folder(requested) or is_sent_folder(mailbox, folder)


def marked_as_sent(messages: list[dict[str, Any]], *, sent: bool) -> list[dict[str, Any]]:
    """The messages, each saying ``SENT`` when they were read in the Sent folder.

    IMAP has no « sent » flag: the folder says it (ADR-412).

    Args:
        messages: Normalised messages, changed in place.
        sent: Whether they were read in the Sent folder.

    Returns:
        The same messages.
    """
    if sent:
        for message in messages:
            add_label(message, SENT_LABEL)
    return messages


def search_folder(mailbox: _Session, requested: str | None) -> str:
    """The folder a search reads (``mail_folders``).

    Args:
        mailbox: An open IMAP session.
        requested: The ``label:`` / ``in:`` value of the query, or None.

    Returns:
        The INBOX when the query names none; a system location found by its
        role; else the folder of the person's own the value names, whatever
        its case, by its own name or its path.

    Raises:
        MailboxFolderUnavailableError: A system location the server lacks.
        MailFolderLookupError: A name no folder, or several, answer to.
    """
    if requested is None:
        return INBOX
    location = _SEARCH_LOCATIONS.get(requested.casefold())
    if location is not None:
        return INBOX if location == INBOX else special_folder(mailbox, location)
    folders = []
    for info in mailbox.folder.list():
        segments = info.name.split(info.delim) if info.delim else [info.name]
        folders.append(MailFolder(info.name, "/".join(segments), segments[-1]))
    return find_mail_folder(folders, requested).folder_id


def search_uids(mailbox: MailBox, criteria: UserString) -> list[str]:
    """The UIDs of the selected folder that answer ``criteria``, whatever the script of its words.

    A search in plain ASCII is the library's own. In any other, each quoted string holding
    more than ASCII leaves as a LITERAL of its UTF-8 octets, under ``CHARSET UTF-8``: a quoted
    string holds 7-bit characters alone (RFC 3501 §4.3). Whether iCloud serves it could not be
    measured (ADR-287), so a refusal is said, never read as « no mail ».

    Args:
        mailbox: An open session, the folder selected.
        criteria: The search, as the library writes it for IMAP.

    Returns:
        The UIDs, as the server orders them.

    Raises:
        ValueError: The server refuses the characters (``SEARCH_CHARACTERS_REFUSED``), or the
            search holds a line break: an ANSWER, which the client's retry never asks again.
        MailboxUidsError: The server refuses the search for a reason of its own.
    """
    text = str(criteria)
    if text.isascii():
        return mailbox.uids(criteria)
    if _COMMAND_BREAKS.search(text):
        raise ValueError("NUL, CR and LF not allowed in a search")
    first, *rest = _lines_with_literals(text)
    connection = cast(_LiteralConnection, mailbox.client)
    connection.literal = _SearchLines(rest).next_line
    try:
        answer = connection.uid("SEARCH", "CHARSET", "UTF-8", first)
    except IMAP4.abort:
        raise
    except IMAP4.error:  # BAD, whose text may quote the search: neither chained nor logged
        raise _characters_refused("BAD", None) from None
    finally:
        # Left there by a command that never went, it would be appended to the next one.
        connection.literal = None
    status, data = answer
    said = data[0] or b""
    if status == "NO":
        code = _RESPONSE_CODE.match(said)
        if code is None or code[1].upper() == b"BADCHARSET":
            raise _characters_refused("NO", "BADCHARSET" if code else None)
    check_command_status(answer, MailboxUidsError)
    return said.decode().split()


def _lines_with_literals(criteria: str) -> list[bytes]:
    """The lines of a search whose strings beyond ASCII travel as literals (RFC 3501 §4.3).

    Each line but the last ends by announcing how many octets open the next one.

    Raises:
        UnicodeEncodeError: Text beyond ASCII outside a quoted string, or that UTF-8 has no
            octets for (a lone surrogate); a ``ValueError``, raised before anything is sent.
    """
    lines, line, read = [], b"", 0
    for quoted in _QUOTED_STRING.finditer(criteria):
        if quoted[0].isascii():
            continue
        octets = _ESCAPED.sub(r"\1", quoted[1]).encode("utf-8")
        lines.append(line + criteria[read : quoted.start()].encode("ascii") + b"{%d}" % len(octets))
        line, read = octets, quoted.end()
    return [*lines, line + criteria[read:].encode("ascii")]


class _SearchLines:
    """The lines of a search after its first, each handed over when the server asks for it.

    ``imaplib`` calls ``literal`` at every continuation when it is a bound METHOD — anything
    else is taken for the one text to send — and ends what it is handed with CRLF.
    """

    def __init__(self, lines: Sequence[bytes]) -> None:
        self._lines = iter(lines)

    def next_line(self, _continuation: bytes) -> bytes:
        """The next line, its CRLF left to ``imaplib``.

        Raises:
            IMAP4.abort: The server asks for more than the search holds.
        """
        line = next(self._lines, None)
        if line is None:
            raise IMAP4.abort("the server asks for more than the search holds")
        return line


def _characters_refused(status: str, code: str | None) -> ValueError:
    """What a search the server refuses in UTF-8 raises; its facts are logged, not its words.

    RFC 3501 §6.4.4: NO is « can't search that charset or criteria », its ``BADCHARSET``
    code only recommended. Any OTHER code names a trouble of the server's (RFC 5530), and
    stays a failure like another.
    """
    logger.warning("apple_search_characters_refused", status=status, response_code=code)
    return ValueError(SEARCH_CHARACTERS_REFUSED)


def mailbox_account_scope(principal: str) -> str:
    """Pseudonymous endpoint/account identity; a reconfiguration isolates old caches and IDs."""
    if not principal.strip():
        raise ValueError("The mailbox account identity is unavailable.")
    identity = json.dumps(
        (settings.apple_imap_host, settings.apple_imap_port, principal.strip().casefold())
    )
    return hashlib.sha256(identity.encode()).hexdigest()


def mailbox_scope(mailbox: _Session, folder: str, principal: str) -> str:
    """Bind IDs to SELECT's UIDVALIDITY, not a later STATUS of a possibly recreated name."""
    values = mailbox.client.untagged_responses.get("UIDVALIDITY") or ()
    if len(values) != 1 or not isinstance(values[0], bytes) or not 1 <= len(values[0]) <= 10:
        raise ValueError("The selected mailbox did not provide UIDVALIDITY.")
    try:
        validity = values[0].decode("ascii")
    except UnicodeDecodeError:
        raise ValueError("The selected mailbox did not provide a usable UIDVALIDITY.") from None
    if not is_uid(validity):
        raise ValueError("The selected mailbox did not provide a usable UIDVALIDITY.")
    return scope_digest(mailbox_account_scope(principal), folder, int(validity))


def message_cache_key(user_id: UUID, principal: str, handle: str) -> str:
    """Keep cached mailbox contents isolated across a principal change."""
    return (
        f"apple_email:{user_id}:{principal_digest(mailbox_account_scope(principal))}:msg:{handle}"
    )


def select_message_folder(
    mailbox: _Session, location: MessageLocation, *, principal: str | None = None
) -> str | None:
    """Select the folder a message id names (``imap_handles``).

    Args:
        mailbox: An open IMAP session.
        location: What the id says.

    Returns:
        The folder's name, selected; None when no folder of this server has
        the digest the id carries (renamed, deleted, or another account's).
    """
    if principal is not None and location.scope_digest is None:
        return None
    folder = (
        INBOX
        if location.folder_digest is None
        else next(
            (
                info.name
                for info in mailbox.folder.list()
                if folder_digest(info.name) == location.folder_digest
            ),
            None,
        )
    )
    if folder is None:
        return None
    mailbox.folder.set(folder)
    if principal is not None and mailbox_scope(mailbox, folder, principal) != location.scope_digest:
        return None
    return folder


def located_message(message_id: str) -> MessageLocation:
    """Where an id says its message is; an id that cannot be one names no message.

    Raises:
        ImapMessageNotFoundError: The id lacks a valid account/folder/UIDVALIDITY binding.
    """
    location = read_message_handle(message_id)
    if location is None or location.scope_digest is None:
        raise ImapMessageNotFoundError(
            "Message not found: list the messages again for a current identifier."
        )
    return location


def checked_uid(handle: str) -> str:
    """A UID, or not found: anything but digits never reaches an IMAP command."""
    if not is_uid(handle):
        raise MailboxDraftNotFoundError(handle)
    return handle


def require_targeted_removal(mailbox: MailBox) -> None:
    """Global EXPUNGE also destroys other clients' deleted messages (RFC 4315)."""
    if "UIDPLUS" not in mailbox.client.capabilities:
        raise MailboxOperationUnavailableError("UIDPLUS is required for targeted removal.")


def remove_messages(mailbox: MailBox, uids: Sequence[str]) -> None:
    """Mark and expunge only these UIDs, without a global EXPUNGE or replay."""
    if not uids:
        return
    sequence = ",".join(checked_uid(uid) for uid in dict.fromkeys(uids))
    require_targeted_removal(mailbox)
    marked = mailbox.client.uid("STORE", sequence, "+FLAGS.SILENT", r"(\Deleted)")
    check_command_status(marked, MailboxDeleteError)
    removed = mailbox.client.uid("EXPUNGE", sequence)
    check_command_status(removed, MailboxExpungeError)


def move_messages(mailbox: MailBox, uids: Sequence[str], destination: str) -> None:
    """Native MOVE, or one COPY followed by targeted UID EXPUNGE."""
    checked = [checked_uid(uid) for uid in dict.fromkeys(uids)]
    if not checked:
        return
    if "MOVE" in mailbox.client.capabilities:
        mailbox.move(checked, destination)
        return
    require_targeted_removal(mailbox)  # Refuse before copying if cleanup is unsafe.
    mailbox.copy(checked, destination)
    remove_messages(mailbox, checked)


__all__ = [
    "ARCHIVE_ROLE",
    "DRAFTS_ROLE",
    "JUNK_ROLE",
    "ROLE_FOLDER_NAMES",
    "SENT_ROLE",
    "TRASH_ROLE",
    "checked_uid",
    "is_sent_folder",
    "marked_as_sent",
    "mailbox_scope",
    "mailbox_account_scope",
    "message_cache_key",
    "move_messages",
    "open_imap_mailbox",
    "remove_messages",
    "require_targeted_removal",
    "reads_sent_folder",
    "requests_sent_folder",
    "search_folder",
    "search_uids",
    "select_message_folder",
    "special_folder",
]
