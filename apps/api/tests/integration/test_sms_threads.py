"""A thread is a person, on real PostgreSQL: spellings and sent SMS read, page and erase together.

Spec 2026-11-18, § 5.3: the grouping is decided at read time from the identities the archive
resolves, bound into cursors, degraded and said beyond its bound, and an erasure of a thread
covers every spelling it showed — and refuses a thread that changed since.
"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from unittest.mock import AsyncMock

import pytest
from sqlalchemy import func, select

from src.core.config import settings
from src.core.exceptions import ResourceConflictError
from src.domains.sms.identity import ContactIdentity, IdentityBook
from src.domains.sms.ingestion import SmsIngestionService
from src.domains.sms.models import SmsMessage
from src.domains.sms.read_schemas import SmsQuery
from src.domains.sms.reads import SmsReadService
from src.domains.sms.sending_models import SmsOutgoing
from src.domains.sms.thread_reads import SmsThreadReader
from tests.integration.test_application_memory_independent_transactions import (
    committed_actor as committed_actor,
)
from tests.integration.test_sms_directions import insert_sent
from tests.integration.test_sms_ingestion import authority, message
from tests.integration.test_sms_relations import sms_actor_session as sms_actor_session

pytestmark = pytest.mark.integration


@pytest.fixture(autouse=True)
def in_france(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(settings, "telephony_default_country_code", "+33", raising=False)


def _book(monkeypatch: pytest.MonkeyPatch, *contacts: ContactIdentity) -> None:
    book = IdentityBook(contacts=contacts, complete=True)
    monkeypatch.setattr(
        "src.domains.sms.identity_resolution.load_identity_book", AsyncMock(return_value=book)
    )
    monkeypatch.setattr(
        "src.domains.sms.identity_resolution.load_relation_book", AsyncMock(return_value=book)
    )


_ALICE = ContactIdentity("Alice", numbers=("+33612345678",))


async def _alice_three_ways(db, user):
    """Received as « Alice » and as « +33 6 12 34 56 78 », and one SMS sent to her line."""
    principal = await authority(db, user)
    now = datetime.now(UTC)
    await SmsIngestionService(db).ingest(
        principal,
        [
            message(sender="Alice", body="Coucou", date=(now - timedelta(hours=3)).isoformat()),
            message(
                sender="+33 6 12 34 56 78",
                body="Tu es là ?",
                date=(now - timedelta(hours=2)).isoformat(),
            ),
        ],
    )
    await insert_sent(db, user, body="Oui, j'arrive", at=now - timedelta(hours=1))
    first = await db.scalar(
        select(SmsMessage.id)
        .where(SmsMessage.user_id == user.id, SmsMessage.direction == "in")
        .order_by(SmsMessage.received_at)
        .limit(1)
    )
    return first, principal


async def test_a_persons_spellings_and_sent_messages_are_one_thread(sms_actor_session, monkeypatch):
    db, user = sms_actor_session
    _book(monkeypatch, _ALICE)
    await _alice_three_ways(db, user)
    page = await SmsThreadReader(db).threads(user.id, limit=20)
    assert page.total == 1
    thread = page.items[0]
    assert (thread.total, thread.display_name, thread.grouped) == (3, "Alice", True)
    assert sorted(thread.senders) == ["+33 6 12 34 56 78", "Alice"]
    assert thread.latest_direction == "out"


async def test_a_thread_read_returns_every_spelling(sms_actor_session, monkeypatch):
    from src.domains.sms.display_reads import SmsDisplayReader
    from src.domains.sms.display_schemas import SmsDisplayQuery

    db, user = sms_actor_session
    _book(monkeypatch, _ALICE)
    first, principal = await _alice_three_ways(db, user)
    listed = await SmsReadService(db).list(
        user.id, SmsQuery(sender_id=first), assistant=False, direction="conversation"
    )
    assert listed.total == 3
    shown = await SmsDisplayReader(db).list(user.id, SmsDisplayQuery(sender_id=first))
    assert shown.total == 3
    assert {item.direction for item in shown.items} == {"in", "out"}


async def test_unresolved_spellings_of_one_line_are_one_thread(sms_actor_session, monkeypatch):
    db, user = sms_actor_session
    _book(monkeypatch)
    principal = await authority(db, user)
    await SmsIngestionService(db).ingest(
        principal,
        [message(sender="06 12 34 56 78", body="Un"), message(sender="+33612345678", body="Deux")],
    )
    page = await SmsThreadReader(db).threads(user.id, limit=20)
    assert page.total == 1 and page.items[0].total == 2 and page.items[0].grouped


async def test_a_regrouping_between_pages_refuses_the_cursor(sms_actor_session, monkeypatch):
    from src.domains.sms.identity_resolution import refresh_sender_identities

    db, user = sms_actor_session
    _book(monkeypatch, _ALICE)
    principal = await authority(db, user)
    await SmsIngestionService(db).ingest(
        principal,
        [message(sender="Alice", body="Un"), message(sender="Bob", body="Deux")],
    )
    first = await SmsThreadReader(db).threads(user.id, limit=1)
    assert first.next_cursor
    # The contact is renamed and the identities refreshed: the grouping is another one.
    _book(monkeypatch, ContactIdentity("Alice Martin", numbers=("+33612345678",)))
    await refresh_sender_identities(db, user.id)
    await db.commit()
    with pytest.raises(ResourceConflictError):
        await SmsThreadReader(db).threads(user.id, limit=1, cursor=first.next_cursor)


async def test_beyond_the_bound_threads_are_spellings_and_said_so(sms_actor_session, monkeypatch):
    db, user = sms_actor_session
    _book(monkeypatch, _ALICE)
    await _alice_three_ways(db, user)
    monkeypatch.setattr(settings, "sms_display_max_senders", 1, raising=False)
    page = await SmsThreadReader(db).threads(user.id, limit=20)
    assert page.total == 2
    assert not any(item.grouped for item in page.items)


async def test_erasing_a_thread_erases_every_spelling_it_showed(sms_actor_session, monkeypatch):
    from src.domains.sms.management_commands import erase_sms, prepare_sms_erasure
    from src.domains.sms.management_schemas import SmsEraseRequest
    from src.domains.users.preference_cas import PreferenceWriteReceipt

    async def check() -> None:
        return None

    db, user = sms_actor_session
    _book(monkeypatch, _ALICE)
    first, principal = await _alice_three_ways(db, user)
    selection = await prepare_sms_erasure(db, user.id, SmsEraseRequest(sender_id=first))
    assert selection.count == 3
    # A message arriving after the preparation is outside what the person saw: kept.
    await SmsIngestionService(db).ingest(principal, [message(sender="Alice", body="Encore")])
    await erase_sms(db, user.id, selection, PreferenceWriteReceipt(), check)
    remaining = await db.scalar(
        select(func.count()).select_from(SmsMessage).where(SmsMessage.user_id == user.id)
    )
    assert remaining == 1


async def test_erasing_a_thread_whose_messages_changed_is_refused(sms_actor_session, monkeypatch):
    from src.domains.sms.management_commands import erase_sms, prepare_sms_erasure
    from src.domains.sms.management_schemas import SmsEraseRequest
    from src.domains.users.preference_cas import PreferenceWriteReceipt

    async def check() -> None:
        return None

    db, user = sms_actor_session
    _book(monkeypatch, _ALICE)
    first, _ = await _alice_three_ways(db, user)
    selection = await prepare_sms_erasure(db, user.id, SmsEraseRequest(sender_id=first))
    gone = await db.get(SmsMessage, first)
    assert gone is not None
    await db.delete(gone)
    await db.commit()
    with pytest.raises(ResourceConflictError):
        await erase_sms(db, user.id, selection, PreferenceWriteReceipt(), check)


async def test_an_erasure_keeps_a_message_being_handed_over(sms_actor_session, monkeypatch):
    from src.domains.sms.management_commands import erase_sms, prepare_sms_erasure
    from src.domains.sms.management_schemas import SmsEraseRequest
    from src.domains.users.preference_cas import PreferenceWriteReceipt

    async def check() -> None:
        return None

    db, user = sms_actor_session
    _book(monkeypatch, _ALICE)
    await _alice_three_ways(db, user)
    in_flight = await insert_sent(db, user, body="En route")
    outgoing = await db.scalar(select(SmsOutgoing).where(SmsOutgoing.message_id == in_flight))
    assert outgoing is not None
    outgoing.state = "sending"
    await db.commit()
    selection = await prepare_sms_erasure(db, user.id, SmsEraseRequest(all_messages=True))
    assert selection.count == 3
    await erase_sms(db, user.id, selection, PreferenceWriteReceipt(), check)
    kept = await db.scalar(select(SmsMessage.id).where(SmsMessage.user_id == user.id))
    assert kept == in_flight
