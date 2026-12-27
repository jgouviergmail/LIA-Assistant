"""The moment a worker starts to stop: ONE door, armed by the stop itself.

uvicorn stops a worker in two phases: it waits for the open connections, bounded by
``--timeout-graceful-shutdown``, THEN runs the lifespan shutdown. Whatever the lifespan
stops keeps running through the first phase, and a stream that never ends on its own (the
notifications SSE) holds that phase for its whole bound. Measured on production on
2026-12-26: two open notification streams held two workers for the full 20 seconds, uvicorn
then cancelled them (two ERROR lines each), and meanwhile a worker already stopping won the
scheduler's lease and started jobs, because ``pause_jobs()`` — written precisely so that a
dying worker never takes the jobs — only ran in the lifespan shutdown.

This module says « this worker is stopping » the moment it is decided, whatever decided it:

- a stop signal (``SIGTERM`` from Docker through the supervisor, ``SIGINT``): the handler
  uvicorn installs is chained, never replaced — it still decides the stop;
- the production launcher's ``Server.shutdown`` (``src.serve``), which also covers a worker
  recycled by ``--limit-max-requests``, where no signal is ever sent;
- a stop the server decided before the door was armed: uvicorn's handlers exist while the
  application imports, and a signal then only sets the server's ``should_exit``, read when
  arming.

What must not outlive the decision reads it here and nowhere else: the scheduler's election
(``on_draining``) and the streams that never end by themselves (``wait_until_draining``).
The state is the process's, one per worker; it never goes back: a worker that starts to
stop does stop.
"""

from __future__ import annotations

import asyncio
import os
import signal
import threading
from collections.abc import Callable
from types import FrameType
from typing import Any, Final

import structlog

from src.serve import on_shutdown

logger = structlog.get_logger(__name__)

#: The signals a server stops on; their handler is chained, never replaced.
_STOP_SIGNALS: Final[tuple[signal.Signals, ...]] = (signal.SIGTERM, signal.SIGINT)

#: Set on a handler this module installed, so arming twice never chains twice.
_CHAINED_MARK: Final[str] = "_lia_draining_chain"

_draining: bool = False
#: Whether the loop has run the announcement: a callback registered before it is run by it.
_announced: bool = False
_reason: str | None = None
_loop: asyncio.AbstractEventLoop | None = None
_event: asyncio.Event | None = None
_event_loop: asyncio.AbstractEventLoop | None = None
_callbacks: list[Callable[[], None]] = []


def arm_for_this_worker() -> None:
    """Bind the door to this worker's loop and to everything that can stop the worker.

    Called once, first thing in the lifespan startup, on the worker's loop and main thread:
    the stop handlers are uvicorn's by then (it installs them before the lifespan runs).
    """
    global _loop
    _loop = asyncio.get_running_loop()
    _chain_stop_signals()
    on_shutdown(_on_server_shutdown)


def begin_draining(reason: str) -> None:
    """Say that this worker starts to stop. Idempotent, signal-safe and thread-safe.

    Nothing here takes a lock or touches the loop's state directly: from a signal handler or
    another thread, the announcement is handed to the loop through ``call_soon_threadsafe``.

    Args:
        reason: What decided it (``sigterm``, ``sigint``, ``server_shutdown``), for the log.
    """
    global _draining, _reason
    if _draining:
        return
    _draining = True
    _reason = reason
    loop = _loop
    if loop is not None and not loop.is_closed():
        loop.call_soon_threadsafe(_announce)


def is_draining() -> bool:
    """Whether this worker has started to stop."""
    return _draining


def on_draining(callback: Callable[[], None]) -> None:
    """Have ``callback`` run on the loop, once, when this worker starts to stop.

    A callback registered after the stop began runs at once (on the loop, never inline in
    the caller's frame).

    Args:
        callback: A synchronous function; its failure is logged, never raised.
    """
    _callbacks.append(callback)
    loop = _loop
    # Before the announcement ran, the announcement runs it: scheduled here too, it would run
    # twice when registered between the stop and the loop's next turn.
    if _announced and loop is not None and not loop.is_closed():
        loop.call_soon_threadsafe(_run_callback, callback)


async def wait_until_draining() -> None:
    """Return when this worker starts to stop (at once if it already did)."""
    if _draining:
        return
    await _event_for_running_loop().wait()


def _on_server_shutdown() -> None:
    """The launcher's hook: uvicorn decided to stop this worker (signal or request limit)."""
    begin_draining("server_shutdown")


def _announce() -> None:
    """On the loop: wake whoever waits, then run the callbacks, each once."""
    global _announced
    _announced = True
    logger.info("worker_draining_started", reason=_reason, pid=os.getpid())
    _event_for_running_loop().set()
    for callback in tuple(_callbacks):
        _run_callback(callback)


def _run_callback(callback: Callable[[], None]) -> None:
    """Run one callback; a failure is said, and never stops the others or the stop."""
    try:
        callback()
    except Exception as error:
        logger.warning(
            "worker_draining_callback_failed",
            callback=getattr(callback, "__qualname__", type(callback).__name__),
            error_type=type(error).__name__,
        )


def _event_for_running_loop() -> asyncio.Event:
    """The event of the running loop: an ``asyncio.Event`` belongs to one loop.

    Returns:
        The event, set already when the stop began before it was made.
    """
    global _event, _event_loop
    loop = asyncio.get_running_loop()
    if _event is None or _event_loop is not loop:
        _event = asyncio.Event()
        _event_loop = loop
        if _draining:
            _event.set()
    return _event


def _chain_stop_signals() -> None:
    """Put this door in front of the server's own stop handlers, which still decide the stop.

    A signal whose handler is not a callable (the default action, ignored) is left alone:
    nothing here may change how the process reacts to a signal, only learn of it. A stop
    the server decided before this door existed is read from the server itself
    (:func:`_stop_already_decided`): the door opens at once.
    """
    if threading.current_thread() is not threading.main_thread():
        return
    for stop_signal in _STOP_SIGNALS:
        previous = signal.getsignal(stop_signal)
        if not callable(previous) or getattr(previous, _CHAINED_MARK, False):
            continue
        signal.signal(stop_signal, _chained(previous))
        if _stop_already_decided(previous):
            begin_draining("stop_before_arming")


def _stop_already_decided(handler: object) -> bool:
    """Whether the server whose stop handler this is decided to stop before the door existed.

    uvicorn installs its stop handlers (``Server.handle_exit``) before it imports the
    application, which takes tens of seconds: a signal received meanwhile only sets the
    server's ``should_exit``, and the worker goes on starting, the scheduler's election
    included. Measured in dev on 2026-12-26: two reloads asked during a start, and each time
    a job the election had started was cancelled by the stop that followed.

    Args:
        handler: The stop handler in place before this door's.

    Returns:
        True when it is a server's bound handler and that server already says it stops.
    """
    server = getattr(handler, "__self__", None)
    return getattr(server, "should_exit", False) is True


def _chained(
    previous: Callable[[int, FrameType | None], Any],
) -> Callable[[int, FrameType | None], None]:
    """A stop handler that says the stop began, then lets the previous handler decide it.

    Args:
        previous: The handler in place (uvicorn's ``Server.handle_exit`` under a server).

    Returns:
        The handler to install in its place.
    """

    def handler(signum: int, frame: FrameType | None) -> None:
        begin_draining(signal.Signals(signum).name.lower())
        previous(signum, frame)

    setattr(handler, _CHAINED_MARK, True)
    return handler


__all__ = [
    "arm_for_this_worker",
    "begin_draining",
    "is_draining",
    "on_draining",
    "wait_until_draining",
]
