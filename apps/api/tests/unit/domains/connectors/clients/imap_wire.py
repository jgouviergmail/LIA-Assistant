"""An IMAP4rev1 server on the wire, in memory, for the real ``imaplib`` and ``imap_tools``.

No iCloud account can be measured (ADR-344; no live proof on a consumer mailbox since
2026-11-11), so what the Apple client really sends is exercised against a server speaking
RFC 3501 through the very socket ``imaplib`` opens. Nothing of ``imap_tools`` is replaced:
its SEARCH, its FETCH — one per message, or one for a set of them — and its reading of
FLAGS and literals all run, and every command the library sends is received, recorded and
answered as the RFC shapes it (§6.3.1 SELECT, §6.4.4 SEARCH, §6.4.5 and §7.4.2 FETCH, §7.1
the greeting). A literal is received as §4.3 and §7.5 say: announced by its count of OCTETS
at the end of a line, asked for by a continuation, and taken by that count; an 8-bit byte
anywhere else, a quoted string included, is refused.

Three things a fixture cannot know of iCloud are OPTIONS here, so a test says which it
stands on: whether the greeting carries ``[CAPABILITY …]`` (it spares the client one
command), where a FETCH answer states FLAGS (a server orders the items as it pleases), and
whether a search in UTF-8 is served — or refused, in which words and at which moment.
What is not scripted answers ``BAD``: a gap in the script fails loudly, never silently.
"""

from __future__ import annotations

import io
import re
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from datetime import date, datetime
from email import message_from_bytes
from email.message import EmailMessage
from email.policy import SMTP, default
from imaplib import IMAP4_SSL
from typing import Final, NamedTuple

import pytest

_CAPABILITIES: Final = "IMAP4rev1 UIDPLUS"
_SYSTEM_FLAGS: Final = r"\Answered \Flagged \Deleted \Seen \Draft"
_MONTHS: Final = "Jan Feb Mar Apr May Jun Jul Aug Sep Oct Nov Dec".split()
#: What a line ends by to announce the octets that follow it.
_ANNOUNCES: Final = re.compile(rb"\{(\d+)\}$")
_TOKEN: Final = re.compile(
    r'\s*(?:"(?P<quoted>(?:[^"\\]|\\.)*)"|(?P<literal>\{\d+\}$)|(?P<word>[()]|[^\s()"{]+))'
)


@dataclass(slots=True)
class _Stored:
    raw: bytes
    received: datetime
    flags: tuple[str, ...]


class _Token(NamedTuple):
    """One word of a search, or the text of one of its strings, quoted or literal."""

    value: str
    is_text: bool = False


class _Search:
    """The keys of one SEARCH, read as RFC 3501 §6.4.4 writes them, over one folder."""

    def __init__(self, tokens: Sequence[_Token], folder: Mapping[int, _Stored]) -> None:
        self._tokens = list(tokens)
        self._folder = folder

    def found(self) -> list[int]:
        """The UIDs answering every key.

        Raises:
            ValueError: A key this server does not script, or a malformed one.
            IndexError: A key that ends too soon.
        """
        found = self._keys()
        if self._tokens:
            raise ValueError(self._tokens)
        return sorted(found)

    def _keys(self) -> set[int]:
        found = set(self._folder)
        while self._tokens and self._tokens[0] != _Token(")"):
            found &= self._key()
        return found

    def _key(self) -> set[int]:
        name = self._word()
        if name == "(":
            found = self._keys()
            if self._word() != ")":
                raise ValueError(name)
            return found
        if name == "NOT":
            return set(self._folder) - self._key()
        if name == "ALL":
            return set(self._folder)
        if name == "UID":
            return {int(uid) for uid in self._word().split(",")} & set(self._folder)
        if name in ("SINCE", "BEFORE"):
            day, month, year = self._word().split("-")
            bound = date(int(year), _MONTHS.index(month) + 1, int(day))
            # The internal date, time and zone disregarded (§6.4.4).
            return {
                uid
                for uid, stored in self._folder.items()
                if (stored.received.date() >= bound) is (name == "SINCE")
            }
        if name in ("FROM", "TO", "CC", "SUBJECT", "TEXT"):
            wanted = self._text().casefold()
            return {
                uid
                for uid, stored in self._folder.items()
                if wanted in _searched_text(stored, name).casefold()
            }
        raise ValueError(name)

    def _word(self) -> str:
        token = self._tokens.pop(0)
        if token.is_text:
            raise ValueError(token)
        return token.value

    def _text(self) -> str:
        token = self._tokens.pop(0)
        if token.value in ("(", ")") and not token.is_text:
            raise ValueError(token)
        return token.value


def _searched_text(stored: _Stored, name: str) -> str:
    """What a text key looks in: one header, decoded, or for TEXT the headers and the body."""
    message = message_from_bytes(stored.raw, policy=default)
    if name != "TEXT":
        return str(message.get(name, ""))
    body = message.get_body(("plain",))
    headers = "\n".join(f"{key}: {value}" for key, value in message.items())
    return f"{headers}\n{body.get_content() if body is not None else ''}"


@dataclass
class WireImapServer:
    """One mailbox — its INBOX, and the folders a test files into — on an IMAP4rev1 wire.

    Attributes:
        greets_with_capabilities: The greeting carries ``[CAPABILITY …]``.
        flags_after_body: A FETCH answer states FLAGS after the message literal.
        utf8_refusal: What a search naming ``CHARSET UTF-8`` is answered instead of being
            served (``NO [BADCHARSET (US-ASCII)] …``); None serves it.
        refuses_before_the_text: That refusal comes in place of the first continuation, not
            once the command is whole.
        commands: Every command received, by its name (``UID FETCH``), in order.
        received: Every command received, whole and as sent, its tag alone taken out.
    """

    greets_with_capabilities: bool = False
    flags_after_body: bool = False
    utf8_refusal: str | None = None
    refuses_before_the_text: bool = False
    commands: list[str] = field(default_factory=list)
    received: list[bytes] = field(default_factory=list)
    _folders: dict[str, dict[int, _Stored]] = field(default_factory=lambda: {"INBOX": {}})
    _selected: str = "INBOX"

    @property
    def _inbox(self) -> dict[int, _Stored]:
        return self._folders["INBOX"]

    def deliver(
        self,
        uid: int,
        message: EmailMessage,
        *,
        received: datetime,
        flags: tuple[str, ...] = (),
        folder: str = "INBOX",
    ) -> None:
        """File a message in ``folder`` under ``uid``, as it travels: CRLF line ends."""
        stored = _Stored(message.as_bytes(policy=SMTP), received, flags)
        self._folders.setdefault(folder, {})[uid] = stored

    def searches(self) -> list[bytes]:
        """Every search received, whole and as sent, its tag alone taken out."""
        return [command for command in self.received if command.startswith(b"UID SEARCH ")]

    def flag(self, uid: int, *flags: str) -> None:
        """Add flags to a message, as the client that answers it does (``STORE +FLAGS``)."""
        stored = self._inbox[uid]
        stored.flags = (*stored.flags, *flags)

    def greeting(self) -> bytes:
        code = f"[CAPABILITY {_CAPABILITIES}] " if self.greets_with_capabilities else ""
        return f"* OK {code}IMAP4rev1 service ready\r\n".encode()

    def refusal_at_once(self, line: bytes) -> bytes | None:
        """The refusal of a search in UTF-8 said in place of asking for its text."""
        tag, _, command = line.partition(b" ")
        if not self.refuses_before_the_text or b"CHARSET UTF-8" not in command:
            return None
        self._record(command, [line])
        return b"%s %s\r\n" % (tag, (self.utf8_refusal or "").encode())

    def _record(self, command: bytes, pieces: Sequence[bytes]) -> str:
        """Keep a command as it was received; its name (``UID FETCH``)."""
        words = command.decode("ascii", "replace").upper().split(" ")
        name = " ".join(words[:2]) if words[0] == "UID" else words[0]
        self.commands.append(name)
        # A line ends with CRLF, a literal with nothing of its own.
        whole = b"".join(
            piece if index % 2 else piece + b"\r\n" for index, piece in enumerate(pieces)
        )
        self.received.append(whole.partition(b" ")[2])
        return name

    def answer(self, pieces: Sequence[bytes]) -> bytes:
        """What the server sends back for one command, tagged completion included.

        Args:
            pieces: The command's lines without their CRLF, and between two of them the
                octets of the literal the first one announced.
        """
        tag, _, command = pieces[0].partition(b" ")
        name = self._record(command, pieces)
        if not all(line.isascii() for line in pieces[::2]):
            return tag + b" BAD 8-bit data outside a literal\r\n"
        arguments = command.decode()[len(name) + 1 :]
        if name == "UID SEARCH":
            return self._search(arguments, pieces[1:], tag.decode()).encode()
        scripted = {
            "CAPABILITY": lambda _: f"* CAPABILITY {_CAPABILITIES}\r\n".encode(),
            "LOGIN": lambda _: b"",
            "LOGOUT": lambda _: b"* BYE IMAP4rev1 server logging out\r\n",
            "LIST": lambda _: self._list(),
            "SELECT": self._select,
            "UID FETCH": self._fetch,
        }.get(name)
        untagged = scripted(arguments) if scripted is not None and len(pieces) == 1 else None
        if untagged is None:
            return f"{tag.decode()} BAD {name} is not scripted here\r\n".encode()
        return untagged + f"{tag.decode()} OK {name} completed\r\n".encode()

    def _list(self) -> bytes:
        roles = {"Drafts": " \\Drafts"}
        return "".join(
            f'* LIST (\\HasNoChildren{roles.get(name, "")}) "/" "{name}"\r\n'
            for name in self._folders
        ).encode()

    def _select(self, mailbox: str) -> bytes | None:
        name = mailbox.strip('"')
        name = "INBOX" if name.upper() == "INBOX" else name
        if name not in self._folders:
            return None
        self._selected = name
        folder = self._folders[name]
        return (
            f"* {len(folder)} EXISTS\r\n"
            "* 0 RECENT\r\n"
            f"* FLAGS ({_SYSTEM_FLAGS})\r\n"
            f"* OK [PERMANENTFLAGS ({_SYSTEM_FLAGS} \\*)] Flags permitted\r\n"
            "* OK [UIDVALIDITY 1] UIDs valid\r\n"
            f"* OK [UIDNEXT {max(folder, default=0) + 1}] Predicted next UID\r\n"
        ).encode()

    def _search(self, first_line: str, rest: Sequence[bytes], tag: str) -> str:
        """UID SEARCH under the charset it names, its strings quoted or literal."""
        _, charset, first_line = first_line.split(" ", 2)
        if charset == "UTF-8" and self.utf8_refusal is not None:
            return f"{tag} {self.utf8_refusal}\r\n"
        try:
            tokens = _tokens([first_line.encode(), *rest], charset)
            found = _Search(tokens, self._folders[self._selected]).found()
        except (IndexError, ValueError) as unread:
            return f"{tag} BAD search not scripted here ({type(unread).__name__})\r\n"
        untagged = f"* SEARCH {' '.join(map(str, found))}".rstrip()
        return f"{untagged}\r\n{tag} OK UID SEARCH completed\r\n"

    def _fetch(self, arguments: str) -> bytes:
        """UID FETCH of ``(BODY.PEEK[…] UID FLAGS RFC822.SIZE)``; an absent UID is skipped.

        A set is answered in mailbox order, whatever the order it was asked in.
        """
        sequence, _, parts = arguments.partition(" ")
        headers_only = "[HEADER]" in parts
        section = "BODY[HEADER]" if headers_only else "BODY[]"
        folder = self._folders[self._selected]
        numbers = {uid: index for index, uid in enumerate(sorted(folder), 1)}
        answer = bytearray()
        for uid in sorted(int(uid) for uid in sequence.split(",")):
            stored = folder.get(uid)
            if stored is None:
                continue
            body = stored.raw.split(b"\r\n\r\n", 1)[0] + b"\r\n\r\n" if headers_only else stored.raw
            flags = f"FLAGS ({' '.join(stored.flags)})"
            head = f"* {numbers[uid]} FETCH (UID {uid} RFC822.SIZE {len(stored.raw)}"
            if self.flags_after_body:
                answer += f"{head} {section} {{{len(body)}}}\r\n".encode() + body
                answer += f" {flags})\r\n".encode()
            else:
                answer += f"{head} {flags} {section} {{{len(body)}}}\r\n".encode() + body
                answer += b")\r\n"
        return bytes(answer)


def _tokens(pieces: Sequence[bytes], charset: str) -> list[_Token]:
    """A search's words and strings, each literal in the place its count held.

    Raises:
        ValueError: What no token starts with, or octets that are not of the charset.
    """
    tokens: list[_Token] = []
    for index in range(0, len(pieces), 2):
        line, read = pieces[index].decode("ascii"), 0
        while read < len(line):
            token = _TOKEN.match(line, read)
            if token is None:
                raise ValueError(line[read:])
            read = token.end()
            if token["quoted"] is not None:
                tokens.append(_Token(re.sub(r"\\(.)", r"\1", token["quoted"]), is_text=True))
            elif token["literal"] is not None:
                tokens.append(_Token(pieces[index + 1].decode(charset), is_text=True))
            else:
                tokens.append(_Token(token["word"]))
    return tokens


class _Wire:
    """The client's end of the connection: each command is answered once it is whole."""

    def __init__(self, server: WireImapServer) -> None:
        self._server = server
        self._unread = bytearray(server.greeting())
        self._sent = bytearray()
        #: The command being received: its lines, and between two of them a literal.
        self._pieces: list[bytes] = []
        self._announced = 0

    def sendall(self, data: bytes) -> None:
        self._sent += data
        while self._received_a_piece():
            pass

    def _received_a_piece(self) -> bool:
        """Take the next line or literal off what was sent, if all of it is there."""
        if len(self._pieces) % 2:  # The last line announced a literal: that many octets.
            if len(self._sent) < self._announced:
                return False
            self._pieces.append(bytes(self._sent[: self._announced]))
            del self._sent[: self._announced]
            return True
        line, end, _ = bytes(self._sent).partition(b"\r\n")
        if not end:
            return False
        del self._sent[: len(line) + len(end)]
        self._pieces.append(line)
        announces = _ANNOUNCES.search(line)
        if announces is None:
            self._unread += self._server.answer(self._pieces)
            self._pieces = []
        elif (refusal := self._server.refusal_at_once(line)) is not None:
            self._unread += refusal
            self._pieces = []
        else:
            self._announced = int(announces[1])
            self._unread += b"+ Ready for literal data\r\n"
        return True

    def recv(self, size: int) -> bytes:
        chunk = bytes(self._unread[:size])
        del self._unread[:size]
        return chunk

    def makefile(self, _mode: str) -> io.BytesIO:
        return io.BytesIO()  # imaplib keeps it to close it; what it reads comes from recv

    def shutdown(self, _how: int) -> None:
        """Nothing to tear down: the connection is this object."""

    def close(self) -> None:
        """Nothing to tear down: the connection is this object."""


def plug_imap_wire(monkeypatch: pytest.MonkeyPatch, server: WireImapServer) -> None:
    """Make every IMAP connection opened from here on reach ``server``, with no network."""
    monkeypatch.setattr(IMAP4_SSL, "_create_socket", lambda _client, _timeout: _Wire(server))
