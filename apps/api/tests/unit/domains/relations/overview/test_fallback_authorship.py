"""The mail found by a person's NAME says which of it the owner wrote (ADR-412).

A search by name matches every header: on Gmail it reads the Sent folder too, so the
owner's own mail to that person comes back beside theirs. The overview's model reads
each line's ``from``; without a word, the owner's mail reads as the person's.
"""

from __future__ import annotations

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from types import SimpleNamespace
from unittest.mock import AsyncMock
from uuid import uuid4

import pytest

from src.domains.relations.overview import fallback
from tests.helpers.owner_identity import FICTIONAL_OWNER, install_owner_identity

pytestmark = pytest.mark.unit


async def test_the_owners_own_mail_says_so_and_theirs_does_not(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    client = AsyncMock(SEARCH_HITS_ARE_WHOLE=True)
    client.search_emails = AsyncMock(
        return_value={
            "messages": [
                {
                    "id": "mine",
                    "labelIds": ["SENT"],
                    "from": "Robin <robin@example.test>",
                    "subject": "Landing page",
                    "internalDate": "1789493085929",
                },
                {
                    "id": "theirs",
                    "labelIds": ["INBOX"],
                    "from": "Jeanne <jeanne@example.org>",
                    "subject": "Re: Landing page",
                    "internalDate": "1789493185929",
                },
            ]
        }
    )
    client.conversations_of = AsyncMock(return_value={})

    @asynccontextmanager
    async def door(category: str, user_id: object) -> AsyncIterator[SimpleNamespace]:
        yield SimpleNamespace(client=client)

    monkeypatch.setattr(fallback, "open_category_client", door)
    install_owner_identity(monkeypatch, fallback, FICTIONAL_OWNER)

    found = await fallback.fetch_recent_emails(uuid4(), "Jeanne") or []

    by_subject = {row["subject"]: row.get("written_by") for row in found}
    assert by_subject["Landing page"] == "the account owner, who sent it"
    assert by_subject["Re: Landing page"] is None
