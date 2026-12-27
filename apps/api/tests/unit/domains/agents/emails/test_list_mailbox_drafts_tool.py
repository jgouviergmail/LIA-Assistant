"""``list_mailbox_drafts_tool`` shows the person's drafts (ADR-344).

- the drafts are read through the active mailbox's own draft listing, whole,
  and each item carries its ``mailbox_draft_id`` under the domain's ``emails``
  key — never a top-level ``draft`` key, which outcome evidence reads as
  « awaiting confirmation »;
- the model reads the person's OWN words; the history a reply quotes stays in
  the mailbox (the card and the model would read it twice otherwise);
- the number asked is the one the catalogue publishes, clamped, never failed, and it is
  the number answered: a page the provider checked after its search is read past;
- the provider's total is published as it is stated, with the next page token.
"""

from __future__ import annotations

from typing import Any
from unittest.mock import AsyncMock
from uuid import uuid4

import pytest

from src.core.config import settings
from src.core.field_names import (
    FIELD_MAILBOX_DRAFT_HTML,
    FIELD_MAILBOX_DRAFT_ID,
    FIELD_SEARCH_TRUNCATED,
)
from src.domains.agents.context.schemas import ContextSaveMode
from src.domains.agents.tools.mailbox_drafts_tools import ListMailboxDraftsTool
from src.domains.connectors.clients.mail_folders import PAGE_TOKEN_REFUSED
from tests.helpers.mail_providers import Mail, open_mailbox, subjects

pytestmark = [pytest.mark.unit]

REPLY_BODY = (
    "Thanks Paul, the figures are attached and the budget holds.\n\n"
    "On Mon, 12 Oct 2026 10:00, Paul Durand <paul@example.com> wrote:\n"
    "> Can you send the figures?"
)


def _draft(index: int, body: str = "Short note.") -> dict[str, Any]:
    return {
        "id": f"m{index}",
        "threadId": f"t{index}",
        FIELD_MAILBOX_DRAFT_ID: f"r-{index}",
        FIELD_MAILBOX_DRAFT_HTML: "<p>Editable in the native composer.</p>",
        "labelIds": ["DRAFT"],
        "subject": f"Subject {index}",
        "from": "me@example.com",
        "to": "Paul Durand <paul@example.com>",
        "snippet": body[:40],
        "body": body,
        "attachments": [],
        "internalDate": str(1_789_493_085_929 - index * 1000),
        "_provider": "google",
    }


@pytest.fixture
def client() -> AsyncMock:
    client = AsyncMock()
    client.list_drafts = AsyncMock(
        return_value={
            "messages": [_draft(1, REPLY_BODY), _draft(2)],
            "resultSizeEstimate": 2,
            "next_page_token": None,
        }
    )
    client.list_labels = AsyncMock(return_value={})
    return client


@pytest.fixture
def tool() -> ListMailboxDraftsTool:
    return ListMailboxDraftsTool()


async def test_the_drafts_are_read_whole_through_the_mailbox_listing(
    tool: ListMailboxDraftsTool, client: AsyncMock
) -> None:
    await tool.execute_api_call(client, uuid4(), query="to:paul", max_results=5, page_token="p")

    client.list_drafts.assert_awaited_once_with(
        query="to:paul", max_results=5, page_token="p", headers_only=False
    )


async def test_each_item_carries_its_handle_under_the_emails_key(
    tool: ListMailboxDraftsTool, client: AsyncMock
) -> None:
    client.list_drafts.return_value["next_page_token"] = "tok-2"

    result = await tool.execute_api_call(client, uuid4(), max_results=2)
    output = tool.format_registry_response(result)

    data = output.structured_data
    assert [item[FIELD_MAILBOX_DRAFT_ID] for item in data["emails"]] == ["r-1", "r-2"]
    assert not {"draft", "drafts", "draft_id"} & set(data)
    assert data["result_size_estimate"] == 2
    assert data["next_page_token"] == "tok-2"
    assert len(output.registry_updates) == 2


async def test_the_model_reads_the_persons_own_words(
    tool: ListMailboxDraftsTool, client: AsyncMock
) -> None:
    result = await tool.execute_api_call(client, uuid4())

    first = result["emails"][0]
    assert first["body"] == "Thanks Paul, the figures are attached and the budget holds."
    assert FIELD_MAILBOX_DRAFT_HTML not in first
    assert first["quotes_history"] is True
    assert result["emails"][1]["quotes_history"] is False


@pytest.mark.parametrize(
    ("asked", "sent"),
    [
        (None, settings.emails_tool_default_limit),
        (0, settings.emails_tool_default_limit),
        (settings.emails_tool_default_max_results + 50, settings.emails_tool_default_max_results),
    ],
)
async def test_the_page_size_is_the_published_one(
    tool: ListMailboxDraftsTool, client: AsyncMock, asked: int | None, sent: int
) -> None:
    await tool.execute_api_call(client, uuid4(), max_results=asked)

    assert client.list_drafts.await_args.kwargs["max_results"] == sent


async def test_an_empty_drafts_folder_is_an_answer(
    tool: ListMailboxDraftsTool, client: AsyncMock
) -> None:
    client.list_drafts.return_value = {"messages": [], "resultSizeEstimate": 0}

    output = tool.format_registry_response(await tool.execute_api_call(client, uuid4()))

    assert output.success is True
    assert output.structured_data["emails"] == []


async def test_a_listing_replaces_the_list_in_context(
    tool: ListMailboxDraftsTool, client: AsyncMock
) -> None:
    output = tool.format_registry_response(await tool.execute_api_call(client, uuid4()))

    assert output.context_save_mode is ContextSaveMode.LIST


#: The last save of a draft inside the range the person names, and of one outside it.
_IN_RANGE, _TOO_RECENT = "2026-09-12T08:00:00Z", "2026-10-20T08:00:00Z"


def _saved(drafts: str) -> list[Mail]:
    """One draft per letter, the newest first: an « x » was saved after the date asked."""
    return [
        Mail(letter, to="paul@example.com", saved=_TOO_RECENT if letter == "x" else _IN_RANGE)
        for letter in drafts
    ]


class TestAMailboxThatChecksItsPage:
    """« My last 3 drafts to Paul from before October »: Microsoft Graph searches a recipient
    or a date, never both. The date is checked on the page, which came back thin and was
    answered as the whole."""

    async def _listed(self, drafts: str, count: int, monkeypatch: pytest.MonkeyPatch) -> Any:
        client, _server = open_mailbox("microsoft", _saved(drafts), monkeypatch)
        tool = ListMailboxDraftsTool()
        result = await tool.execute_api_call(
            client, uuid4(), query="to:paul before:2026/10/01", max_results=count
        )
        return tool.format_registry_response(result)

    async def test_the_number_asked_is_the_number_answered(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        output = await self._listed("xaxxbxcd", 3, monkeypatch)

        assert subjects(output.structured_data["emails"]) == ["a", "b", "c"]
        assert FIELD_SEARCH_TRUNCATED not in output.structured_data

    async def test_a_search_stopped_short_says_so_in_words(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        output = await self._listed("a" + "x" * 200 + "b", 3, monkeypatch)

        assert subjects(output.structured_data["emails"]) == ["a"]
        assert output.structured_data[FIELD_SEARCH_TRUNCATED] is True
        assert "stopped before the number asked" in output.message

    @pytest.mark.parametrize(
        ("asked", "said"),
        [
            ({"query": "before:yesterday"}, "YYYY/MM/DD"),
            ({"page_token": "done=0123;"}, PAGE_TOKEN_REFUSED),
            ({"page_token": "https://evil.example.com/v1.0/me"}, PAGE_TOKEN_REFUSED),
        ],
        ids=["a date", "a mark copied short", "another host"],
    )
    async def test_what_the_mailbox_cannot_read_is_refused_by_name(
        self, asked: dict[str, str], said: str, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """The model corrects a call it is told of, never an « internal error »."""
        client, server = open_mailbox("microsoft", _saved("ab"), monkeypatch)

        result = await ListMailboxDraftsTool().execute_api_call(client, uuid4(), **asked)

        assert result["error_code"] == "INVALID_PARAM_VALUE"
        assert said in result["message"]
        assert server.listings == 0
