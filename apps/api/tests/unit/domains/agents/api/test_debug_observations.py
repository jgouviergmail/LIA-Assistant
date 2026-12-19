"""Observation doors authenticate before allocating diagnostic resources."""

from __future__ import annotations

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from typing import Literal
from unittest.mock import AsyncMock, Mock
from uuid import uuid4

import pytest
from fastapi import Response

from src.core.conversation_target import ConversationKind, ConversationRef
from src.core.debug_observation import jev_observation_scope
from src.core.exceptions import raise_not_found_or_unauthorized
from src.domains.agents.api import debug_router
from src.domains.agents.api.debug_schemas import ObservationRequest
from src.domains.users.models import User
from src.infrastructure.debug_observation.presence import Lease, PresenceStore

pytestmark = pytest.mark.unit


async def test_permission_denial_allocates_no_observer(monkeypatch: pytest.MonkeyPatch) -> None:
    user = User(id=uuid4(), is_active=True, is_superuser=False)
    factory = Mock(side_effect=AssertionError("Denied observation allocated a transport"))
    monkeypatch.setattr(debug_router, "can_read_debug", AsyncMock(return_value=False))
    monkeypatch.setattr(debug_router, "new_store", factory)
    with pytest.raises(Exception) as failure:
        await debug_router.create_observation(
            ObservationRequest(operation_id=uuid4()), Response(), user
        )
    assert getattr(failure.value, "status_code", None) == 403
    factory.assert_not_called()


@pytest.mark.parametrize("revoked", ["permission", "discussion"])
async def test_renewal_refusal_revokes_the_existing_lease(
    monkeypatch: pytest.MonkeyPatch,
    revoked: str,
) -> None:
    user = User(id=uuid4(), is_active=True, is_superuser=True)
    viewer = uuid4()
    lease = Lease(str(viewer), str(user.id), "private-capability", f"chat:{uuid4()}:3", True)
    store = Mock(spec=PresenceStore)
    store.authorize = AsyncMock(return_value=lease)
    store.change = AsyncMock(return_value="closed")
    monkeypatch.setattr(
        debug_router, "can_read_debug", AsyncMock(return_value=revoked != "permission")
    )

    async def missing(*_args: object) -> None:
        raise_not_found_or_unauthorized("conversation")

    monkeypatch.setattr(debug_router, "read_target", missing)
    with pytest.raises(Exception) as failure:
        await debug_router._authorized(store, user, viewer, lease.token)
    assert getattr(failure.value, "status_code", None) == (403 if revoked == "permission" else 404)
    store.change.assert_awaited_once_with(lease, "close")


@pytest.mark.parametrize("kind", ["chat", "jev"])
async def test_missing_scope_creates_no_capture(
    monkeypatch: pytest.MonkeyPatch, kind: Literal["chat", "jev"]
) -> None:
    """Both views follow a discussion: without one, neither reserves anything."""
    user = User(id=uuid4(), is_active=True, is_superuser=True)
    factory = Mock(side_effect=AssertionError("Missing discussion allocated a transport"))
    monkeypatch.setattr(debug_router, "can_read_debug", AsyncMock(return_value=True))
    monkeypatch.setattr(debug_router, "read_target", AsyncMock(return_value=None))
    monkeypatch.setattr(debug_router, "new_store", factory)
    with pytest.raises(Exception) as failure:
        await debug_router.create_observation(
            ObservationRequest(operation_id=uuid4(), kind=kind), Response(), user
        )
    assert getattr(failure.value, "status_code", None) == 404
    factory.assert_not_called()


async def test_a_jev_view_is_reserved_for_its_discussion(monkeypatch: pytest.MonkeyPatch) -> None:
    """The JEV view is the discussion's own lease, never the account's."""
    user = User(id=uuid4(), is_active=True, is_superuser=True)
    target = ConversationRef(user.id, uuid4(), ConversationKind.MAIN, 4, uuid4())
    store = Mock(spec=PresenceStore)
    store.reserve = AsyncMock(side_effect=lambda lease, _operation: lease)

    @asynccontextmanager
    async def control() -> AsyncIterator[PresenceStore]:
        yield store

    monkeypatch.setattr(debug_router, "can_read_debug", AsyncMock(return_value=True))
    monkeypatch.setattr(debug_router, "read_target", AsyncMock(return_value=target))
    monkeypatch.setattr(debug_router, "_store", control)
    reservation = await debug_router.create_observation(
        ObservationRequest(
            operation_id=uuid4(),
            kind="jev",
            conversation_id=target.id,
            conversation_revision=target.revision,
        ),
        Response(),
        user,
    )
    reserved = store.reserve.await_args.args[0]
    assert reserved.scope == jev_observation_scope(target.id, target.revision)
    assert (reservation.conversation_id, reservation.conversation_revision) == (target.id, 4)


async def test_a_lease_of_the_former_account_wide_jev_view_is_refused_and_closed(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A page opened before both views followed a discussion is told no, never a 500."""
    user = User(id=uuid4(), is_active=True, is_superuser=True)
    viewer = uuid4()
    lease = Lease(str(viewer), str(user.id), "private-capability", "jev", True)
    store = Mock(spec=PresenceStore)
    store.authorize = AsyncMock(return_value=lease)
    store.change = AsyncMock(return_value="closed")
    monkeypatch.setattr(debug_router, "can_read_debug", AsyncMock(return_value=True))
    with pytest.raises(Exception) as failure:
        await debug_router._authorized(store, user, viewer, lease.token)
    assert getattr(failure.value, "status_code", None) == 404
    store.change.assert_awaited_once_with(lease, "close")
