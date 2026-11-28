"""Malformed purposes and private content cannot enter ordinary Live storage."""

import json
from dataclasses import replace
from datetime import UTC, datetime, timedelta
from unittest.mock import AsyncMock
from uuid import uuid4

import pytest
from redis.asyncio import Redis
from sqlalchemy.ext.asyncio import AsyncSession

from src.core.conversation_execution import ExecutionRevoked, TrainingLiveTarget
from src.core.training import TrainingFeature
from src.domains.live.errors import LiveRefusedError
from src.domains.live.schemas import (
    LiveEndRequest,
    LiveOfferRequest,
    LiveStandbyRequest,
    LiveToolCallRequest,
    LiveTurnRequest,
    LiveWakeRequest,
)
from src.domains.live.service import LiveService
from src.domains.live.session_store import LiveSessionRecord, LiveSessionStore
from src.domains.users.models import User

pytestmark = pytest.mark.unit


def _training() -> LiveSessionRecord:
    """A complete server-owned generation, containing no rehearsal words."""
    owner = uuid4()
    return LiveSessionRecord(
        session_id=uuid4().hex,
        user_id=owner,
        provider="gemini",
        model="fixture",
        run_id=uuid4().hex,
        started_at=datetime.now(UTC),
        expires_at=datetime.now(UTC) + timedelta(minutes=5),
        token=uuid4().hex,
        mode="direct",
        purpose="training",
        lia_activity_id=uuid4(),
        training=TrainingLiveTarget(owner, TrainingFeature.THEATRE, uuid4(), 3, 1, 2, None, 4),
    )


def test_training_binding_round_trips_every_coordinate_and_rejects_prose() -> None:
    record = _training()
    assert LiveSessionRecord.from_json(record.to_json()) == record
    bound = replace(record, training_setup_digest="a" * 64)
    assert LiveSessionRecord.from_json(bound.to_json()) == bound
    with pytest.raises(ValueError):
        replace(record, training_setup_digest="Fictional secret")
    with pytest.raises(ValueError):
        replace(bound, purpose="ordinary", training=None, lia_activity_id=None)
    with pytest.raises(ValueError):
        replace(record, setup_inputs={"system_instruction": "Fictional secret"})
    with pytest.raises(ValueError):
        replace(record, lia_conversation_id=uuid4())
    with pytest.raises(ValueError):
        replace(record, mode="delegated")


@pytest.mark.parametrize(
    "mutation",
    ["missing_purpose", "unknown_purpose", "boolean_generation", "missing_target", "extra_words"],
)
def test_unrecognized_binding_never_falls_back_to_ordinary(mutation: str) -> None:
    data = json.loads(_training().to_json())
    if mutation == "missing_purpose":
        del data["purpose"]
    elif mutation == "unknown_purpose":
        data["purpose"] = "future"
    elif mutation == "boolean_generation":
        data["training"]["generation"] = True
    elif mutation == "missing_target":
        data["training"] = None
    else:
        data["training"]["context"] = "Fictional secret"
    with pytest.raises(ValueError):
        LiveSessionRecord.from_json(json.dumps(data))


def test_only_recognized_old_ordinary_shape_accepts_an_absent_purpose() -> None:
    ordinary = replace(_training(), purpose="ordinary", training=None, lia_activity_id=None)
    data = json.loads(ordinary.to_json())
    del data["purpose"], data["training"]
    assert LiveSessionRecord.from_json(json.dumps(data)) == ordinary


async def test_private_session_cannot_append_read_or_drain_ordinary_words() -> None:
    # Every refusal precedes Redis; the unit network guard would catch any access.
    async with Redis(host="127.0.0.1", port=1, db=15) as redis:
        store = LiveSessionStore(redis)
        record = _training()
        with pytest.raises(ExecutionRevoked):
            await store.append_turns(
                record, [("user", "Fictional words")], ttl_seconds=60, max_rows=2
            )
        with pytest.raises(ExecutionRevoked):
            await store.turns(record)
        with pytest.raises(ExecutionRevoked):
            await store.drain_turns(record, max_rows=2)
        with pytest.raises(ExecutionRevoked):
            await store.relays(record)


@pytest.mark.parametrize(
    "door", ["credential", "offer", "extend", "turn", "tool", "end", "standby", "wake"]
)
async def test_every_ordinary_door_refuses_private_purpose_before_effects(
    door: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    record = _training()
    user = User(id=record.user_id)
    store = AsyncMock(spec=LiveSessionStore)
    store.get.return_value = record

    async def read_store(self: LiveService) -> LiveSessionStore:
        return store

    monkeypatch.setattr(LiveService, "_store", read_store)
    service = LiveService(AsyncMock(spec=AsyncSession))
    session = record.session_id
    with pytest.raises(LiveRefusedError) as refused:
        match door:
            case "credential":
                await service.renew_credential(user, session, language="en")
            case "offer":
                await service.exchange_offer(
                    user,
                    session,
                    LiveOfferRequest(credential="synthetic", sdp="synthetic test offer"),
                    language="en",
                )
            case "extend":
                await service.extend(user, session, language="en")
            case "turn":
                await service.archive_turn(
                    user,
                    session,
                    LiveTurnRequest(
                        user_text="Fictional words",
                        started_at=record.started_at,
                        ended_at=record.started_at,
                    ),
                    language="en",
                )
            case "tool":
                await service.run_tool(
                    user,
                    session,
                    LiveToolCallRequest(name="search_contacts_tool", arguments={}),
                    language="en",
                    timezone="UTC",
                    display_name="Synthetic",
                )
            case "end":
                await service.end(user, session, LiveEndRequest(outcome="ended"), language="en")
            case "standby":
                await service.standby(
                    user, session, LiveStandbyRequest(reason="manual"), language="en"
                )
            case "wake":
                await service.wake(
                    user,
                    session,
                    LiveWakeRequest(reason="manual"),
                    language="en",
                    timezone="UTC",
                    display_name="Synthetic",
                )
    assert refused.value.code == "session_not_found"
    store.append_turns.assert_not_awaited()
    store.extend.assert_not_awaited()
    store.consume_tool_budget.assert_not_awaited()
