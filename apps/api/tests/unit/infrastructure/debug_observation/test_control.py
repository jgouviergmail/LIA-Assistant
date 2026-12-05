"""Dormancy is measured at the factory and I/O door, not inferred from output."""

from __future__ import annotations

import json
import os
from time import monotonic
from unittest.mock import AsyncMock, Mock

import pytest

from src.infrastructure.debug_observation.control import ObservationController
from src.infrastructure.debug_observation.presence import Presence

pytestmark = pytest.mark.unit


def test_hidden_or_expired_scope_does_not_call_factory_or_create_client() -> None:
    make_store = Mock(side_effect=AssertionError("Hidden observer attempted I/O"))
    controller = ObservationController(make_store)
    factory = Mock(side_effect=AssertionError("Hidden observer projected data"))
    for _ in range(10_000):
        assert not controller.capture("owner", "scope", factory)
    controller.presences["owner:viewer"] = Presence("owner", "scope", 1, monotonic() - 1, False)
    controller.index_scopes()
    assert not controller.capture("owner", "scope", factory)
    factory.assert_not_called()
    make_store.assert_not_called()


async def test_disposal_refuses_late_wakes_and_capture() -> None:
    make_store = Mock(side_effect=AssertionError("Disposed observer reopened"))
    controller = ObservationController(make_store)
    controller.presences["owner:viewer"] = Presence("owner", "scope", 1, monotonic() + 10, False)
    controller.index_scopes()
    await controller.stop()
    controller.wake()
    assert not controller.capture("owner", "scope", Mock())
    assert controller.task is None
    make_store.assert_not_called()


def test_projection_failure_never_escapes_into_the_business_caller() -> None:
    controller = ObservationController(Mock())
    controller.presences["owner:viewer"] = Presence("owner", "scope", 1, monotonic() + 10, False)
    controller.index_scopes()
    assert not controller.capture("owner", "scope", Mock(side_effect=ValueError("bad data")))
    assert controller.dropped == 1


def test_full_queue_refuses_factory_before_any_allocation() -> None:
    controller = ObservationController(Mock(), max_events=1)
    controller.presences["owner:viewer"] = Presence("owner", "scope", 1, monotonic() + 10, False)
    controller.index_scopes()
    assert controller.capture("owner", "scope", lambda: ('{"value":1}', "producer", 1))
    late = Mock(side_effect=AssertionError("Saturated queue allocated"))
    assert not controller.capture("owner", "scope", late)
    late.assert_not_called()


def test_admin_projection_requires_an_active_admin_viewer_before_copying() -> None:
    controller = ObservationController(Mock())
    controller.presences["owner:user"] = Presence("owner", "scope", 1, monotonic() + 10, False)
    controller.index_scopes()
    factory = Mock(return_value=("{}", "producer", 1))
    assert not controller.capture("owner", "scope", factory, admin_only=True)
    factory.assert_not_called()
    controller.presences["owner:admin"] = Presence("owner", "scope", 1, monotonic() + 10, True)
    controller.index_scopes()
    assert controller.capture("owner", "scope", factory, admin_only=True)


async def test_wake_on_cache_bus_precedes_self_pid_filter_and_never_awaits_diagnostics(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from src.infrastructure.cache import invalidation

    wake = Mock()
    reload = AsyncMock()
    monkeypatch.setattr(invalidation, "wake_observers", wake)
    monkeypatch.setattr(invalidation, "_registry", {"known": reload})
    await invalidation._handle_message(
        json.dumps({"kind": "observation_wake", "publisher_pid": os.getpid()})
    )
    wake.assert_called_once_with()
    reload.assert_not_awaited()
    await invalidation._handle_message(
        json.dumps({"cache_name": "known", "publisher_pid": os.getpid() + 1})
    )
    reload.assert_awaited_once_with()


async def test_failed_client_construction_is_contained_and_owner_can_sleep() -> None:
    controller = ObservationController(Mock(side_effect=ValueError("invalid transport")))
    controller.wake()
    task = controller.task
    assert task is not None
    await task
    assert controller.task is None
    assert not controller.scopes
    await controller.stop()


async def test_an_off_loop_producer_never_touches_the_owned_queue() -> None:
    import asyncio

    controller = ObservationController(Mock())
    controller.presences["owner:user"] = Presence("owner", "scope", 1, monotonic() + 10, False)
    controller.index_scopes()
    factory = Mock(return_value=("{}", "producer", 1))
    assert not await asyncio.to_thread(controller.capture, "owner", "scope", factory)
    factory.assert_not_called()
    assert controller.queue_size == 0


async def test_producer_freezes_before_the_slow_transport_and_never_awaits_it() -> None:
    import asyncio
    import inspect
    from contextlib import suppress

    from src.infrastructure.debug_observation.presence import PresenceStore

    controller = ObservationController(Mock())
    controller.presences["owner:viewer"] = Presence("owner", "scope", 1, monotonic() + 10, False)
    controller.index_scopes()
    entered, release = asyncio.Event(), asyncio.Event()
    delivered: list[str] = []

    async def transport(
        _viewer: object, _producer: str, _sequence: int, body: str, **_kw: object
    ) -> str:
        delivered.append(body)
        entered.set()
        await release.wait()
        return "1-0"

    store = Mock(spec=PresenceStore)
    store.emit = AsyncMock(side_effect=transport)
    payload = {"value": 1}
    accepted = controller.capture("owner", "scope", lambda: (json.dumps(payload), "p", 1))
    if inspect.iscoroutine(accepted):
        accepted.close()
    assert accepted is True, "The business producer must return synchronously"
    payload["value"] = 9
    drain = asyncio.create_task(controller._drain(store))
    try:
        await asyncio.wait_for(entered.wait(), 1)
        assert delivered == ['{"value": 1}'], "The queue must hold the original frozen value"
        second = controller.capture("owner", "scope", lambda: ('{"value":2}', "p", 2))
        if inspect.iscoroutine(second):
            second.close()
        assert second is True, "An unanswered Redis call cannot hold the next producer"
        assert not release.is_set()
    finally:
        release.set()
        drain.cancel()
        with suppress(asyncio.CancelledError):
            await drain
        await controller.stop()
