"""A message read from the iCloud Sent folder says the person sent it (ADR-412).

IMAP has no « sent » flag: the folder flagged ``\\Sent`` (RFC 6154) is what says so. A
search routed to it, and a read of a message whose id names it, stamp ``SENT`` like
Gmail's label — the INBOX never costs a folder listing to rule out. The Apple ID the
connector signs in with may not be the address its mail leaves from, so the folder is
what makes the person's own mail recognisable there.
"""

from __future__ import annotations

from collections.abc import Iterator
from email.message import EmailMessage
from unittest.mock import AsyncMock, MagicMock, patch
from uuid import uuid4

import pytest

from src.core.mail_vocabulary import SENT_LABEL, labels_of
from src.domains.connectors.clients.apple_email_client import AppleEmailClient
from src.domains.connectors.schemas import AppleCredentials
from tests.unit.domains.connectors.clients.imap_fakes import FakeImap

pytestmark = pytest.mark.unit

CLIENT = "src.domains.connectors.clients.apple_email_client"


def _mail(subject: str, sender: str) -> EmailMessage:
    message = EmailMessage()
    message["From"] = sender
    message["To"] = "sam@example.net"
    message["Subject"] = subject
    message["Message-ID"] = f"<{subject.replace(' ', '-')}@example.test>"
    message["Date"] = "Tue, 08 Dec 2026 09:00:00 +0000"
    message.set_content(f"{subject} body.")
    return message


class _Redis:
    def __init__(self) -> None:
        self.store: dict[str, str] = {}

    async def get(self, key: str) -> str | None:
        return self.store.get(key)

    async def set(self, key: str, value: str, ex: int | None = None) -> None:
        self.store[key] = value


@pytest.fixture
def client() -> Iterator[AppleEmailClient]:
    imap = FakeImap()
    imap.put("INBOX", _mail("Inbox mail", "Sam <sam@example.net>"), uid="101")
    # Sent from the iCloud address, which is not the Apple ID the connector signs in with.
    imap.put("Sent Messages", _mail("Sent mail", "Robin <robin@icloud.example>"), uid="101")
    instance = AppleEmailClient(
        user_id=uuid4(),
        credentials=AppleCredentials(apple_id="robin@example.test", app_password="abcd"),
        connector_service=MagicMock(),
    )
    breaker = MagicMock(check=AsyncMock(), record_success=AsyncMock(), record_failure=AsyncMock())
    with (
        patch(f"{CLIENT}.MailBox", imap),
        patch(f"{CLIENT}.get_redis_session", AsyncMock(return_value=_Redis())),
        patch.object(instance, "_rate_limit", AsyncMock()),
        patch.object(instance, "_get_circuit_breaker", MagicMock(return_value=breaker)),
        patch("asyncio.sleep", AsyncMock()),
    ):
        yield instance


async def _listed(client: AppleEmailClient, query: str) -> dict[str, object]:
    listing = await client.search_emails(query, max_results=5)
    (message,) = listing["messages"]
    return dict(message)


async def test_a_search_of_the_sent_folder_says_each_hit_was_sent(
    client: AppleEmailClient,
) -> None:
    assert SENT_LABEL in labels_of(await _listed(client, "in:sent"))


async def test_a_search_of_the_inbox_claims_nothing(client: AppleEmailClient) -> None:
    assert SENT_LABEL not in labels_of(await _listed(client, "in:inbox"))


async def test_a_message_read_from_the_sent_folder_by_its_id_says_it_was_sent(
    client: AppleEmailClient,
) -> None:
    sent = await _listed(client, "in:sent")

    message = await client.get_message(str(sent["id"]), use_cache=False)

    assert SENT_LABEL in labels_of(message)


async def test_a_message_read_from_the_inbox_by_its_id_claims_nothing(
    client: AppleEmailClient,
) -> None:
    received = await _listed(client, "in:inbox")

    message = await client.get_message(str(received["id"]), use_cache=False)

    assert SENT_LABEL not in labels_of(message)
