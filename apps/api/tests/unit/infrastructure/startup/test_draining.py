"""The drain door: a worker says it starts to stop the moment the stop is decided.

Production, 2026-12-26: two notification streams held two workers for uvicorn's whole
graceful bound (20 s), then were cancelled (four ERROR lines), and meanwhile a worker
already stopping won the scheduler's lease and started jobs — because the elector's
``pause_jobs()`` only ran in the lifespan shutdown, after that wait. These tests pin the
door both ends read: armed by the stop signal (chained, never replacing uvicorn's handler)
and by the launcher's server, announced once on the loop, from any thread.
"""

from __future__ import annotations

import ast
import asyncio
import inspect
import signal
import threading
from collections.abc import Callable
from typing import Any

import pytest

from src import main, serve
from src.infrastructure.startup import draining, schedulers

pytestmark = pytest.mark.unit


@pytest.fixture(autouse=True)
def _fresh_door(monkeypatch: pytest.MonkeyPatch) -> None:
    """Each test starts with a worker that is not stopping and has no listener."""
    monkeypatch.setattr(draining, "_draining", False)
    monkeypatch.setattr(draining, "_announced", False)
    monkeypatch.setattr(draining, "_reason", None)
    monkeypatch.setattr(draining, "_loop", None)
    monkeypatch.setattr(draining, "_event", None)
    monkeypatch.setattr(draining, "_event_loop", None)
    monkeypatch.setattr(draining, "_callbacks", [])
    monkeypatch.setattr(serve, "_SHUTDOWN_HOOKS", [])


async def _bind_loop(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(draining, "_loop", asyncio.get_running_loop())


async def _let_the_loop_run() -> None:
    for _ in range(3):
        await asyncio.sleep(0)


class TestTheAnnouncement:
    async def test_callbacks_run_once_on_the_loop_however_often_the_stop_is_said(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        await _bind_loop(monkeypatch)
        calls: list[str] = []
        draining.on_draining(lambda: calls.append("pause"))

        draining.begin_draining("sigterm")
        draining.begin_draining("server_shutdown")
        assert calls == []  # handed to the loop, never run inline in the signal's frame
        await _let_the_loop_run()

        assert calls == ["pause"]
        assert draining.is_draining() is True

    async def test_a_waiter_returns_when_the_stop_begins(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        await _bind_loop(monkeypatch)
        waiter = asyncio.create_task(draining.wait_until_draining())
        await _let_the_loop_run()
        assert not waiter.done()

        draining.begin_draining("sigterm")

        await asyncio.wait_for(waiter, timeout=1.0)

    async def test_a_waiter_that_comes_late_returns_at_once(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        await _bind_loop(monkeypatch)
        draining.begin_draining("sigterm")
        await _let_the_loop_run()

        await asyncio.wait_for(draining.wait_until_draining(), timeout=0.1)

    async def test_a_callback_registered_after_the_stop_still_runs(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        await _bind_loop(monkeypatch)
        draining.begin_draining("sigterm")
        await _let_the_loop_run()
        calls: list[str] = []

        draining.on_draining(lambda: calls.append("late"))
        await _let_the_loop_run()

        assert calls == ["late"]

    async def test_a_callback_registered_before_the_loop_announces_runs_once(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """Registered between the stop (a signal) and the loop's next turn, it is run by
        the announcement alone, never also on its own."""
        await _bind_loop(monkeypatch)
        calls: list[str] = []

        draining.begin_draining("sigterm")
        draining.on_draining(lambda: calls.append("between"))
        await _let_the_loop_run()

        assert calls == ["between"]

    async def test_a_failing_callback_never_stops_the_others(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        await _bind_loop(monkeypatch)
        calls: list[str] = []

        def broken() -> None:
            raise RuntimeError("boom")

        draining.on_draining(broken)
        draining.on_draining(lambda: calls.append("second"))

        draining.begin_draining("sigterm")
        await _let_the_loop_run()

        assert calls == ["second"]

    async def test_the_stop_said_from_another_thread_reaches_the_loop(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        await _bind_loop(monkeypatch)
        waiter = asyncio.create_task(draining.wait_until_draining())
        await _let_the_loop_run()

        thread = threading.Thread(target=draining.begin_draining, args=("sigterm",))
        thread.start()
        thread.join()

        await asyncio.wait_for(waiter, timeout=1.0)

    def test_without_a_loop_the_state_is_still_said(self) -> None:
        draining.begin_draining("sigterm")

        assert draining.is_draining() is True


class _Signals:
    """Stands in for the process's signal table: nothing real is touched."""

    def __init__(self, handlers: dict[int, Any]) -> None:
        self.handlers = handlers

    def getsignal(self, signum: int) -> Any:
        return self.handlers.get(signum, signal.SIG_DFL)

    def signal(self, signum: int, handler: Any) -> Any:
        previous = self.handlers.get(signum)
        self.handlers[signum] = handler
        return previous


class _Server:
    """Stands in for uvicorn's server: its stop handler is a bound method of it."""

    def __init__(self, *, should_exit: bool) -> None:
        self.should_exit = should_exit

    def handle_exit(self, signum: int, frame: Any) -> None:
        self.should_exit = True


class TestTheStopSignal:
    def _install(self, monkeypatch: pytest.MonkeyPatch, handlers: dict[int, Any]) -> _Signals:
        table = _Signals(handlers)
        monkeypatch.setattr(signal, "getsignal", table.getsignal)
        monkeypatch.setattr(signal, "signal", table.signal)
        return table

    async def test_the_servers_handler_is_chained_and_still_decides_the_stop(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        decided: list[tuple[int, object]] = []

        def uvicorn_handle_exit(signum: int, frame: object) -> None:
            decided.append((signum, frame))

        table = self._install(monkeypatch, {signal.SIGTERM: uvicorn_handle_exit})

        draining.arm_for_this_worker()
        chained: Callable[[int, object], None] = table.handlers[signal.SIGTERM]
        chained(signal.SIGTERM, None)

        assert decided == [(signal.SIGTERM, None)]
        assert draining.is_draining() is True
        assert draining._reason == "sigterm"

    async def test_a_signal_nobody_handles_is_left_alone(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        table = self._install(monkeypatch, {signal.SIGTERM: signal.SIG_DFL})

        draining.arm_for_this_worker()

        assert table.handlers[signal.SIGTERM] is signal.SIG_DFL

    async def test_a_stop_decided_before_arming_opens_the_door_at_once(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """uvicorn's handlers exist while the application imports: a signal then only sets
        the server's ``should_exit`` (measured in dev on 2026-12-26: the election started a
        job in a worker already stopping, and its stop cancelled it)."""
        server = _Server(should_exit=True)
        self._install(monkeypatch, {signal.SIGTERM: server.handle_exit})

        draining.arm_for_this_worker()
        await _let_the_loop_run()

        assert draining.is_draining() is True
        assert draining._reason == "stop_before_arming"

    async def test_a_server_still_serving_leaves_the_door_closed(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        server = _Server(should_exit=False)
        self._install(monkeypatch, {signal.SIGTERM: server.handle_exit})

        draining.arm_for_this_worker()
        await _let_the_loop_run()

        assert draining.is_draining() is False

    async def test_arming_twice_never_chains_twice(self, monkeypatch: pytest.MonkeyPatch) -> None:
        decided: list[int] = []
        table = self._install(
            monkeypatch, {signal.SIGTERM: lambda signum, frame: decided.append(signum)}
        )

        draining.arm_for_this_worker()
        once = table.handlers[signal.SIGTERM]
        draining.arm_for_this_worker()

        assert table.handlers[signal.SIGTERM] is once
        assert serve._SHUTDOWN_HOOKS == [draining._on_server_shutdown]

    async def test_the_launchers_server_says_it_too(self, monkeypatch: pytest.MonkeyPatch) -> None:
        self._install(monkeypatch, {})
        draining.arm_for_this_worker()

        for hook in serve._SHUTDOWN_HOOKS:
            hook()

        assert draining.is_draining() is True
        assert draining._reason == "server_shutdown"


def _calls_in(function: Callable[..., object]) -> list[ast.Call]:
    tree = ast.parse(inspect.getsource(function))
    return [node for node in ast.walk(tree) if isinstance(node, ast.Call)]


class TestTheWiring:
    def test_the_lifespan_arms_the_door_before_anything_can_stop_or_schedule(self) -> None:
        lines: dict[str, int] = {}
        for call in _calls_in(main.lifespan):
            if isinstance(call.func, ast.Attribute):
                name = call.func.attr
                lines[name] = min(lines.get(name, call.lineno), call.lineno)

        assert lines["arm_for_this_worker"] < lines["init_scheduler"]
        assert lines["arm_for_this_worker"] < lines["start_metrics_server"]

    def test_the_scheduler_election_pauses_the_moment_the_stop_is_decided(self) -> None:
        registrations = [
            call
            for call in _calls_in(schedulers.init_scheduler)
            if isinstance(call.func, ast.Name) and call.func.id == "on_draining"
        ]

        assert len(registrations) == 1
        (argument,) = registrations[0].args
        assert isinstance(argument, ast.Attribute) and argument.attr == "pause_jobs"
