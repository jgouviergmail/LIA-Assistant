"""The chat's mail tool tells which messages the person wrote (ADR-412).

A search reads both sides of a mailbox (Gmail's covers the Sent folder, ``in:anywhere``
reads every folder): a model reading « From: X » guessed X had written to the person.
Every message the person wrote — sent, or a copy of their own filed elsewhere — now says
so, in the words every model-facing serializer prints, read from the turn's identity.
"""

from __future__ import annotations

from typing import Any
from unittest.mock import AsyncMock
from uuid import uuid4

import pytest

from src.core.mail_authorship import MAIL_AUTHORSHIP_KEY
from src.domains.agents.display.llm_serializer import payload_to_text
from src.domains.agents.telephony.voice_projection import compact_items
from src.domains.agents.tools.emails_tools import GetEmailsTool
from src.domains.agents.tools.react_tool_wrapper import compose_tool_message, extract_data_block
from tests.helpers.owner_identity import FICTIONAL_OWNER
from tests.helpers.runtime_context import make_tool_runtime

pytestmark = [pytest.mark.unit]

_WRITTEN = "Written by: the account owner, who sent it"


def _message(message_id: str, sender: str, labels: list[str]) -> dict[str, Any]:
    return {
        "id": message_id,
        "threadId": f"t-{message_id}",
        "labelIds": labels,
        "from": sender,
        "to": "Sam <sam@example.net>",
        "subject": f"Subject {message_id}",
        "snippet": f"words of {message_id}",
        "internalDate": "1794211920000",
        "body": f"Body of {message_id}",
        "attachments": [],
        "_provider": "google",
    }


@pytest.fixture
def tool() -> GetEmailsTool:
    instance = GetEmailsTool()
    instance.runtime = make_tool_runtime(owner_identity=FICTIONAL_OWNER)
    return instance


@pytest.fixture
def client() -> AsyncMock:
    client = AsyncMock()
    client.SEARCH_HITS_ARE_WHOLE = True
    client.search_emails = AsyncMock(
        return_value={
            "messages": [
                _message("sent", "Robin <robin@example.test>", ["SENT"]),
                _message("copy", "Robin <ROBIN.WORK@example.test>", ["INBOX"]),
                _message("received", "Sam <sam@example.net>", ["INBOX"]),
            ]
        }
    )
    client.list_labels = AsyncMock(return_value={})
    client.conversations_of = AsyncMock(return_value={})
    return client


async def test_every_message_the_person_wrote_says_so(
    tool: GetEmailsTool, client: AsyncMock
) -> None:
    result = await tool.execute_api_call(client, uuid4(), query="in:anywhere", user_timezone="UTC")

    assert {email["id"]: email.get(MAIL_AUTHORSHIP_KEY) for email in result["emails"]} == {
        "sent": "sent_by_owner",
        "copy": "sent_by_owner",
        "received": None,
    }


async def test_the_loop_the_pipeline_and_a_voice_all_read_it_in_words(
    tool: GetEmailsTool, client: AsyncMock
) -> None:
    result = await tool.execute_api_call(client, uuid4(), query="in:anywhere", user_timezone="UTC")
    output = tool.format_registry_response(result)

    rendered = compose_tool_message(output, tool_name="probe")
    copy = next(
        item.payload for item in output.registry_updates.values() if item.payload["id"] == "copy"
    )
    block = extract_data_block(output, 2_000, reshape=compact_items)

    assert "the account owner, who sent it" in rendered
    assert _WRITTEN in payload_to_text(copy)
    assert block is not None and "the account owner, who sent it" in block.text


async def test_outside_a_run_only_the_mailbox_speaks(client: AsyncMock) -> None:
    """No turn, no identity: a copy of one's own mail is not recognised, the Sent label is."""
    result = await GetEmailsTool().execute_api_call(
        client, uuid4(), query="in:anywhere", user_timezone="UTC"
    )

    assert {email["id"]: email.get(MAIL_AUTHORSHIP_KEY) for email in result["emails"]} == {
        "sent": "sent_by_owner",
        "copy": None,
        "received": None,
    }
