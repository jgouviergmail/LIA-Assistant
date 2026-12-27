"""The last visible exchanges of the person's discussion, as words (ADR-407).

One door for the out-of-turn writers that speak into the discussion — the owner call
and Live direct (their context section), the interest and heartbeat notifications (their
opening, through ``shared/conversation_opening``). It reads through the repository,
visible rows only, in the discussion the person is in.
"""

from __future__ import annotations

from datetime import UTC, datetime
from types import SimpleNamespace
from typing import Any
from uuid import UUID, uuid4

import pytest

import src.domains.conversations.repository as conversation_repository
import src.infrastructure.cache.conversation_cache as conversation_cache
import src.infrastructure.database.session as database_session
from src.domains.conversations.recent_exchanges import Exchange, read_recent_exchanges

pytestmark = pytest.mark.unit

TUESDAY = datetime(2026, 11, 10, 0, 12, tzinfo=UTC)
MAIN = uuid4()


@pytest.fixture
def archive(monkeypatch: pytest.MonkeyPatch) -> dict[str, Any]:
    """The repository at its seam, the Main's cache and the session; what was asked."""
    seen: dict[str, Any] = {"rows": [], "asked": [], "main": MAIN}

    async def main_of(user_id: UUID) -> str | None:
        seen["main_asked"] = user_id
        return str(seen["main"]) if seen["main"] is not None else None

    class Repository:
        def __init__(self, db: object) -> None:
            self.db = db

        async def get_messages_for_conversation(
            self, conversation_id: UUID, **kwargs: Any
        ) -> list[Any]:
            seen["asked"].append({"conversation_id": conversation_id, **kwargs})
            return list(seen["rows"])

    class Session:
        async def __aenter__(self) -> object:
            return object()

        async def __aexit__(self, *exc: object) -> bool:
            return False

    monkeypatch.setattr(conversation_cache, "get_conversation_id_cached", main_of)
    monkeypatch.setattr(conversation_repository, "ConversationRepository", Repository)
    monkeypatch.setattr(database_session, "get_db_context", lambda: Session())
    return seen


def _row(role: str, content: str, at: datetime | None = TUESDAY) -> SimpleNamespace:
    return SimpleNamespace(role=role, content=content, created_at=at)


async def test_the_last_visible_rows_are_read_oldest_first_as_words(
    archive: dict[str, Any],
) -> None:
    archive["rows"] = [  # the repository answers newest first
        _row("assistant", "<b>Dentist</b>   at ten"),
        _row("user", "  what's   next  "),
        _row("assistant", "   "),
    ]

    exchanges = await read_recent_exchanges(
        uuid4(),
        flatten=lambda text: text.replace("<b>", "").replace("</b>", ""),
        limit=6,
        max_chars=240,
    )

    assert exchanges == [
        Exchange(written_at=TUESDAY, role="user", text="what's next"),
        Exchange(written_at=TUESDAY, role="assistant", text="Dentist at ten"),
    ]
    [asked] = archive["asked"]
    # What the instance tells its administrators is not where their conversation stands:
    # left out by the read itself, so notices never use up the limit.
    assert asked == {
        "conversation_id": MAIN,
        "limit": 6,
        "order_desc": True,
        "administration_notices": False,
    }
    # A run's hidden rows are not the person's exchange: the repository's default.
    assert asked.get("include_hidden", False) is False


async def test_each_exchange_is_cut_to_its_size(archive: dict[str, Any]) -> None:
    archive["rows"] = [_row("user", "word " * 100)]

    [exchange] = await read_recent_exchanges(
        uuid4(), flatten=lambda text: text, limit=6, max_chars=12
    )

    assert exchange.text == "word word wo"


async def test_a_row_without_its_instant_keeps_its_words(archive: dict[str, Any]) -> None:
    archive["rows"] = [_row("user", "Hello", at=None)]

    [exchange] = await read_recent_exchanges(
        uuid4(), flatten=lambda text: text, limit=6, max_chars=240
    )

    assert exchange == Exchange(written_at=None, role="user", text="Hello")


async def test_the_discussion_is_the_persons_main_unless_the_caller_names_one(
    archive: dict[str, Any],
) -> None:
    user, named = uuid4(), uuid4()

    await read_recent_exchanges(user, flatten=lambda text: text, limit=6, max_chars=240)
    await read_recent_exchanges(
        user, flatten=lambda text: text, limit=6, max_chars=240, conversation_id=named
    )

    assert archive["main_asked"] == user
    assert [asked["conversation_id"] for asked in archive["asked"]] == [MAIN, named]


async def test_a_person_with_no_discussion_has_no_exchange(archive: dict[str, Any]) -> None:
    archive["main"] = None

    exchanges = await read_recent_exchanges(
        uuid4(), flatten=lambda text: text, limit=6, max_chars=240
    )

    assert exchanges == [] and archive["asked"] == []
