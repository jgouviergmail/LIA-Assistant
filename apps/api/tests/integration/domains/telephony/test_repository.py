"""Integration tests for TelephonyRepository (P1.4 + P4).

Exercises the DB-level partial unique index (F12) and the status-predicated
UPDATEs (``mark_completed`` exactly-once, ``recover_stale``) — the latter can
ONLY be trusted against real PostgreSQL because ``Enum(native_enum=False)``
stores the member NAME uppercase, and a mismatched ``.in_(...)`` bind would make
the conditional UPDATE silently match nothing (the P1 name/value trap).
"""

from datetime import UTC, datetime, timedelta
from decimal import Decimal
from uuid import uuid4

import pytest
from sqlalchemy import text, update
from sqlalchemy.exc import IntegrityError

from src.domains.telephony.models import (
    NotificationStatus,
    PhoneCall,
    PhoneCallOutcome,
    PhoneCallStatus,
)
from src.domains.telephony.repository import TelephonyRepository


def _complete(repo, call_id, **overrides):
    """mark_completed with the T1 notification args defaulted for terseness."""
    kwargs = {
        "status": PhoneCallStatus.COMPLETED,
        "call_seconds": Decimal("42"),
        "summary": "recap",
        "structured_data": {"agreed": True},
        "debrief": {"commitments": ["Marie confirme mardi 19h."]},
        "outcome": PhoneCallOutcome.OBJECTIVE_MET,
        "completed_at": datetime.now(UTC),
        "notification_content": "She is free Tuesday.",
        "notification_title": "Call back",
    }
    kwargs.update(overrides)
    return repo.mark_completed(call_id, **kwargs)


def _call_data(user_id, **overrides):
    data = {
        "user_id": user_id,
        "callee_display": "Marie",
        "callee_phone": "encrypted-number",
        "objective": "restaurant Saturday noon",
        "status": PhoneCallStatus.DIALING,
    }
    data.update(overrides)
    return data


@pytest.mark.integration
async def test_owned_call_detail_reaches_history_outside_recent_page(async_session, test_user):
    repo = TelephonyRepository(async_session)
    older = await repo.create(
        _call_data(
            test_user.id,
            status=PhoneCallStatus.COMPLETED,
            created_at=datetime.now(UTC) - timedelta(days=90),
        )
    )
    for offset in range(11):
        await repo.create(
            _call_data(
                test_user.id,
                status=PhoneCallStatus.COMPLETED,
                created_at=datetime.now(UTC) - timedelta(days=offset),
            )
        )
    assert older.id not in {
        call.id for call in await repo.list_recent_for_user(test_user.id, limit=10)
    }
    assert (await repo.get_for_user(test_user.id, older.id)).id == older.id
    assert await repo.get_for_user(uuid4(), older.id) is None
    assert await repo.get_for_user(test_user.id, uuid4()) is None


@pytest.mark.integration
async def test_get_active_for_user_none_when_no_active(async_session, test_user):
    repo = TelephonyRepository(async_session)
    assert await repo.get_active_for_user(test_user.id) is None


@pytest.mark.integration
async def test_one_active_call_per_user_is_enforced(async_session, test_user):
    repo = TelephonyRepository(async_session)
    first = await repo.create(_call_data(test_user.id))
    assert first.id is not None

    active = await repo.get_active_for_user(test_user.id)
    assert active is not None and active.id == first.id

    # A second in-flight call for the same user violates the partial unique index.
    with pytest.raises(IntegrityError):
        await repo.create(_call_data(test_user.id, objective="second call"))


@pytest.mark.integration
async def test_completed_call_frees_the_active_slot(async_session, test_user):
    repo = TelephonyRepository(async_session)
    first = await repo.create(_call_data(test_user.id))

    # Complete the first call → it leaves the "active" partial index.
    first.status = PhoneCallStatus.COMPLETED
    await async_session.flush()

    second = await repo.create(_call_data(test_user.id, objective="second call"))
    assert second.id is not None

    active = await repo.get_active_for_user(test_user.id)
    assert active is not None and active.id == second.id


@pytest.mark.integration
async def test_get_by_vendor_conversation_id(async_session, test_user):
    repo = TelephonyRepository(async_session)
    call = await repo.create(_call_data(test_user.id, vendor_conversation_id="conv_abc"))
    found = await repo.get_by_vendor_conversation_id("conv_abc")
    assert found is not None and found.id == call.id
    assert await repo.get_by_vendor_conversation_id("missing") is None


@pytest.mark.integration
async def test_the_vendors_conversation_id_is_stored_in_the_column_the_table_was_created_with(
    async_session, test_user
):
    """The attribute names every vendor; the COLUMN keeps the name the table was
    created under, so no migration rewrote it (ADR-393) — proven on the real
    database, where a mapping to a column that does not exist would fail."""
    repo = TelephonyRepository(async_session)
    call = await repo.create(_call_data(test_user.id))
    await repo.set_conversation_id(call.id, "sess_fish_1")
    await async_session.flush()

    stored = await async_session.scalar(
        text("SELECT elevenlabs_conversation_id FROM phone_calls WHERE id = :id"),
        {"id": call.id},
    )
    assert stored == "sess_fish_1"


@pytest.mark.integration
async def test_mark_completed_is_exactly_once(async_session, test_user):
    """The conditional UPDATE matches the active row once (proves the enum predicate)."""
    repo = TelephonyRepository(async_session)
    call = await repo.create(_call_data(test_user.id))

    won = await _complete(repo, call.id, summary="She is free Tuesday.")
    assert won is True  # rowcount>0 → the .in_(_ACTIVE_STATUSES) predicate matched

    await async_session.refresh(call)
    assert call.status == PhoneCallStatus.COMPLETED
    assert call.summary == "She is free Tuesday."
    assert call.structured_data == {"agreed": True}
    assert call.outcome == PhoneCallOutcome.OBJECTIVE_MET
    # T1: the return is armed as a PENDING outbox record in the SAME transition.
    assert call.notification_status == NotificationStatus.PENDING
    assert call.notification_payload == {"content": "She is free Tuesday.", "title": "Call back"}
    assert call.notification_attempts == 0

    # A duplicated webhook loses the race — the row is already terminal.
    lost = await _complete(repo, call.id, summary="DUPLICATE", notification_content="DUP")
    assert lost is False
    await async_session.refresh(call)
    assert call.summary == "She is free Tuesday."  # not overwritten
    assert call.notification_payload == {"content": "She is free Tuesday.", "title": "Call back"}


@pytest.mark.integration
async def test_mark_notification_delivered_is_idempotent(async_session, test_user):
    """PENDING → DELIVERED once; a second call (or on a non-PENDING row) is a no-op."""
    repo = TelephonyRepository(async_session)
    call = await repo.create(_call_data(test_user.id))
    await _complete(repo, call.id)

    await repo.mark_notification_delivered(call.id)
    await async_session.refresh(call)
    assert call.notification_status == NotificationStatus.DELIVERED

    # Idempotent: delivering an already-DELIVERED row does not error or regress it.
    await repo.mark_notification_delivered(call.id)
    await async_session.refresh(call)
    assert call.notification_status == NotificationStatus.DELIVERED


@pytest.mark.integration
async def test_record_notification_failure_bounds_retries(async_session, test_user):
    """Each failure increments attempts; the row flips to FAILED at the cap."""
    repo = TelephonyRepository(async_session)
    call = await repo.create(_call_data(test_user.id))
    await _complete(repo, call.id)

    # First two failures stay PENDING (still retryable), the third reaches the cap.
    await repo.record_notification_failure(call.id, max_attempts=3)
    await async_session.refresh(call)
    assert call.notification_status == NotificationStatus.PENDING
    assert call.notification_attempts == 1

    await repo.record_notification_failure(call.id, max_attempts=3)
    await repo.record_notification_failure(call.id, max_attempts=3)
    await async_session.refresh(call)
    assert call.notification_attempts == 3
    assert call.notification_status == NotificationStatus.FAILED

    # A FAILED row is terminal: further failures do not increment (guarded on PENDING).
    await repo.record_notification_failure(call.id, max_attempts=3)
    await async_session.refresh(call)
    assert call.notification_attempts == 3


@pytest.mark.integration
async def test_fetch_recoverable_respects_grace_attempts_and_status(async_session, test_user):
    """Only PENDING rows past the grace cutoff and under the attempt cap are returned."""
    repo = TelephonyRepository(async_session)
    now = datetime.now(UTC)

    # Each call must be DIALING then completed via mark_completed (which arms PENDING
    # and frees the one-active-per-user slot, F12) before the next is created.
    # (a) PENDING, completed long ago, under cap → recoverable.
    old = await repo.create(_call_data(test_user.id, objective="old"))
    await _complete(repo, old.id)
    # (b) PENDING but just completed (inside grace) → NOT yet recoverable.
    fresh = await repo.create(_call_data(test_user.id, objective="fresh"))
    await _complete(repo, fresh.id)
    # (c) old PENDING but attempts already at cap → excluded.
    capped = await repo.create(_call_data(test_user.id, objective="capped"))
    await _complete(repo, capped.id)

    await async_session.execute(
        update(PhoneCall)
        .where(PhoneCall.id == old.id)
        .values(completed_at=now - timedelta(minutes=10))
    )
    await async_session.execute(
        update(PhoneCall)
        .where(PhoneCall.id == fresh.id)
        .values(completed_at=now - timedelta(seconds=5))
    )
    await async_session.execute(
        update(PhoneCall)
        .where(PhoneCall.id == capped.id)
        .values(completed_at=now - timedelta(minutes=10), notification_attempts=5)
    )
    await async_session.commit()

    rows = await repo.fetch_recoverable_notifications(
        cutoff=now - timedelta(seconds=120), max_attempts=5, limit=50
    )
    ids = {c.id for c in rows}
    assert old.id in ids  # (a) recoverable
    assert fresh.id not in ids  # (b) inside grace
    assert capped.id not in ids  # (c) attempt cap reached


@pytest.mark.integration
async def test_recover_stale_marks_old_active_failed(async_session, test_user):
    """An in-flight call older than the timeout is swept to failed (rowcount proves it)."""
    repo = TelephonyRepository(async_session)
    call = await repo.create(_call_data(test_user.id))

    # Backdate created_at past the timeout window.
    await async_session.execute(
        update(PhoneCall)
        .where(PhoneCall.id == call.id)
        .values(created_at=datetime.now(UTC) - timedelta(hours=1))
    )
    await async_session.flush()

    closed = await repo.recover_stale(timeout_minutes=15)
    # The active + old row was matched and transitioned, and is returned so its
    # owner can be told (closing_notices).
    assert [c.id for c in closed] == [call.id]

    await async_session.refresh(call)
    assert call.status == PhoneCallStatus.FAILED
    assert call.completed_at is not None


@pytest.mark.integration
async def test_purge_expired_clears_content_only(async_session, test_user):
    """The retention reaper clears summary/structured_data but keeps the row (D-8)."""
    repo = TelephonyRepository(async_session)
    call = await repo.create(
        _call_data(
            test_user.id,
            status=PhoneCallStatus.COMPLETED,
            summary="sensitive recap",
            structured_data={"agreed": True},
            expires_at=datetime.now(UTC) - timedelta(days=1),
        )
    )

    count = await repo.purge_expired()
    assert count == 1

    await async_session.refresh(call)
    assert call.summary is None
    assert call.structured_data == {}
    assert call.callee_display == "Marie"  # the row itself survives (audit)
    # D (none_as_null=True): an emptied debrief is SQL NULL, not the JSONB 'null'
    # literal — otherwise `debrief IS NOT NULL` would lie about an absent debrief.
    is_sql_null = await async_session.scalar(
        text("SELECT debrief IS NULL FROM phone_calls WHERE id = :id"), {"id": call.id}
    )
    assert is_sql_null is True


@pytest.mark.integration
async def test_list_recent_for_user_orders_newest_first(async_session, test_user):
    repo = TelephonyRepository(async_session)
    first = await repo.create(_call_data(test_user.id, objective="first call"))
    first.status = PhoneCallStatus.COMPLETED  # free the active slot (F12)
    await async_session.flush()
    second = await repo.create(_call_data(test_user.id, objective="second call"))

    recent = await repo.list_recent_for_user(test_user.id, limit=10)
    assert [c.id for c in recent] == [second.id, first.id]


# ---------------------------------------------------------------------------
# Phone-as-a-channel (lots 2 and 4): the verification close and the relay outbox
# ---------------------------------------------------------------------------


@pytest.mark.integration
async def test_close_without_return_is_exactly_once_and_arms_no_outbox(async_session, test_user):
    from src.domains.telephony.models import CallKind, ReturnSynthesisStatus

    repo = TelephonyRepository(async_session)
    call = await repo.create(_call_data(test_user.id, call_kind=CallKind.VERIFICATION))
    await repo.persist_return_inbox(call.id, encrypted_payload="enc", received_at=datetime.now(UTC))

    first = await repo.close_without_return(
        call.id,
        status=PhoneCallStatus.COMPLETED,
        call_seconds=Decimal("12"),
        completed_at=datetime.now(UTC),
    )
    second = await repo.close_without_return(
        call.id,
        status=PhoneCallStatus.COMPLETED,
        call_seconds=Decimal("12"),
        completed_at=datetime.now(UTC),
    )
    assert (first, second) == (True, False)

    await async_session.refresh(call)
    assert call.status is PhoneCallStatus.COMPLETED
    assert call.notification_status is None  # nothing to deliver, nothing for the reaper
    assert call.return_status is ReturnSynthesisStatus.SKIPPED
    assert call.return_webhook_encrypted is None
    assert call.call_kind is CallKind.VERIFICATION
    assert await repo.get_active_for_user(test_user.id) is None


@pytest.mark.integration
async def test_relaying_outbox_is_delivered_or_falls_back_but_never_both(async_session, test_user):
    from src.domains.telephony.models import CallKind

    repo = TelephonyRepository(async_session)
    call = await repo.create(_call_data(test_user.id, call_kind=CallKind.SELF))
    assert await _complete(
        repo,
        call.id,
        notification_status=NotificationStatus.RELAYING,
        notification_content="fallback text",
    )
    await async_session.refresh(call)
    assert call.notification_status is NotificationStatus.RELAYING
    # A RELAYING row is invisible to the notification reaper.
    assert (
        await repo.fetch_recoverable_notifications(
            cutoff=datetime.now(UTC) + timedelta(hours=1), max_attempts=5, limit=10
        )
        == []
    )

    assert await repo.mark_relay_delivered(call.id, outcome="waiting") is True
    await async_session.refresh(call)
    assert call.notification_status is NotificationStatus.DELIVERED
    assert call.notification_payload["relay_outcome"] == "waiting"
    # Already delivered: a late fallback changes nothing.
    assert await repo.mark_relay_fallback(call.id, content="late") is False
    await async_session.refresh(call)
    assert call.notification_payload["content"] == "fallback text"


@pytest.mark.integration
async def test_relay_fallback_hands_the_row_to_the_notification_reaper(async_session, test_user):
    from src.domains.telephony.models import CallKind

    repo = TelephonyRepository(async_session)
    call = await repo.create(_call_data(test_user.id, call_kind=CallKind.SELF))
    assert await _complete(repo, call.id, notification_status=NotificationStatus.RELAYING)

    assert (
        await repo.mark_relay_fallback(
            call.id, content="the call could not be relayed", outcome="busy"
        )
        is True
    )
    await async_session.refresh(call)
    assert call.notification_status is NotificationStatus.PENDING
    assert call.notification_payload["content"] == "the call could not be relayed"
    assert call.notification_payload["title"] == "Call back"
    assert call.notification_payload["relay_outcome"] == "busy"
    rows = await repo.fetch_recoverable_notifications(
        cutoff=datetime.now(UTC) + timedelta(hours=1), max_attempts=5, limit=10
    )
    assert [row.id for row in rows] == [call.id]


@pytest.mark.integration
async def test_stale_relays_are_handed_to_the_reaper_after_the_max_age(async_session, test_user):
    """A crash mid-relay leaves RELAYING forever; the sweep flips it to PENDING."""
    from src.domains.telephony.models import CallKind

    repo = TelephonyRepository(async_session)
    old = await repo.create(_call_data(test_user.id, call_kind=CallKind.SELF))
    assert await _complete(
        repo,
        old.id,
        notification_status=NotificationStatus.RELAYING,
        completed_at=datetime.now(UTC) - timedelta(minutes=30),
    )
    fresh = await repo.create(_call_data(test_user.id, call_kind=CallKind.SELF))
    assert await _complete(repo, fresh.id, notification_status=NotificationStatus.RELAYING)

    flipped = await repo.recover_stale_relays(
        max_age_cutoff=datetime.now(UTC) - timedelta(minutes=15)
    )
    assert flipped == 1
    await async_session.refresh(old)
    await async_session.refresh(fresh)
    assert old.notification_status is NotificationStatus.PENDING
    assert fresh.notification_status is NotificationStatus.RELAYING
