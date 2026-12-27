"""What the person said in an e-mail to LIA: the words its turn runs on (spec 2026-12-23, §6).

A pure function of what the mailbox read. A new thread says its subject, then its body. A
reply says its own words alone — however short, their signature and the history they
quote left behind — under the message of LIA's it answers, as a reply on a channel is
read (``channels.message_words.with_quote``): « oui » is never ambiguous. A forward is
the person's message, and what it carries is somebody else's text: quoted literally
under their line (ADR-316), so a model reads it as material and its markup draws nothing.

Nothing is cut in silence. An e-mail that says nothing, or more than a chat message may
hold, is no turn: the caller tells its sender, with the bound. One that says nothing and
carries files says their names, as a message that sends files with no word does on a
channel.
"""

from __future__ import annotations

from collections.abc import Sequence

from src.core.constants import CHAT_MESSAGE_MAX_LENGTH
from src.domains.channels.message_words import files_as_words, with_quote
from src.domains.connectors.clients.normalizers.reply_trimming import (
    forwarded_part,
    without_signature,
    written_words,
)
from src.domains.shared.markdown_literal import literal_quote

__all__ = ["MessageTooLong", "NotATurn", "NothingSaid", "answer_to_question", "said_by_person"]

#: What separates the parts of what was said: a blank line, as the chat reads paragraphs.
_PARAGRAPH = "\n\n"


class NotATurn(Exception):
    """An e-mail of the person's that runs no turn: its sender is told why."""


class NothingSaid(NotATurn):
    """The e-mail holds no word of the person's (an empty one, a bare quote, a signature)."""


class MessageTooLong(NotATurn):
    """What the e-mail says is longer than a chat message may be.

    Attributes:
        length: How many characters it says.
        bound: The most a chat message holds.
    """

    def __init__(self, length: int, bound: int) -> None:
        super().__init__(f"{length} characters said, {bound} at most")
        self.length = length
        self.bound = bound


def _joined(*parts: str) -> str:
    return _PARAGRAPH.join(part for part in parts if part)


def said_by_person(
    *, subject: str, body: str, answered: str | None, files: Sequence[str] = ()
) -> str:
    """The words a turn runs on, from an e-mail the person wrote.

    Args:
        subject: The e-mail's subject.
        body: The text its sender wrote, as sent: quoted history and signature included.
        answered: The text of the e-mail of LIA's it replies to, as LIA sent it; None
            when it replies to none LIA knows.
        files: The names of the files it carries, in its order.

    Returns:
        A reply's own words under an excerpt of the message it answers; else the
        subject, then the body — what a forward carries quoted literally under the
        person's line. An e-mail that says nothing and carries files says their names.

    Raises:
        NothingSaid: The e-mail holds no word of the person's, and no file.
        MessageTooLong: What it says is past the chat's bound.
    """
    subject = subject.strip()
    # LIA closes its own e-mail with what its turn cost, under the signature separator
    # (``markdown_email.TEXT_FOOTER_SEPARATOR``): bookkeeping, never what a reply answers.
    quoted = without_signature(answered).strip() if answered else ""
    forward = forwarded_part(body, subject=subject)
    if forward is not None:
        own, carried = forward
        said = _joined(subject, without_signature(own).strip(), literal_quote(carried))
    else:
        # A reply's subject is its thread's, already said: its body alone is new.
        said = _joined("" if quoted else subject, written_words(body))
    said = said or _files_alone(files)
    if quoted:
        said = with_quote(said, quoted)
    return _within_the_bound(said)


def answer_to_question(body: str, *, files: Sequence[str] = ()) -> str:
    """The person's answer to a question LIA asked them by e-mail: their own words, alone.

    The question frames them, as it does a message typed under it in the chat: a quote of
    the question above them would read as part of the answer (the rule of a channel's
    reply, ``channels.inbound_handler``), and a thread's subject is no answer.

    Args:
        body: The text of the reply, as sent: quoted history and signature included.
        files: The names of the files the reply carries, in its order.

    Returns:
        What the person wrote; the names of the files they sent, when they wrote nothing.

    Raises:
        NothingSaid: The reply holds no word of the person's, and no file.
        MessageTooLong: What it says is past the chat's bound.
    """
    return _within_the_bound(written_words(body) or _files_alone(files))


def _files_alone(files: Sequence[str]) -> str:
    """What an e-mail that says nothing says: the names of its files, as a message that
    sends files with no word does on every surface (``channels.message_words``).

    Raises:
        NothingSaid: It carries no file either.
    """
    if not files:
        raise NothingSaid
    return files_as_words(files)


def _within_the_bound(said: str) -> str:
    """What was said, refused past what a chat message may hold: never cut."""
    if len(said) > CHAT_MESSAGE_MAX_LENGTH:
        raise MessageTooLong(len(said), CHAT_MESSAGE_MAX_LENGTH)
    return said
