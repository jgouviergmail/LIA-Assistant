"""The chat's mail tool never reads back what LIA exchanged with the person by e-mail.

LIA's e-mails land in the mailbox this tool reads (spec 2026-12-23, § 10): its answer, its
question, its notification, and — in the Sent folder — what the person wrote to LIA's
mailbox. Listed, LIA would offer to answer its own e-mail. Nothing in the person's mailbox
proves who sent a message whose sender is LIA's address, so the tool sets it aside and
never names it « from LIA »: the page says how many it left out (ADR-185), by search and by
ids alike.

What is set aside takes nobody's place: « my last 3 e-mails » answers three, whatever LIA
sent meanwhile (2026-12-25: it answered one, and said there was no other). A search that
stopped before the number asked says so in words: the pipeline's answer reads the page and
nothing that explains its fields.
"""

from __future__ import annotations

from typing import Any
from unittest.mock import AsyncMock, patch
from uuid import uuid4

import pytest

from src.core.field_names import FIELD_SEARCH_TRUNCATED, FIELD_SET_ASIDE_ON_PAGE
from src.domains.agents.tools.emails_tools import GetEmailsTool
from src.domains.shared.sms_command_mail import mint_code
from tests.helpers.lia_own_mail import LIA_MAILBOX, install_lia_addresses
from tests.helpers.mail_providers import (
    BEYOND_ANY_READING,
    PROVIDERS,
    Mail,
    open_mailbox,
    subjects,
)

pytestmark = [pytest.mark.unit]

_ME = "Jeanne <jeanne@example.org>"


def _message(
    identifier: str, *, subject: str, sender: str, to: str, labels: tuple[str, ...] = ("INBOX",)
) -> dict[str, Any]:
    return {
        "id": identifier,
        "threadId": f"t-{identifier}",
        "labelIds": list(labels),
        "snippet": "",
        "subject": subject,
        "from": sender,
        "to": to,
        "internalDate": "1789493085929",
        "body": "",
        "attachments": [],
        "_provider": "google",
    }


_ANSWER = _message("answer", subject="Re: Rappel", sender=f"LIA <{LIA_MAILBOX}>", to=_ME)
_REQUEST = _message("request", subject="Rappel", sender=_ME, to=LIA_MAILBOX, labels=("SENT",))
_SHARED = _message(
    "shared",
    subject="Devis",
    sender=_ME,
    to=f"{LIA_MAILBOX}, Paul <paul@example.org>",
    labels=("SENT",),
)
_COMMAND = _message("cmd", subject=mint_code(), sender=_ME, to="jeanne@example.org")
_MAIL = _message("m1", subject="Lunch?", sender="Paul <paul@example.org>", to=_ME)
_PAGE = [_ANSWER, _REQUEST, _SHARED, _COMMAND, _MAIL]


@pytest.fixture
def client() -> AsyncMock:
    client = AsyncMock()
    client.SEARCH_HITS_ARE_WHOLE = True
    client.search_emails = AsyncMock(
        return_value={"messages": list(_PAGE), "resultSizeEstimate": len(_PAGE)}
    )
    client.list_labels = AsyncMock(return_value={})
    client.conversations_of = AsyncMock(return_value={})
    return client


async def test_a_search_leaves_lia_s_traffic_out_and_says_how_many(
    client: AsyncMock, monkeypatch: pytest.MonkeyPatch
) -> None:
    asked = install_lia_addresses(monkeypatch, LIA_MAILBOX)
    owner = uuid4()
    tool = GetEmailsTool()

    result = await tool.execute_api_call(client, owner, query="newer_than:1d", detail="metadata")

    # What also reached Paul is mail the person sent him: it stays.
    assert [email["id"] for email in result["emails"]] == ["shared", "m1"]
    data = tool.format_registry_response(result).structured_data
    # LIA's answer, the request it answers and LIA's SMS command: one count for the page.
    assert data[FIELD_SET_ASIDE_ON_PAGE] == 3
    assert "Re: Rappel" not in str(data)
    # Nothing set aside is a read that failed.
    assert not result["failed_read_count"]
    # One tool call, one read of whose mailbox LIA's is.
    assert asked == [owner]


async def test_a_read_by_ids_or_by_conversation_leaves_it_out_too(
    client: AsyncMock, monkeypatch: pytest.MonkeyPatch
) -> None:
    asked = install_lia_addresses(monkeypatch, LIA_MAILBOX)
    owner = uuid4()
    tool = GetEmailsTool()

    with patch.object(tool, "_fetch_full_details", AsyncMock(return_value=list(_PAGE))):
        result = await tool.execute_api_call(
            client, owner, message_ids=[message["id"] for message in _PAGE], detail="metadata"
        )

    assert [email["id"] for email in result["emails"]] == ["shared", "m1"]
    assert result[FIELD_SET_ASIDE_ON_PAGE] == 3
    assert not result["failed_read_count"]
    assert asked == [owner]


async def test_a_message_that_does_not_match_is_not_told_as_lia_s(
    client: AsyncMock, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Graph checks on its page what its search cannot carry: none of that was left out."""
    install_lia_addresses(monkeypatch, LIA_MAILBOX)
    client.search_emails = AsyncMock(
        return_value={"messages": [_ANSWER, _MAIL], FIELD_SET_ASIDE_ON_PAGE: 4}
    )

    result = await GetEmailsTool().execute_api_call(
        client, uuid4(), query="in:inbox", detail="metadata"
    )

    assert result[FIELD_SET_ASIDE_ON_PAGE] == 1


_FROM_LIA = Mail("Re: Rappel", sender=f"LIA <{LIA_MAILBOX}>")


@pytest.mark.parametrize("provider", PROVIDERS)
class TestTheNumberAskedOnEveryProvider:
    """The turn of 2026-12-25: LIA's e-mails came last, and one message was answered."""

    async def test_my_last_three_emails_are_three(
        self, provider: str, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        install_lia_addresses(monkeypatch, LIA_MAILBOX)
        mails = [Mail("a"), _FROM_LIA, _FROM_LIA, Mail("b"), Mail("c"), Mail("d")]
        client, _server = open_mailbox(provider, mails, monkeypatch)
        tool = GetEmailsTool()
        asked = {"query": "in:inbox", "max_results": 3, "detail": "metadata", "use_cache": False}

        result = await tool.execute_api_call(client, uuid4(), **asked)

        assert subjects(result["emails"]) == ["a", "b", "c"]
        output = tool.format_registry_response(result)
        assert output.structured_data[FIELD_SET_ASIDE_ON_PAGE] == 2
        assert FIELD_SEARCH_TRUNCATED not in output.structured_data
        assert "failed_read_count" not in output.metadata
        # The next page starts after the last message shown: none is lost, none repeated.
        after = await tool.execute_api_call(
            client, uuid4(), **asked, page_token=result["next_page_token"]
        )
        assert subjects(after["emails"]) == ["d"]

    async def test_a_search_that_stopped_short_never_reads_as_the_end_of_the_mailbox(
        self, provider: str, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        install_lia_addresses(monkeypatch, LIA_MAILBOX)
        client, _server = open_mailbox(
            provider,
            [Mail("a"), *[_FROM_LIA] * BEYOND_ANY_READING, Mail("b")],
            monkeypatch,
        )
        tool = GetEmailsTool()

        result = await tool.execute_api_call(
            client, uuid4(), query="in:inbox", max_results=3, detail="metadata", use_cache=False
        )

        output = tool.format_registry_response(result)
        assert subjects(result["emails"]) == ["a"]
        assert output.structured_data[FIELD_SEARCH_TRUNCATED] is True
        assert "more matching e-mails may exist" in output.message


async def test_what_was_left_out_is_said_in_words(
    client: AsyncMock, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The model that answers a pipeline turn reads no legend: a bare count is no fact."""
    install_lia_addresses(monkeypatch, LIA_MAILBOX)
    tool = GetEmailsTool()

    by_search = await tool.execute_api_call(client, uuid4(), query="in:inbox", detail="metadata")
    with patch.object(tool, "_fetch_full_details", AsyncMock(return_value=[_ANSWER, _MAIL])):
        by_ids = await tool.execute_api_call(
            client, uuid4(), message_ids=["answer", "m1"], detail="metadata"
        )

    assert "3 e-mail(s) LIA exchanged" in tool.format_registry_response(by_search).message
    assert "1 e-mail(s) LIA exchanged" in tool.format_registry_response(by_ids).message


async def test_a_mailbox_lia_never_wrote_to_is_told_nothing_of_it(
    client: AsyncMock, monkeypatch: pytest.MonkeyPatch
) -> None:
    install_lia_addresses(monkeypatch, LIA_MAILBOX)
    client.search_emails = AsyncMock(return_value={"messages": [_MAIL]})
    tool = GetEmailsTool()

    output = tool.format_registry_response(
        await tool.execute_api_call(client, uuid4(), query="in:inbox", detail="metadata")
    )

    assert "LIA" not in output.message
    assert FIELD_SET_ASIDE_ON_PAGE not in output.structured_data


async def test_an_account_with_no_mailbox_for_lia_is_shown_every_message_but_the_commands(
    client: AsyncMock, monkeypatch: pytest.MonkeyPatch
) -> None:
    install_lia_addresses(monkeypatch)
    tool = GetEmailsTool()

    result = await tool.execute_api_call(client, uuid4(), query="in:inbox", detail="metadata")

    assert [email["id"] for email in result["emails"]] == ["answer", "request", "shared", "m1"]
    assert result[FIELD_SET_ASIDE_ON_PAGE] == 1
