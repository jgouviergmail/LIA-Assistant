"""Observation doors authenticate before allocating diagnostic resources."""

from __future__ import annotations

from unittest.mock import AsyncMock, Mock
from uuid import uuid4

import pytest
from fastapi import Response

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


async def test_missing_scope_creates_no_capture(monkeypatch: pytest.MonkeyPatch) -> None:
    user = User(id=uuid4(), is_active=True, is_superuser=True)
    factory = Mock(side_effect=AssertionError("Missing discussion allocated a transport"))
    monkeypatch.setattr(debug_router, "can_read_debug", AsyncMock(return_value=True))
    monkeypatch.setattr(debug_router, "read_target", AsyncMock(return_value=None))
    monkeypatch.setattr(debug_router, "new_store", factory)
    with pytest.raises(Exception) as failure:
        await debug_router.create_observation(
            ObservationRequest(operation_id=uuid4()), Response(), user
        )
    assert getattr(failure.value, "status_code", None) == 404
    factory.assert_not_called()
