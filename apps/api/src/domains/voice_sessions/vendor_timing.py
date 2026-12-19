"""How a request to a voice vendor's agents API is sent: timed, and a slow read sent twice.

Latency lot (2026-12-16): the agent's preparation weighed 1.5 to 2.2 seconds of a
Live opening on the two agent-bound vendors, and nothing said how many requests it
made nor which one waited. Every request of their clients is logged once, as facts:
the vendor, the route (``operation_label``: a placeholder for every resource, never
an id a person owns), the status — None when the answer was lost — and the
milliseconds.

What those logs then showed (2026-12-17, 9 starts): about one request in fifty
waits 2 to 2.6 s for an answer that usually takes 0.2 s, at BOTH vendors — and a
Fish Audio start reads 74 tools, so three starts in four waited on one. The
connection is not why: 640 DNS, TCP and TLS setups from the API container never
took over 60 ms. So a READ still unanswered after
``VOICE_VENDOR_READ_HEDGE_AFTER_SECONDS`` is sent a second time and the first
answer wins, the other cancelled (:func:`send_to_vendor`). Only a safe method is
ever sent twice (``request_outcome.SAFE_METHODS``): a read asks nothing of the
vendor, a write is sent once, whatever it waits.
"""

from __future__ import annotations

import asyncio
import time
from collections.abc import Awaitable, Callable
from typing import Literal

import httpx
import structlog

from src.core.constants import VOICE_VENDOR_READ_HEDGE_AFTER_SECONDS
from src.domains.connectors.clients.operation_label import operation_label
from src.infrastructure.utils.request_outcome import SAFE_METHODS

logger = structlog.get_logger(__name__)

#: The vendors whose agents API clients report here.
VoiceVendor = Literal["fishaudio", "elevenlabs"]

#: One sending of a request: a factory, so a read can be sent again.
Send = Callable[[], Awaitable[httpx.Response]]


def log_vendor_request(
    vendor: VoiceVendor,
    method: str,
    path: str,
    status_code: int | None,
    started: float,
    *,
    cancelled: bool = False,
) -> None:
    """Log one vendor request: its route, its status, how long it took.

    Args:
        vendor: The vendor the request went to.
        method: The HTTP method.
        path: The request path (its resources are replaced by placeholders).
        status_code: The answer's status, or None when no answer came.
        started: ``time.monotonic()`` when the request left.
        cancelled: The sending was withdrawn before its answer — its twin
            answered first, or its caller gave up: no answer, yet none lost.
    """
    logger.info(
        "voice_vendor_request_timed",
        vendor=vendor,
        operation=operation_label(method, path),
        status_code=status_code,
        duration_ms=round((time.monotonic() - started) * 1000),
        cancelled=cancelled,
    )


async def _timed(vendor: VoiceVendor, method: str, path: str, send: Send) -> httpx.Response:
    started = time.monotonic()
    status_code: int | None = None
    cancelled = False
    try:
        response = await send()
        status_code = response.status_code
        return response
    except asyncio.CancelledError:
        cancelled = True
        raise
    finally:
        log_vendor_request(vendor, method, path, status_code, started, cancelled=cancelled)


async def _first_answer(
    attempts: list[asyncio.Task[httpx.Response]],
) -> tuple[int, httpx.Response]:
    """The first attempt that got an answer, by its index — any status.

    Raises:
        httpx.RequestError: The original's failure, as itself, when none answered.
    """
    pending: set[asyncio.Task[httpx.Response]] = set(attempts)
    while pending:
        done, pending = await asyncio.wait(pending, return_when=asyncio.FIRST_COMPLETED)
        for attempt in sorted(done, key=attempts.index):
            if attempt.exception() is None:
                return attempts.index(attempt), attempt.result()
    return 0, attempts[0].result()  # raises: every attempt failed


async def send_to_vendor(vendor: VoiceVendor, method: str, path: str, send: Send) -> httpx.Response:
    """Send a request, timed; a read still unanswered after the hedge delay goes twice.

    The first ANSWER wins, whatever its status (a refusal is an answer); an
    attempt that failed without one waits for the other. When neither answered,
    the original's failure is raised as itself. No attempt outlives the call.

    Args:
        vendor: The vendor the request goes to.
        method: The HTTP method; only a safe one is ever sent twice.
        path: The request path, for the timing log.
        send: Sends the request once and returns the vendor's response.

    Returns:
        The vendor's response.

    Raises:
        httpx.RequestError: When no attempt got an answer.
    """
    if method.upper() not in SAFE_METHODS:
        return await _timed(vendor, method, path, send)
    attempts = [asyncio.ensure_future(_timed(vendor, method, path, send))]
    try:
        done, _ = await asyncio.wait(attempts, timeout=VOICE_VENDOR_READ_HEDGE_AFTER_SECONDS)
        if not done:
            attempts.append(asyncio.ensure_future(_timed(vendor, method, path, send)))
        winner, answer = await _first_answer(attempts)
        if len(attempts) > 1:
            logger.info(
                "voice_vendor_read_hedged",
                vendor=vendor,
                operation=operation_label(method, path),
                winner="hedge" if winner else "original",
            )
        return answer
    finally:
        for attempt in attempts:
            attempt.cancel()
        await asyncio.gather(*attempts, return_exceptions=True)


__all__ = ["Send", "VoiceVendor", "log_vendor_request", "send_to_vendor"]
