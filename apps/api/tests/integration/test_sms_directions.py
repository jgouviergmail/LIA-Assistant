"""The archive holds both directions; a reader of what ARRIVES never sees what was sent.

Real PostgreSQL: the CHECKs that tie a receipt to a received message only, the partial index of
proactive candidates, and every reader's declared direction (SMS sending, 2026-11-18).
"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from uuid import UUID, uuid4

import pytest
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from src.core.security.utils import encrypt_data
from src.domains.ingestion.key_material import key_for_owner
from src.domains.sms.index_projection import prepare_index_projection
from src.domains.sms.ingestion import SmsIngestionService
from src.domains.sms.models import SmsMessage, SmsSearchTerm
from src.domains.sms.read_schemas import SmsQuery
from src.domains.sms.reads import SmsReadService
from src.domains.sms.search import blind_digest
from src.domains.sms.sender_policy import normalize_sender
from src.domains.sms.sending_models import SmsOutgoing
from src.domains.users.models import User
from tests.integration.test_application_memory_independent_transactions import (
    committed_actor as committed_actor,
)
from tests.integration.test_sms_ingestion import authority, message
from tests.integration.test_sms_relations import sms_actor_session as sms_actor_session

pytestmark = pytest.mark.integration

_LINE = "+33612345678"


async def insert_sent(
    db: AsyncSession, user: User, *, body: str = "On se voit demain", at: datetime | None = None
) -> UUID:
    """An `out` row as the sending door writes it, without its hand-off."""
    key = key_for_owner(user)
    projection = await prepare_index_projection(user.id, _LINE, body, key=key)
    message_id = uuid4()
    db.add(
        SmsMessage(
            id=message_id,
            user_id=user.id,
            direction="out",
            receipt_id=None,
            sender_encrypted=encrypt_data(_LINE),
            sender_hash=blind_digest(user.id, "sender", normalize_sender(_LINE), key=key),
            body_encrypted=encrypt_data(body),
            origin="lia",
            received_at=at or datetime.now(UTC),
            date_kind="captured",
            logical_bytes=projection.logical_bytes,
            search_complete=projection.complete,
        )
    )
    await db.flush()
    db.add(
        SmsSearchTerm(
            user_id=user.id,
            message_id=message_id,
            term_hashes=list(projection.terms),
            display_hashes=list(projection.display_terms),
            display_complete=projection.display_complete,
        )
    )
    db.add(
        SmsOutgoing(
            user_id=user.id,
            message_id=message_id,
            submission_id=uuid4(),
            idempotency_key=uuid4(),
            author="person",
            state="emailed",
        )
    )
    await db.commit()
    return message_id


async def test_a_receipt_belongs_to_a_received_message_only(db_session, test_user):
    actor = await authority(db_session, test_user)
    await SmsIngestionService(db_session).ingest(actor, [message()])
    received = await db_session.scalar(select(SmsMessage).where(SmsMessage.user_id == test_user.id))
    assert received is not None and received.direction == "in"
    received.receipt_id = None
    with pytest.raises(IntegrityError):
        await db_session.commit()
    await db_session.rollback()


async def test_a_sent_message_carries_no_receipt(db_session, test_user):
    actor = await authority(db_session, test_user)
    await SmsIngestionService(db_session).ingest(actor, [message()])
    sent_id = await insert_sent(db_session, test_user)
    receipt = await db_session.scalar(
        select(SmsMessage.receipt_id).where(SmsMessage.direction == "in")
    )
    sent = await db_session.get(SmsMessage, sent_id)
    assert sent is not None
    sent.receipt_id = receipt
    with pytest.raises(IntegrityError):
        await db_session.commit()
    await db_session.rollback()


async def test_received_readers_never_see_a_sent_message(sms_actor_session):
    from src.domains.sms.summary import read_sms_summary

    db_session, test_user = sms_actor_session
    actor = await authority(db_session, test_user)
    stamp = datetime.now(UTC) - timedelta(minutes=5)
    await SmsIngestionService(db_session).ingest(actor, [message(date=stamp.isoformat())])
    await insert_sent(db_session, test_user)
    reader = SmsReadService(db_session)

    received = await reader.list(test_user.id, SmsQuery(), assistant=False, direction="received")
    assert received.total == 1 and received.items[0].direction == "in"
    candidates = await reader.list(
        test_user.id, SmsQuery(), assistant=False, direction="received", unmentioned_only=True
    )
    assert candidates.total == 1
    summary = await read_sms_summary(test_user.id)
    assert (summary.total, summary.window_total) == (1, 1)


async def test_conversation_readers_see_both_in_time_order(db_session, test_user):
    actor = await authority(db_session, test_user)
    earlier = datetime.now(UTC) - timedelta(hours=2)
    await SmsIngestionService(db_session).ingest(actor, [message(date=earlier.isoformat())])
    sent_id = await insert_sent(db_session, test_user)
    page = await SmsReadService(db_session).list(
        test_user.id, SmsQuery(), assistant=False, direction="conversation"
    )
    assert page.total == 2
    assert [item.direction for item in page.items] == ["out", "in"]
    assert page.items[0].id == sent_id


async def test_a_received_reader_cannot_open_a_sent_message(db_session, test_user):
    from src.core.exceptions import ResourceNotFoundError

    await authority(db_session, test_user)
    sent_id = await insert_sent(db_session, test_user)
    reader = SmsReadService(db_session)
    with pytest.raises(ResourceNotFoundError):
        await reader.get(test_user.id, sent_id, assistant=False, direction="received")
    opened = await reader.get(test_user.id, sent_id, assistant=False, direction="conversation")
    assert opened.direction == "out"


async def test_erasing_everything_erases_both_directions(db_session, test_user):
    from src.domains.sms.management_commands import erase_sms, prepare_sms_erasure
    from src.domains.sms.management_schemas import SmsEraseRequest
    from src.domains.users.preference_cas import PreferenceWriteReceipt

    actor = await authority(db_session, test_user)
    await SmsIngestionService(db_session).ingest(actor, [message()])
    await insert_sent(db_session, test_user)
    selection = await prepare_sms_erasure(
        db_session, test_user.id, SmsEraseRequest(all_messages=True)
    )
    assert selection.count == 2

    async def check() -> None:
        return None

    await erase_sms(db_session, test_user.id, selection, PreferenceWriteReceipt(), check)
    remaining = await db_session.scalar(
        select(func.count()).select_from(SmsMessage).where(SmsMessage.user_id == test_user.id)
    )
    assert remaining == 0
    assert await db_session.scalar(select(func.count()).select_from(SmsOutgoing)) == 0
