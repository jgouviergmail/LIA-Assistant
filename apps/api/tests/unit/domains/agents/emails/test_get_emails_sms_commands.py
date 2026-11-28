"""The chat's mail tool never reads LIA's own SMS command e-mails (spec 2026-11-18, § 5.5).

A command e-mail's subject is the account's sending code: listed, it would reach the model.
The page leaves it out and says how many it set aside (ADR-185), by search, by ids and in a
conversation alike.
"""

from __future__ import annotations

from typing import Any
from unittest.mock import AsyncMock, patch
from uuid import uuid4

import pytest

from src.core.field_names import FIELD_SET_ASIDE_ON_PAGE
from src.domains.agents.tools.emails_tools import GetEmailsTool
from src.domains.shared.sms_command_mail import mint_code

pytestmark = [pytest.mark.unit]

_ME = "Jeanne <jeanne@example.org>"


def _message(identifier: str, *, subject: str, sender: str, to: str) -> dict[str, Any]:
    return {
        "id": identifier,
        "threadId": f"t-{identifier}",
        "labelIds": ["INBOX"],
        "snippet": "",
        "subject": subject,
        "from": sender,
        "to": to,
        "internalDate": "1789493085929",
        "body": "",
        "attachments": [],
        "_provider": "google",
    }


_COMMAND = _message("cmd", subject=mint_code(), sender=_ME, to="jeanne@example.org")
_MAIL = _message("m1", subject="Lunch?", sender="Paul <paul@example.org>", to=_ME)


@pytest.fixture
def client() -> AsyncMock:
    client = AsyncMock()
    client.SEARCH_HITS_ARE_WHOLE = True
    client.search_emails = AsyncMock(
        return_value={"messages": [_COMMAND, _MAIL], "resultSizeEstimate": 2}
    )
    client.list_labels = AsyncMock(return_value={})
    client.conversations_of = AsyncMock(return_value={})
    return client


async def test_a_search_leaves_a_command_email_out_and_says_so(client: AsyncMock) -> None:
    tool = GetEmailsTool()
    result = await tool.execute_api_call(client, uuid4(), query="in:inbox", detail="metadata")

    assert [email["id"] for email in result["emails"]] == ["m1"]
    data = tool.format_registry_response(result).structured_data
    assert data[FIELD_SET_ASIDE_ON_PAGE] == 1
    assert _COMMAND["subject"] not in str(data)


async def test_a_read_by_ids_or_by_conversation_leaves_it_out_too(client: AsyncMock) -> None:
    tool = GetEmailsTool()
    with patch.object(tool, "_fetch_full_details", AsyncMock(return_value=[_COMMAND, _MAIL])):
        result = await tool.execute_api_call(
            client, uuid4(), message_ids=["cmd", "m1"], detail="metadata"
        )

    assert [email["id"] for email in result["emails"]] == ["m1"]
    assert result[FIELD_SET_ASIDE_ON_PAGE] == 1
    assert not result["failed_read_count"]
