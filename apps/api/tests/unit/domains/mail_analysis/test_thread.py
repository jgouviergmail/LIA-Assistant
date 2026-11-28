"""The earlier messages of a mail's conversation (``mail_analysis.thread``).

What must hold: a brief reads what was said BEFORE the mail — never the mail itself, never what
came after —, the newest kept, oldest first, one line each on the reader's wall, its writer by
name, « the reader » for their own, never an address; and a conversation that could not be read
says so, never « none ».
"""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Any
from zoneinfo import ZoneInfo

import pytest

from src.core.constants import MAIL_ANALYSIS_THREAD_LINE_MAX_CHARS
from src.domains.connectors.clients.mail_conversation import Conversation
from src.domains.mail_analysis.mail_block import lines
from src.domains.mail_analysis.thread import read_thread, thread_lines

pytestmark = pytest.mark.unit

TOKYO = ZoneInfo("Asia/Tokyo")


def _at(day: int, hour: int) -> str:
    return str(int(datetime(2026, 11, day, hour, 0, tzinfo=UTC).timestamp() * 1000))


def _message(message_id: str, day: int, sender: str, **extra: Any) -> dict[str, Any]:
    return {
        "id": message_id,
        "threadId": "th-1",
        "from": sender,
        "internalDate": _at(day, 7),
        "subject": "Budget",
        **extra,
    }


MAIL = _message("m-4", 23, "Claire Martin <claire@atelier.example>")
CONVERSATION = Conversation(
    messages=(
        _message("m-1", 18, "Claire Martin <claire@atelier.example>", snippet="Je propose jeudi."),
        _message("m-2", 19, "Camille <me@example.org>", labelIds=["SENT"], snippet="Jeudi 14 h ?"),
        _message("m-3", 20, "noreply@atelier.example", snippet="Rappel " * 80),
        MAIL,
        _message("m-5", 24, "Claire Martin <claire@atelier.example>", snippet="Après coup."),
    )
)


def test_what_was_said_before_the_mail_one_line_each_on_the_reader_s_wall() -> None:
    said = thread_lines(CONVERSATION, MAIL, TOKYO, max_lines=2)
    # The newest two of the earlier messages, oldest first; the mail and what followed apart.
    assert len(said) == 2
    assert said[0] == f"2026-11-19 16:00 {lines()['thread_reader']}: Jeudi 14 h ?"
    assert said[1].startswith(f"2026-11-20 16:00 {lines()['thread_unnamed']}: Rappel")
    assert len(said[1].split(": ", 1)[1]) <= MAIL_ANALYSIS_THREAD_LINE_MAX_CHARS
    assert not any("@" in line for line in said)
    whole = thread_lines(CONVERSATION, MAIL, TOKYO, max_lines=10)
    assert whole[0] == "2026-11-18 16:00 Claire Martin: Je propose jeudi."
    assert not any("Après coup" in line for line in whole)


def test_a_message_without_a_preview_is_told_by_its_subject() -> None:
    bare = Conversation(messages=(_message("m-1", 18, "Paul <p@x.example>"), MAIL))
    assert thread_lines(bare, MAIL, TOKYO, max_lines=5) == ("2026-11-18 16:00 Paul: Budget",)


class _Mailbox:
    def __init__(self, answer: dict[str, Conversation] | Exception) -> None:
        self.answer = answer
        self.asked: list[int] = []

    async def conversations_of(
        self, messages: list[dict[str, Any]], max_messages: int
    ) -> dict[str, Conversation]:
        self.asked.append(max_messages)
        if isinstance(self.answer, Exception):
            raise self.answer
        return self.answer


class TestTheRead:
    async def test_the_conversation_read_whole_gives_its_lines(self) -> None:
        read = await read_thread(_Mailbox({"th-1": CONVERSATION}), MAIL, TOKYO)
        assert read.status == "used" and len(read.items) == 3

    async def test_a_conversation_holding_the_mail_alone_is_empty(self) -> None:
        alone = Conversation(messages=(MAIL,))
        assert (await read_thread(_Mailbox({"th-1": alone}), MAIL, TOKYO)).status == "empty"
        assert (await read_thread(_Mailbox({}), {"id": "m-9"}, TOKYO)).status == "empty"

    async def test_a_mail_its_conversation_is_named_after_opens_it_and_nothing_is_asked(
        self,
    ) -> None:
        # A conversation named after a mail starts with it (Gmail names a thread after its
        # first message): nothing was said before it, and the mailbox is not asked.
        mailbox = _Mailbox({"th-1": CONVERSATION})
        first = {**MAIL, "id": "th-1"}
        assert (await read_thread(mailbox, first, TOKYO)).status == "empty"
        assert mailbox.asked == []

    async def test_a_cut_conversation_says_so(self) -> None:
        cut = Conversation(messages=CONVERSATION.messages, truncated=True)
        assert (await read_thread(_Mailbox({"th-1": cut}), MAIL, TOKYO)).cut is True

    @pytest.mark.parametrize(
        "answer", [{}, ConnectionError("down")], ids=["absent", "the provider failed"]
    )
    async def test_a_conversation_that_could_not_be_read_says_so(
        self, answer: dict[str, Conversation] | Exception
    ) -> None:
        assert (await read_thread(_Mailbox(answer), MAIL, TOKYO)).status == "unavailable"
