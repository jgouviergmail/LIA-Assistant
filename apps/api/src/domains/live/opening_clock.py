"""The clock of ONE live opening: how long each phase took before the person could speak.

Latency lot 0 (2026-12-16): an opening — a start, a wake, a reconnection, an
offer exchange — is timed phase by phase on a monotonic clock, then reported
ONCE: an INFO line of facts (milliseconds per phase, never a word of the
setup) and, for an opening that succeeded, one histogram observation per
phase. A refused opening stops part-way: its phases would drag every quantile
towards the refusal's speed, so it is logged and never observed.

The time between two phases belongs to no phase; ``total`` spans the whole
opening, from the clock's creation to its report.
"""

from __future__ import annotations

import time
from collections.abc import Awaitable, Callable, Iterator
from contextlib import AbstractContextManager, contextmanager, nullcontext
from typing import TYPE_CHECKING, Final, Literal, TypeVar

import structlog

from src.domains.live.providers import AgentSyncing
from src.infrastructure.observability.metrics_live import live_opening_phase_seconds

if TYPE_CHECKING:
    from src.domains.live.providers import LiveProvider

logger = structlog.get_logger(__name__)

#: Which door opened the connection.
OpeningPath = Literal["start", "wake", "reconnect", "offer"]

#: The phases an opening goes through, in the order a start meets them.
OpeningPhase = Literal[
    "admit",
    "retire",
    "reserve",
    "credential",
    "render",
    "agent_sync",
    "claim",
    "mint",
    "finish",
    "offer_exchange",
]

#: How an opening ended: only an ``ok`` one is observed in the histogram.
OpeningOutcome = Literal["ok", "refused"]

#: The label of the span of the whole opening.
TOTAL_PHASE: Final = "total"

T = TypeVar("T")


class OpeningClock:
    """Times the phases of one live opening and reports them once.

    Args:
        path: The door the opening went through.
        now: The monotonic clock (a seam the tests drive).
    """

    def __init__(self, path: OpeningPath, *, now: Callable[[], float] = time.monotonic) -> None:
        self._path: OpeningPath = path
        self._now = now
        self._started = now()
        self._phases: dict[str, float] = {}
        self._reported = False

    @contextmanager
    def phase(self, name: OpeningPhase) -> Iterator[None]:
        """Measure the body as ``name``, accumulated when the phase comes back, raised or not."""
        started = self._now()
        try:
            yield
        finally:
            self._phases[name] = self._phases.get(name, 0.0) + (self._now() - started)

    async def timed(self, name: OpeningPhase | None, awaitable: Awaitable[T]) -> T:
        """Await ``awaitable`` as the phase ``name``; untimed when ``name`` is None."""
        if name is None:
            return await awaitable
        with self.phase(name):
            return await awaitable

    def finish(self, *, provider: str, mode: str, outcome: OpeningOutcome) -> dict[str, int]:
        """Report the opening once: the log line always, the histogram for a success.

        Args:
            provider: The session's provider id, or ``none`` when none was resolved.
            mode: ``delegated`` or ``direct``.
            outcome: ``ok`` when the opening returned its credential, else ``refused``.

        Returns:
            The milliseconds per phase, ``total`` included — empty on a second report.
        """
        if self._reported:
            return {}
        self._reported = True
        seconds = {**self._phases, TOTAL_PHASE: self._now() - self._started}
        if outcome == "ok":
            for phase, value in seconds.items():
                live_opening_phase_seconds.labels(
                    provider=provider, mode=mode, path=self._path, phase=phase
                ).observe(value)
        milliseconds = {phase: round(value * 1000) for phase, value in seconds.items()}
        logger.info(
            "live_opening_timed",
            path=self._path,
            provider=provider,
            mode=mode,
            outcome=outcome,
            phases_ms=milliseconds,
        )
        return milliseconds


def agent_phase_name(provider: LiveProvider) -> OpeningPhase | None:
    """``agent_sync`` for an agent-bound provider; None — nothing measured — for any other.

    The engine read and the agent's preparation are the vendor's share of the
    opening on a provider that holds the person's agent; elsewhere both are
    local, and an always-empty phase would only add series.
    """
    return "agent_sync" if isinstance(provider, AgentSyncing) else None


def agent_phase(clock: OpeningClock, provider: LiveProvider) -> AbstractContextManager[None]:
    """The agent phase as a block (:func:`agent_phase_name`)."""
    name = agent_phase_name(provider)
    return clock.phase(name) if name is not None else nullcontext()


__all__ = [
    "TOTAL_PHASE",
    "OpeningClock",
    "agent_phase",
    "agent_phase_name",
    "OpeningOutcome",
    "OpeningPath",
    "OpeningPhase",
]
