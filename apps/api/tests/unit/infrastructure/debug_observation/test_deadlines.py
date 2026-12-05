"""Late network answers and repeated versions cannot renew local capture authority."""

from __future__ import annotations

from unittest.mock import AsyncMock, Mock

import pytest
from redis.asyncio import Redis

from src.infrastructure.debug_observation import presence
from src.infrastructure.debug_observation.control import ObservationController
from src.infrastructure.debug_observation.presence import Presence, PresenceStore

pytestmark = pytest.mark.unit


async def test_response_delivered_after_its_remaining_ttl_is_inactive(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    clock = iter([100.0, 102.0])
    monkeypatch.setattr(presence, "monotonic", lambda: next(clock))
    client = Mock(spec=Redis)
    client.eval = AsyncMock(
        return_value='{"owner":"o","scope":"s","version":1,"admin":false,"ttl":1000}'
    )
    assert await PresenceStore(client).read("o:v") is None


async def test_old_version_does_not_move_a_mirrors_deadline() -> None:
    owner = ObservationController(Mock())
    old = Presence("o", "s", 3, 10.0, False)
    owner.presences["o:v"] = old
    store = Mock(spec=PresenceStore)
    store.read = AsyncMock(return_value=Presence("o", "s", 3, 20.0, False))
    await owner._refresh(store, "o:v")
    assert owner.presences["o:v"] is old
    store.read.return_value = Presence("o", "s", 4, 20.0, False)
    await owner._refresh(store, "o:v")
    assert owner.presences["o:v"].deadline == 20.0
    store.read.return_value = None
    await owner._refresh(store, "o:v")
    assert not owner.presences


async def test_scope_losses_do_not_cross_accounts() -> None:
    owner = ObservationController(Mock())
    owner._drop(("first", "chat"))
    owner._drop(("first", "chat"))
    owner._drop(("second", "chat"))
    assert owner._take() == (("first", "chat"), None, 2)
    assert owner._take() == (("second", "chat"), None, 1)
    assert not owner.ready.is_set()
