"""What a proactive notification opens from: the conversation it lands in (ADR-407).

ONE door for the interest and heartbeat notifications: the last exchanges are read
through the conversation's own door, filed on the surface that read them, said when they
could not be read — and shown to a model one line an exchange, in the one stamp of
ADR-381.
"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from typing import Any
from uuid import UUID, uuid4
from zoneinfo import ZoneInfo

import pytest

import src.domains.shared.conversation_opening as conversation_opening
from src.domains.conversations.recent_exchanges import Exchange
from src.domains.shared.consultation_surfaces import CONSULTATION_SURFACES
from src.domains.shared.conversation_opening import (
    no_conversation,
    read_opening_exchanges,
    readable_text,
    render_exchanges,
)

pytestmark = pytest.mark.unit

TUESDAY = datetime(2026, 11, 10, 0, 12, tzinfo=UTC)


@pytest.fixture
def consulted(monkeypatch: pytest.MonkeyPatch) -> list[dict[str, Any]]:
    """What the door files in the person's consultation register."""
    filed: list[dict[str, Any]] = []
    monkeypatch.setattr(
        conversation_opening,
        "record_surface_consultations",
        lambda **kwargs: filed.append(kwargs),
    )
    return filed


class TestWhatANotificationOpensFrom:
    """Read through the one door, as a model reads it, and filed on the notification's surface."""

    async def test_the_conversation_is_read_as_words_and_filed_on_the_surface_that_read_it(
        self, monkeypatch: pytest.MonkeyPatch, consulted: list[dict[str, Any]]
    ) -> None:
        asked: dict[str, Any] = {}
        exchanges = [Exchange(written_at=TUESDAY, role="user", text="Thanks, that will do.")]

        async def read(user_id: UUID, **kwargs: Any) -> list[Exchange]:
            asked.update(user_id=user_id, **kwargs)
            return exchanges

        monkeypatch.setattr(conversation_opening, "read_recent_exchanges", read)
        person = uuid4()

        read_back = await read_opening_exchanges(
            person, surface="heartbeat", limit=4, max_chars=120
        )

        assert read_back == tuple(exchanges)
        assert asked == {"user_id": person, "flatten": readable_text, "limit": 4, "max_chars": 120}
        # Reading the person's words is a consultation, filed like the owner call's (ADR-263).
        assert [
            (row["surface"], row["user_id"], list(row["opened"]), list(row["failed"]))
            for row in consulted
        ] == [("heartbeat", str(person), ["recent_exchanges"], [])]

    async def test_an_operator_who_sets_no_exchange_has_none_read_and_none_filed(
        self, monkeypatch: pytest.MonkeyPatch, consulted: list[dict[str, Any]]
    ) -> None:
        """Zero switches the opening's reading off entirely: nothing read, nothing filed."""

        async def read(user_id: UUID, **kwargs: Any) -> list[Exchange]:
            raise AssertionError("the conversation must not be read")

        monkeypatch.setattr(conversation_opening, "read_recent_exchanges", read)

        assert (
            await read_opening_exchanges(uuid4(), surface="interest", limit=0, max_chars=300) == ()
        )
        assert consulted == []

    async def test_a_conversation_that_cannot_be_read_is_said_never_read_as_empty(
        self, monkeypatch: pytest.MonkeyPatch, consulted: list[dict[str, Any]]
    ) -> None:
        async def broken(user_id: UUID, **kwargs: Any) -> list[Exchange]:
            raise RuntimeError("store down")

        monkeypatch.setattr(conversation_opening, "read_recent_exchanges", broken)

        assert (
            await read_opening_exchanges(uuid4(), surface="interest", limit=6, max_chars=300)
            is None
        )
        assert [(list(row["opened"]), list(row["failed"])) for row in consulted] == [
            (["recent_exchanges"], ["recent_exchanges"])
        ]

    async def test_a_notification_with_nothing_to_open_from_reads_nothing(self) -> None:
        assert await no_conversation() == ()

    @pytest.mark.parametrize("surface", ["interest", "heartbeat"])
    def test_every_surface_that_opens_from_the_conversation_declares_the_read(
        self, surface: str
    ) -> None:
        """An undeclared section records NOTHING, silently: the read would vanish."""
        assert CONSULTATION_SURFACES[surface].domains["recent_exchanges"] == "automation"


class TestHowAModelReadsTheConversation:
    """One line an exchange, stamped in the person's zone (ADR-381), whoever writes from it."""

    def test_each_exchange_reads_with_when_it_was_written_in_the_persons_zone(self) -> None:
        """The one stamp of ADR-381: 18:10 UTC on the 8th is 07:10 on the 9th in Auckland."""
        written = datetime(2026, 12, 8, 18, 10, tzinfo=UTC)
        exchanges = (
            Exchange(written_at=written, role="user", text="Table for two?"),
            Exchange(written_at=written + timedelta(minutes=1), role="assistant", text="Booked."),
            Exchange(written_at=None, role="system", text="A row the person never wrote."),
        )

        assert render_exchanges(exchanges, ZoneInfo("Pacific/Auckland")) == (
            "[Wed 09 Dec 2026, 07:10] The person: Table for two?\n"
            "[Wed 09 Dec 2026, 07:11] You: Booked."
        )

    def test_an_exchange_without_its_instant_keeps_its_words(self) -> None:
        exchange = Exchange(written_at=None, role="user", text="Hello")

        assert render_exchanges((exchange,), UTC) == "The person: Hello"

    def test_an_empty_conversation_is_said_and_an_unreadable_one_is_never_read_as_empty(
        self,
    ) -> None:
        assert render_exchanges((), UTC) == "(no exchange yet)"
        unreadable = render_exchanges(None, UTC)
        assert unreadable != "(no exchange yet)" and "could not be read" in unreadable

    @pytest.mark.parametrize(
        ("stored", "read"),
        [
            (
                "<div class='lia-response'><p>Booked for <b>Friday</b>.</p></div>",
                "Booked for **Friday**.",
            ),
            ("Plain words, *kept* as they are.", "Plain words, *kept* as they are."),
        ],
        ids=["an_html_answer_reads_as_markdown", "markdown_and_prose_are_untouched"],
    )
    def test_a_stored_message_reads_as_its_words(self, stored: str, read: str) -> None:
        assert readable_text(stored).strip() == read
