"""One voice session at a time, on the real stores (owner rule 2026-12-16).

The Live doors read the phone's own one-active-call reading on PostgreSQL — a
row a lost webhook left active past the stale threshold is closed, never a
reason to refuse — and the phone reads whether a Live session is awake from
the real Redis record, a sleeping one being no session.
"""

from dataclasses import replace
from datetime import UTC, datetime, timedelta
from uuid import uuid4

import pytest
from redis.asyncio import Redis
from sqlalchemy import select

from src.core.config import settings
from src.domains.live import activity
from src.domains.live.session_store import LiveSessionRecord, LiveSessionStore
from src.domains.telephony.models import PhoneCall, PhoneCallStatus
from src.domains.telephony.repository import TelephonyRepository
from src.domains.telephony.service import TelephonyService
from tests.fixtures.conversation_executions import redis_client as redis_client

pytestmark = pytest.mark.integration


def _call(user_id, *, minutes_old: int) -> dict:
    return {
        "user_id": user_id,
        "callee_display": "Marie",
        "callee_phone": "encrypted-number",
        "objective": "restaurant Saturday noon",
        "status": PhoneCallStatus.DIALING,
        "initiated_at": datetime.now(UTC) - timedelta(minutes=minutes_old),
    }


async def test_no_call_is_no_call_in_flight(async_session, test_user) -> None:
    assert await TelephonyService(async_session).call_in_flight(test_user.id) is False


async def test_a_dialing_call_is_in_flight(async_session, test_user) -> None:
    await TelephonyRepository(async_session).create(_call(test_user.id, minutes_old=1))
    await async_session.commit()
    assert await TelephonyService(async_session).call_in_flight(test_user.id) is True


async def test_a_call_a_lost_webhook_left_active_is_closed_not_obeyed(
    async_session, test_user
) -> None:
    stale = settings.telephony_stale_call_timeout_minutes + 1
    call = await TelephonyRepository(async_session).create(_call(test_user.id, minutes_old=stale))
    call_id = call.id
    await async_session.commit()

    assert await TelephonyService(async_session).call_in_flight(test_user.id) is False

    async_session.expire_all()
    status = await async_session.scalar(select(PhoneCall.status).where(PhoneCall.id == call_id))
    assert status == PhoneCallStatus.FAILED  # closed through the guard's own transition


async def test_an_awake_live_session_is_seen_a_sleeping_one_is_not(
    redis_client: Redis, monkeypatch: pytest.MonkeyPatch
) -> None:
    async def real_redis() -> Redis:
        return redis_client

    monkeypatch.setattr(activity, "get_redis_cache", real_redis)
    now = datetime.now(UTC)
    record = LiveSessionRecord(
        session_id=uuid4().hex,
        user_id=uuid4(),
        provider="gemini",
        model="fixture",
        run_id=uuid4().hex,
        started_at=now,
        expires_at=now + timedelta(minutes=10),
        token=uuid4().hex,
    )
    store = LiveSessionStore(redis_client)
    assert await activity.live_session_awake(record.user_id) is False

    assert await store.claim(record, ttl_seconds=600)
    assert await activity.live_session_awake(record.user_id) is True

    asleep = replace(record, standby_since=now)
    assert await store.rewrite(asleep, now=now)
    assert await activity.live_session_awake(record.user_id) is False
    await store.release(record.user_id, record.token)
