"""An unread mail on the Today briefing says when the person wrote it themself (ADR-412).

A note the person sent themself lands unread in their inbox. Its ``From`` is their own
address: told as received, the greeting would announce a mail « from » them to them, or
from a name the model does not know is theirs.
"""

from __future__ import annotations

import time
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from datetime import UTC, datetime
from types import SimpleNamespace
from typing import Any
from unittest.mock import AsyncMock
from uuid import uuid4
from zoneinfo import ZoneInfo

import pytest

from src.core.mail_authorship import MailAuthorship
from src.domains.briefing import fetchers
from src.domains.briefing.fetchers import fetch_mails
from src.domains.briefing.prompt_cards import _summarize_cards_for_llm
from src.domains.briefing.schemas import CardsBundle, CardSection, CardStatus, MailsData
from src.domains.connectors.active_client import ActiveClient
from src.domains.connectors.clients.mail_moves import UnreadCounts
from src.domains.connectors.models import ConnectorType
from src.domains.users.models import User
from tests.helpers.owner_identity import FICTIONAL_OWNER, install_owner_identity

pytestmark = pytest.mark.unit


def _unread(message_id: str, sender: str) -> dict[str, Any]:
    return {
        "id": message_id,
        "threadId": f"t-{message_id}",
        "labelIds": ["INBOX", "UNREAD"],
        "from": sender,
        "subject": f"subject {message_id}",
        "internalDate": str(int(time.time() * 1000) - 3_600_000),
    }


async def _card(monkeypatch: pytest.MonkeyPatch, found: list[dict[str, Any]]) -> MailsData:
    mailbox = AsyncMock(SEARCH_HITS_ARE_WHOLE=True)
    mailbox.credentials = SimpleNamespace(account_binding="grant")
    mailbox.search_emails = AsyncMock(return_value={"messages": [dict(m) for m in found]})
    mailbox.conversations_of = AsyncMock(return_value={})
    mailbox.unread_counts = AsyncMock(
        return_value=UnreadCounts(roles={"inbox": len(found)}, folders={}, complete=False)
    )

    @asynccontextmanager
    async def _opened(*_: object) -> AsyncIterator[ActiveClient]:
        yield ActiveClient(
            client=mailbox, connector_type=ConnectorType.GOOGLE_GMAIL, preferred_name="email"
        )

    monkeypatch.setattr("src.domains.connectors.active_client.open_active_client", _opened)
    install_owner_identity(monkeypatch, fetchers, FICTIONAL_OWNER)
    return await fetch_mails(
        user=User(id=uuid4()),
        user_tz=ZoneInfo("Europe/Paris"),
        language="en",
        qualify_items=False,
    )


async def test_a_note_the_person_sent_themself_is_told_as_theirs(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    data = await _card(
        monkeypatch,
        [
            _unread("note", "Robin <robin.work@example.test>"),
            _unread("other", "Sam <sam@example.net>"),
        ],
    )

    by_id = {item.id: item.mail_authorship for item in data.items}
    assert by_id == {"note": MailAuthorship.SENT_BY_OWNER, "other": None}
    # The card is cached as JSON and read back: who wrote it comes back whole.
    assert MailsData.model_validate_json(data.model_dump_json()) == data

    now = datetime.now(UTC)
    sections = dict.fromkeys(
        CardsBundle.model_fields, CardSection(status=CardStatus.NOT_CONFIGURED, generated_at=now)
    )
    sections["mails"] = CardSection(status=CardStatus.OK, generated_at=now, data=data)
    summary = _summarize_cards_for_llm(CardsBundle(**sections), verbose=True)
    assert "the account owner" in summary
