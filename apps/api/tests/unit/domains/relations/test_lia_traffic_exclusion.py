"""A relationship never counts what LIA exchanged with the person by e-mail (spec 2026-12-23).

LIA's e-mails land in the mailbox a person's 360° view, overview and debrief read — all read
by a model — and what the person wrote to LIA's mailbox sits in their Sent folder. Neither is
an exchange with a contact: not in the exchange searched by address (a contact filed for
LIA's own mailbox), not in the fallback searched by name. What the person sent to LIA AND to
somebody else stays an exchange with that somebody.
"""

from __future__ import annotations

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from datetime import UTC, datetime
from types import SimpleNamespace
from typing import Any
from unittest.mock import AsyncMock
from uuid import uuid4

import pytest

from src.domains.relations.overview import fallback
from src.domains.relations.providers import emails
from src.domains.relations.providers.client import CategoryClient
from src.domains.relations.providers.emails import _search_one, fetch_exchanged_emails
from tests.helpers.lia_own_mail import LIA_MAILBOX, install_lia_addresses
from tests.helpers.owner_identity import install_owner_identity

pytestmark = pytest.mark.unit

_LIA = frozenset({LIA_MAILBOX})
_ME = "Jeanne <jeanne@example.org>"


def _message(identifier: str, *, sender: str, to: str, sent: bool = False) -> dict[str, Any]:
    return {
        "id": identifier,
        "threadId": f"t-{identifier}",
        "labelIds": ["SENT"] if sent else ["INBOX"],
        "subject": f"subject {identifier}",
        "from": sender,
        "to": to,
        "snippet": "a line of it",
        "internalDate": "1789493085929",
    }


_ANSWER = _message("answer", sender=f"LIA <{LIA_MAILBOX}>", to=_ME)
_REQUEST = _message("request", sender=_ME, to=LIA_MAILBOX, sent=True)
_SHARED = _message("shared", sender=_ME, to=f"{LIA_MAILBOX}, alice@example.org", sent=True)
_MAIL = _message("m1", sender="Alice <alice@example.org>", to=_ME)


def _mailbox(*messages: dict[str, Any]) -> AsyncMock:
    client = AsyncMock(SEARCH_HITS_ARE_WHOLE=True)
    client.search_emails = AsyncMock(return_value={"messages": [dict(m) for m in messages]})
    client.conversations_of = AsyncMock(return_value={})
    return client


async def test_the_mail_received_from_lia_s_mailbox_is_no_exchange_with_a_contact() -> None:
    found = await _search_one(
        _mailbox(_ANSWER, _MAIL), f"from:{LIA_MAILBOX}", "received", 5, uuid4(), _LIA
    )

    assert [email.id for email, _message in found] == ["m1"]


async def test_what_the_person_sent_lia_alone_is_none_either_and_what_reached_others_is() -> None:
    found = await _search_one(
        _mailbox(_REQUEST, _SHARED), f"in:sent to:{LIA_MAILBOX}", "sent", 5, uuid4(), _LIA
    )

    assert [email.id for email, _message in found] == ["shared"]


async def test_an_account_with_no_mailbox_for_lia_keeps_every_exchange() -> None:
    found = await _search_one(
        _mailbox(_ANSWER, _REQUEST), "from:someone", "received", 5, uuid4(), frozenset()
    )

    assert [email.id for email, _message in found] == ["answer", "request"]


async def test_the_whole_exchange_asks_once_which_mailbox_is_lia_s(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    asked = install_lia_addresses(monkeypatch, LIA_MAILBOX)
    owner = uuid4()
    client = _mailbox(_ANSWER, _REQUEST, _MAIL)

    @asynccontextmanager
    async def door(category: str, user_id: object) -> AsyncIterator[CategoryClient]:
        yield CategoryClient(client=client, connector_type=None)

    monkeypatch.setattr(emails, "open_category_client", door)

    found = await fetch_exchanged_emails(
        owner,
        addresses=[LIA_MAILBOX, "alice@example.org"],
        limit=10,
        window_days=30,
        now=datetime(2026, 12, 24, 9, 0, tzinfo=UTC),
    )

    # Six searches (three per address), one read of the address, and only Alice's mail left.
    assert client.search_emails.await_count == 6
    assert asked == [owner]
    assert [email.id for email in found] == ["m1"]


async def test_no_address_to_search_asks_nobody_s_mailbox(monkeypatch: pytest.MonkeyPatch) -> None:
    asked = install_lia_addresses(monkeypatch, LIA_MAILBOX)

    found = await fetch_exchanged_emails(
        uuid4(), addresses=[], limit=10, window_days=30, now=datetime(2026, 12, 24, tzinfo=UTC)
    )

    assert found == [] and asked == []


async def test_the_fallback_searched_by_name_leaves_both_out(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    asked = install_lia_addresses(monkeypatch, LIA_MAILBOX)
    owner = uuid4()
    client = _mailbox(_ANSWER, _REQUEST, _SHARED, _MAIL)

    @asynccontextmanager
    async def door(category: str, user_id: object) -> AsyncIterator[SimpleNamespace]:
        yield SimpleNamespace(client=client)

    monkeypatch.setattr(fallback, "open_category_client", door)
    install_owner_identity(monkeypatch, fallback)

    found = await fallback.fetch_recent_emails(owner, "LIA")

    assert found is not None
    assert [row["subject"] for row in found] == ["subject shared", "subject m1"]
    assert asked == [owner]
