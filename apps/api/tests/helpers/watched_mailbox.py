"""The person's mailbox as a routine's mail check opens it, over a scripted provider.

A check (``condition_evaluators``, ``mail_match``) opens the mailbox through the one door of
the connectors, reads who the person is on a session of its own and asks for the present.
Here the door opens a real client over a scripted mailbox, the person is fictional and the
present is the test's: nothing of the reading itself is replaced.
"""

from __future__ import annotations

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from datetime import UTC, datetime, timedelta
from typing import Final
from unittest.mock import AsyncMock, MagicMock
from uuid import uuid4

import httpx
import pytest

from src.domains.briefing import awaited_mail
from src.domains.connectors import active_client
from src.domains.connectors.active_client import ActiveClient, ClientUnavailable
from src.domains.connectors.clients.google_gmail_client import GoogleGmailClient
from src.domains.connectors.clients.protocols import EmailClientProtocol
from src.domains.connectors.models import ConnectorType
from src.domains.connectors.schemas import ConnectorCredentials
from tests.helpers.gmail_mailbox import GmailMailbox
from tests.helpers.owner_identity import FICTIONAL_OWNER, install_owner_identity

#: When every check of these tests runs, unless one says otherwise.
CHECKED_AT: Final = datetime(2026, 12, 26, 18, 0, tzinfo=UTC)


def serve_checks(
    monkeypatch: pytest.MonkeyPatch,
    opened: EmailClientProtocol | ClientUnavailable | None,
    *,
    now: datetime = CHECKED_AT,
) -> None:
    """Make every check open this mailbox, at ``now``, for the fictional person.

    Args:
        monkeypatch: The test's patcher (the doors are restored with it).
        opened: The client a check is handed, or what the door answers when it has none.
        now: The present of the check.
    """

    @asynccontextmanager
    async def door(
        *_: object, **__: object
    ) -> AsyncIterator[ActiveClient | ClientUnavailable | None]:
        if opened is None or isinstance(opened, ClientUnavailable):
            yield opened
            return
        yield ActiveClient(
            client=opened, connector_type=ConnectorType.GOOGLE_GMAIL, preferred_name=None
        )

    monkeypatch.setattr(active_client, "open_active_client", door)
    monkeypatch.setattr(awaited_mail, "now_utc", lambda: now)
    install_owner_identity(monkeypatch, awaited_mail, FICTIONAL_OWNER)


@asynccontextmanager
async def checked_gmail(
    mailbox: GmailMailbox, *, transport: httpx.AsyncBaseTransport | None = None
) -> AsyncIterator[GoogleGmailClient]:
    """The person's own Gmail client on ``mailbox``, handed to every check meanwhile.

    Args:
        mailbox: The mailbox to serve.
        transport: What answers in its place, for a mailbox that refuses some requests.

    Yields:
        The client, out of Redis: every page and message comes from the mailbox.
    """
    credentials = ConnectorCredentials(
        access_token="token", refresh_token="refresh", expires_at=datetime.now(UTC) + timedelta(1)
    )
    gmail = GoogleGmailClient(uuid4(), credentials, MagicMock())
    with pytest.MonkeyPatch.context() as patched:
        patched.setattr(gmail, "_rate_limit", AsyncMock())
        patched.setattr(gmail, "_is_circuit_breaker_enabled", lambda: False)
        patched.setattr(gmail, "_get_retry_delay", lambda *_: 0.0)
        patched.setattr(gmail, "_calculate_backoff", lambda *_: 0.0)
        patched.setattr(gmail, "_mail_cache_scope", AsyncMock(return_value=None))
        serve_checks(patched, gmail)
        async with httpx.AsyncClient(transport=transport or mailbox.transport()) as http:
            gmail._http_client = http
            yield gmail


__all__ = ["CHECKED_AT", "checked_gmail", "serve_checks"]
