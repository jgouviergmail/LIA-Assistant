"""A message Outlook lists from its Sent folder says the person sent it (ADR-412).

Gmail labels the person's sent mail ``SENT`` natively; a Graph listing carries no such
word. When a search is routed to the Sent folder, every hit is one the person sent: the
client says so, with no request of its own — ``core/mail_authorship`` then reads it as
every provider's.
"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from typing import Any
from unittest.mock import AsyncMock, MagicMock, patch
from uuid import uuid4

import pytest

from src.core.mail_vocabulary import SENT_LABEL, labels_of
from src.domains.connectors.clients.microsoft_outlook_client import MicrosoftOutlookClient
from src.domains.connectors.schemas import ConnectorCredentials

pytestmark = pytest.mark.unit

_GRAPH_MESSAGE: dict[str, Any] = {
    "id": "m1",
    "subject": "Landing page",
    "from": {"emailAddress": {"address": "robin@example.test", "name": "Robin"}},
    "toRecipients": [{"emailAddress": {"address": "sam@example.net", "name": "Sam"}}],
    "receivedDateTime": "2026-12-08T10:00:00Z",
    "isRead": True,
    "body": {"content": "Here it is.", "contentType": "text"},
    "parentFolderId": "folder-id",
}


def _outlook() -> MicrosoftOutlookClient:
    credentials = ConnectorCredentials(
        access_token="token",
        refresh_token="refresh",
        expires_at=datetime.now(UTC) + timedelta(hours=1),
    )
    return MicrosoftOutlookClient(uuid4(), credentials, MagicMock())


async def _labels(query: str) -> tuple[str, ...]:
    client = _outlook()
    listing = AsyncMock(return_value={"value": [dict(_GRAPH_MESSAGE)]})
    with patch.object(client, "_make_request", listing):
        page = await client.search_emails(query)
    return labels_of(page["messages"][0])


@pytest.mark.parametrize("query", ["in:sent", "in:sent after:2026/12/01", "label:sentitems"])
async def test_a_search_of_the_sent_folder_says_each_hit_was_sent(query: str) -> None:
    assert SENT_LABEL in await _labels(query)


@pytest.mark.parametrize("query", ["after:2026/12/01", "in:inbox", "in:drafts"])
async def test_no_other_folder_claims_it(query: str) -> None:
    assert SENT_LABEL not in await _labels(query)
