"""The feed's e-mails resolve their mailbox without one request to the provider (ADR-422, ADR-414)."""

from __future__ import annotations

import hashlib
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from datetime import UTC, datetime
from types import SimpleNamespace
from uuid import UUID

import pytest

from src.domains.connectors.active_client import ActiveClient, ClientUnavailable
from src.domains.connectors.models import ConnectorType
from src.domains.feed.preferences import FeedPreferences
from src.domains.feed.sources import mail
from src.domains.feed.sources.base import SourceContext, source_context
from src.domains.feed.sources.mail import EmailSource, MailboxUnreadable, mail_card
from src.domains.mail_analysis.schemas import MailAnalysisRowOut
from src.domains.mail_analysis.vocabulary import MailAnalysisStatus, MailNeed, MailPriority
from src.domains.users.models import User

pytestmark = pytest.mark.unit


class _NoRequests:
    """A provider client whose every method is a request the feed must not send."""

    credentials = SimpleNamespace(account_binding="account-1")

    def __getattr__(self, name: str) -> object:
        raise AssertionError(f"the feed asked the provider: {name}")


def _door(opened: ActiveClient | ClientUnavailable) -> object:
    @asynccontextmanager
    async def door(category: str, user_id: object) -> AsyncIterator[object]:
        assert category == "email"
        yield opened

    return door


def _context() -> SourceContext:
    user = User(email="feed@example.test", hashed_password="x", timezone="Europe/Paris")
    return source_context(user, FeedPreferences(), datetime(2026, 12, 14, 9, tzinfo=UTC))


async def test_the_mailbox_is_named_from_the_open_client_alone(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    opened = ActiveClient(
        client=_NoRequests(), connector_type=ConnectorType.GOOGLE_GMAIL, preferred_name=None
    )
    monkeypatch.setattr(mail, "open_active_client", _door(opened))

    kept = await EmailSource().prepare(_context())

    assert kept == {
        "provider": ConnectorType.GOOGLE_GMAIL.value,
        "binding": hashlib.sha256(b"account-1").hexdigest(),
    }


@pytest.mark.parametrize("refusal", list(ClientUnavailable))
async def test_a_mailbox_that_does_not_open_is_unreadable(
    monkeypatch: pytest.MonkeyPatch, refusal: ClientUnavailable
) -> None:
    monkeypatch.setattr(mail, "open_active_client", _door(refusal))

    with pytest.raises(MailboxUnreadable):
        await EmailSource().prepare(_context())


def _row(*, answered: datetime | None, needs: list[MailNeed]) -> MailAnalysisRowOut:
    return MailAnalysisRowOut(
        id=UUID("5b0c2a4e-1c1d-4f7e-9a51-6a0d3c1e7f10"),
        message_id="18c2f0a9d4e1b7",
        thread_id=None,
        received_at=datetime(2026, 12, 14, 7, 40, tzinfo=UTC),
        sender_name="Ana Lopez",
        sender_address="ana@example.test",
        subject="Contract renewal",
        status=MailAnalysisStatus.READY,
        category=None,
        corrected=False,
        nature=None,
        priority=MailPriority.URGENT,
        deadline_on=None,
        event_start=None,
        event_on=None,
        event_was_at=None,
        event_was_on=None,
        summary="The supplier asks for the signed renewal.",
        briefed=False,
        needs=needs,
        items=[],
        proposals=[],
        bill=None,
        in_the_way=[],
        sender_kind="unknown",
        sender_contact_name="",
        answered_at=answered,
        error_code=None,
    )


def test_a_mail_card_says_when_it_arrived_and_that_it_was_answered() -> None:
    answered = datetime(2026, 12, 14, 8, 5, tzinfo=UTC)

    waiting = mail_card(_row(answered=None, needs=[MailNeed.REPLY])).facts[0].values
    replied = mail_card(_row(answered=answered, needs=[MailNeed.REPLY])).facts[0].values

    assert waiting["received_at"] == "2026-12-14T07:40:00+00:00"
    assert (waiting["answered_at"], waiting["reply_expected"]) == (None, True)
    # Answered: the reply is no longer awaited, and when it was answered is said.
    assert (replied["answered_at"], replied["reply_expected"]) == (answered.isoformat(), False)
