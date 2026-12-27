"""A relationship never counts LIA's own SMS command e-mails as an exchange (spec 2026-11-18).

Each SMS sent through LIA leaves a self-addressed e-mail whose subject is the sending code: a
person's 360° view, overview and debrief (all read by a model) must never list it — neither
in the exchange searched by address nor in the fallback searched by name.
"""

from __future__ import annotations

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from types import SimpleNamespace
from typing import Any
from unittest.mock import AsyncMock
from uuid import uuid4

import pytest

from src.domains.relations.overview import fallback
from src.domains.relations.providers.emails import _search_one
from src.domains.shared.sms_command_mail import mint_code
from tests.helpers.owner_identity import install_owner_identity

pytestmark = pytest.mark.unit

_CODE = mint_code()
_COMMAND: dict[str, Any] = {
    "id": "command",
    "threadId": "t-command",
    "subject": _CODE,
    "from": "Jeanne <jeanne@example.org>",
    "to": "jeanne@example.org",
    "snippet": "+33612345678",
    "internalDate": "1789493085929",
}
_MAIL: dict[str, Any] = {
    "id": "m1",
    "threadId": "t-m1",
    "subject": "Dinner",
    "from": "Alice <alice@example.org>",
    "to": "jeanne@example.org",
    "snippet": "Saturday?",
    "internalDate": "1789493085929",
}


def _mailbox() -> AsyncMock:
    client = AsyncMock(SEARCH_HITS_ARE_WHOLE=True)
    client.search_emails = AsyncMock(return_value={"messages": [dict(_COMMAND), dict(_MAIL)]})
    client.conversations_of = AsyncMock(return_value={})
    return client


async def test_the_exchange_searched_by_address_leaves_it_out() -> None:
    found = await _search_one(
        _mailbox(), "from:jeanne@example.org", "received", 5, uuid4(), frozenset()
    )

    assert [email.id for email, _message in found] == ["m1"]


async def test_the_fallback_searched_by_name_leaves_it_out(monkeypatch: pytest.MonkeyPatch) -> None:
    client = _mailbox()

    @asynccontextmanager
    async def door(category: str, user_id: object) -> AsyncIterator[SimpleNamespace]:
        yield SimpleNamespace(client=client)

    monkeypatch.setattr(fallback, "open_category_client", door)
    install_owner_identity(monkeypatch, fallback)

    found = await fallback.fetch_recent_emails(uuid4(), "Jeanne")

    assert found is not None and [row["subject"] for row in found] == ["Dinner"]
    assert _CODE not in str(found)
