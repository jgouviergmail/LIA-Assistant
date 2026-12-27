"""The one Gmail history reader: every page, and never a resume past what was read.

Gmail puts the MAILBOX's current history id on every page of ``history.list``.
Kept from a page that has a next one, it skips the pages never read; the
heartbeat's delta did, and lost every new message past its first page
(ADR-185 amendment 2026-11-15).
"""

from __future__ import annotations

from typing import Any
from unittest.mock import AsyncMock

import pytest

from src.core.constants import GMAIL_HISTORY_PAGE_SIZE
from src.domains.connectors.clients.gmail_history import HistoryRead, read_history

pytestmark = pytest.mark.unit


def _page(
    records: list[dict[str, Any]], *, token: str | None = None, mailbox: str = "900"
) -> dict[str, Any]:
    page: dict[str, Any] = {"history": records, "historyId": mailbox}
    if token:
        page["nextPageToken"] = token
    return page


def _added(record_id: str, *message_ids: str) -> dict[str, Any]:
    return {
        "id": record_id,
        "messagesAdded": [{"message": {"id": message_id}} for message_id in message_ids],
    }


class TestReadHistory:
    async def test_a_whole_read_resumes_from_the_mailbox_id(self) -> None:
        client = AsyncMock()
        client.get_history = AsyncMock(
            side_effect=[
                _page([_added("410", "m1")], token="next"),
                _page([_added("899", "m2")]),
            ]
        )
        read = await read_history(client, "400", pages_max=5)

        assert read.complete is True
        assert read.resume_from == "900"
        assert read.added_message_ids() == ["m1", "m2"]
        assert [call.kwargs["page_token"] for call in client.get_history.await_args_list] == [
            None,
            "next",
        ]

    async def test_a_cut_read_resumes_after_its_last_record_never_from_the_mailbox(self) -> None:
        client = AsyncMock()
        client.get_history = AsyncMock(return_value=_page([_added("410", "m1")], token="more"))
        read = await read_history(client, "400", pages_max=1)

        assert read.complete is False
        assert read.history_id is None
        assert read.resume_from == "410"

    async def test_a_cut_read_with_no_record_keeps_the_anchor(self) -> None:
        client = AsyncMock()
        client.get_history = AsyncMock(return_value=_page([], token="more"))
        read = await read_history(client, "400", pages_max=1)

        assert read.resume_from is None

    async def test_pages_are_gmail_sized_never_the_agents_ceiling(self) -> None:
        client = AsyncMock()
        client.get_history = AsyncMock(return_value=_page([]))
        await read_history(
            client, "400", pages_max=3, history_types=("labelAdded",), label_id="Label_7"
        )

        kwargs = client.get_history.await_args.kwargs
        assert kwargs["max_results"] == GMAIL_HISTORY_PAGE_SIZE
        assert kwargs["history_types"] == ("labelAdded",)
        assert kwargs["label_id"] == "Label_7"
        assert kwargs["start_history_id"] == "400"


def _labelled(record_id: str, message_id: str, labels: list[str]) -> dict[str, Any]:
    return {
        "id": record_id,
        "messagesAdded": [{"message": {"id": message_id, "labelIds": labels}}],
    }


class TestAddedMessageIds:
    def test_deduplicated_in_chronological_order(self) -> None:
        read = HistoryRead(records=[_added("1", "m1", "m2"), _added("2", "m1"), {"id": "3"}])
        assert read.added_message_ids() == ["m1", "m2"]

    async def test_only_what_carries_the_label_the_read_was_asked_for(self) -> None:
        """Asked for the inbox, Gmail lists every message added to one of its threads,
        under the label it does carry: a reply SENT there (measured 2026-12-24), and each
        save of a DRAFT, whose message the next save deletes (measured 2026-12-26: 65 of
        250 ids answered 404, all of them drafts)."""
        client = AsyncMock()
        client.get_history = AsyncMock(
            return_value=_page(
                [
                    _labelled("1", "arrived", ["UNREAD", "INBOX"]),
                    _labelled("2", "sent", ["SENT"]),
                    _labelled("3", "draft", ["DRAFT"]),
                    _labelled("4", "to oneself", ["UNREAD", "SENT", "INBOX"]),
                    _added("5", "unstated"),
                ]
            )
        )

        read = await read_history(client, "400", pages_max=1)

        # A record that states no label is kept: a message is never dropped on a silence.
        assert read.added_message_ids() == ["arrived", "to oneself", "unstated"]
        # What is left out was read all the same: the next read starts after it.
        assert read.resume_from == "900"

    async def test_a_read_of_another_label_keeps_what_carries_that_one(self) -> None:
        client = AsyncMock()
        client.get_history = AsyncMock(
            return_value=_page(
                [_labelled("1", "filed", ["Label_7"]), _labelled("2", "inbox", ["INBOX"])]
            )
        )

        read = await read_history(client, "400", pages_max=1, label_id="Label_7")

        assert read.added_message_ids() == ["filed"]


class TestReceivedMessageIds:
    """What reached the mailbox, wherever it was put since: a mail watch reads this."""

    async def test_mail_put_away_is_named_and_what_nobody_received_is_not(self) -> None:
        client = AsyncMock()
        client.get_history = AsyncMock(
            return_value=_page(
                [
                    _labelled("1", "arrived", ["UNREAD", "INBOX"]),
                    _labelled("2", "archived", ["UNREAD"]),
                    _labelled("3", "filed", ["UNREAD", "Label_7"]),
                    _labelled("4", "trashed", ["UNREAD", "TRASH"]),
                    _labelled("5", "no label left", []),
                    _labelled("6", "sent", ["SENT"]),
                    _labelled("7", "draft", ["DRAFT"]),
                    _labelled("8", "draft put in the trash", ["DRAFT", "TRASH"]),
                    _labelled("9", "to oneself", ["UNREAD", "SENT", "INBOX"]),
                    _added("10", "unstated", "arrived"),
                ]
            )
        )

        read = await read_history(client, "400", pages_max=1)

        assert read.received_message_ids() == [
            "arrived",
            "archived",
            "filed",
            "trashed",
            "no label left",
            "to oneself",
            "unstated",
        ]
