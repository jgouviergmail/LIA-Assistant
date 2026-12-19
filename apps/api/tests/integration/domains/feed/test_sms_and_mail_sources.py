"""The feed's SMS and e-mails on real PostgreSQL (ADR-422)."""

from __future__ import annotations

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from datetime import UTC, datetime, timedelta
from typing import Any
from unittest.mock import AsyncMock
from uuid import UUID

import pytest
from pydantic import JsonValue
from sqlalchemy.ext.asyncio import AsyncSession

from src.domains.feed.preferences import FeedPreferences
from src.domains.feed.schemas import FeedTarget
from src.domains.feed.sources import sms
from src.domains.feed.sources.base import source_context
from src.domains.feed.sources.mail import EmailSource
from src.domains.feed.sources.sms import SmsSource
from src.domains.mail_analysis.privacy import MailHeader, seal_header
from src.domains.mail_analysis.record import AnalysisRecord, seal_record
from src.domains.mail_analysis.vocabulary import (
    MailAnalysisStatus,
    MailNature,
    MailNeed,
    MailPriority,
)
from src.domains.sms import identity_resolution
from src.domains.sms.identity import ContactIdentity, IdentityBook
from src.domains.sms.ingestion import SmsIngestionService
from src.domains.users.models import User
from tests.integration.domains.feed.conftest import SessionFactory, context_for
from tests.integration.domains.mail_analysis.rows import (
    GMAIL,
    NOW,
    OUTLOOK,
    analysis_owner,
    analysis_row,
)
from tests.integration.test_sms_directions import insert_sent
from tests.integration.test_sms_ingestion import authority, message

pytestmark = pytest.mark.integration


@pytest.mark.usefixtures("sms_identity_session")
async def test_a_received_sms_is_a_card_named_by_its_contact_a_sent_one_is_not(
    db_session: AsyncSession, test_user: User, monkeypatch: pytest.MonkeyPatch
) -> None:
    @asynccontextmanager
    async def same_session() -> AsyncIterator[AsyncSession]:
        yield db_session

    monkeypatch.setattr(sms, "get_db_context", same_session)
    monkeypatch.setattr(
        identity_resolution,
        "load_identity_book",
        AsyncMock(
            return_value=IdentityBook(
                contacts=(ContactIdentity("Alice", numbers=("+33612345678",)),), complete=True
            )
        ),
    )
    now = datetime.now(UTC)
    actor = await authority(db_session, test_user)
    await SmsIngestionService(db_session).ingest(
        actor,
        [
            message(body="Déjeuner demain ?", date=(now - timedelta(hours=2)).isoformat()),
            message(body="Trop ancien", date=(now - timedelta(days=30)).isoformat()),
        ],
    )
    await insert_sent(db_session, test_user, body="Envoyé par LIA", at=now - timedelta(hours=1))

    result = await SmsSource().read(source_context(test_user, FeedPreferences(), now), None)

    assert [(card.title, card.excerpt) for card in result.cards] == [("Alice", "Déjeuner demain ?")]
    assert result.total == 1 and not result.truncated


async def test_the_pressing_mails_of_the_mailbox_are_cards_judged_at_the_reading(
    sessions: SessionFactory, async_engine: Any, committed_user_ids: list[UUID]
) -> None:
    owner = await analysis_owner(async_engine, committed_user_ids)
    ready: dict[str, Any] = {"status": MailAnalysisStatus.READY, "nature": MailNature.ACTION}
    header = seal_header(
        MailHeader(sender_name="Claire", sender_address="claire@example.test", subject="Contrat")
    )
    record = seal_record(
        AnalysisRecord(summary="Claire attend ta signature.", needs=[MailNeed.REPLY])
    )
    important = await analysis_row(
        async_engine,
        owner,
        "m-important",
        minutes_ago=120,
        priority=MailPriority.IMPORTANT,
        header_encrypted=header,
        analysis_encrypted=record,
        **ready,
    )
    # The model said « normal », but its deadline is tomorrow: urgent at this reading.
    due = await analysis_row(
        async_engine,
        owner,
        "m-due",
        minutes_ago=60,
        priority=MailPriority.NORMAL,
        deadline_on=(NOW + timedelta(days=1)).date(),
        **ready,
    )
    await analysis_row(
        async_engine, owner, "m-normal", minutes_ago=30, priority=MailPriority.NORMAL, **ready
    )
    await analysis_row(async_engine, owner, "m-not-analysed", minutes_ago=20)
    await analysis_row(
        async_engine,
        owner,
        "m-other-box",
        minutes_ago=10,
        source=OUTLOOK,
        priority=MailPriority.URGENT,
        **ready,
    )
    await analysis_row(
        async_engine,
        owner,
        "m-too-old",
        minutes_ago=60 * 24 * 20,
        priority=MailPriority.IMPORTANT,
        **ready,
    )
    await analysis_row(
        async_engine,
        owner,
        "m-stale-urgent",
        minutes_ago=60 * 24 * 5,
        priority=MailPriority.URGENT,
        **ready,
    )
    await analysis_row(
        async_engine,
        owner,
        "m-answered",
        minutes_ago=60 * 30,
        priority=MailPriority.IMPORTANT,
        answered_at=NOW - timedelta(days=1),
        **ready,
    )

    kept: JsonValue = {"provider": GMAIL.provider.value, "binding": GMAIL.binding}
    result = await EmailSource().read(await context_for(sessions, owner, NOW), kept)

    assert [card.item_key for card in result.cards] == [f"ma:{due}", f"ma:{important}"]
    assert result.total == 2
    card = result.cards[1]
    assert (card.title, card.excerpt) == ("Contrat", "Claire attend ta signature.")
    assert card.facts[0].values == {
        "sender": "Claire",
        "received_at": (NOW - timedelta(minutes=120)).isoformat(),
        "priority": "important",
        "deadline": None,
        "reply_expected": True,
        "answered_at": None,
    }
    assert card.target == FeedTarget(type="mail", params={"id": "m-important"})
    assert result.cards[0].facts[0].values["priority"] == "urgent"
    # Its sealed words are unreadable: a card without text, never an error.
    assert (result.cards[0].title, result.cards[0].excerpt) == ("", None)


async def test_an_unreadable_kept_mailbox_reads_as_unavailable(
    sessions: SessionFactory, async_engine: Any, committed_user_ids: list[UUID]
) -> None:
    owner = await analysis_owner(async_engine, committed_user_ids)
    ctx = await context_for(sessions, owner, NOW)

    unreadable: tuple[JsonValue, ...] = (None, {"provider": "fax", "binding": "x"}, {"provider": 3})
    for kept in unreadable:
        assert (await EmailSource().read(ctx, kept)).status == "unavailable"
