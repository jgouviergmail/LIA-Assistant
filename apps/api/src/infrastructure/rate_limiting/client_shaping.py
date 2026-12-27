"""A client's calls paced in the window its provider counts in, learned when the provider says it.

A provider that limits a key per SECOND refuses the third call of a burst whatever the
minute holds. The API-key clients used to count their « per second » setting over a
60-second window (``max_calls = rate × 60``): a 20-per-second setting admitted 1 200 calls
in the same instant, so it never shaped a burst, and a person's key on a one-per-second
plan drew a 429 from every parallel search of a turn (production, 2026-12-26: eight 429s,
two in the same second, each waited out and re-sent). This module is the burst shaper
(ADR-254's doctrine, ADR-108 amendment 2026-12-26):

- the window is the provider's: the setting's rate over one second, or — once the provider
  has said it in a ``RateLimit-Policy`` / ``X-RateLimit-Policy`` header — the shortest
  window it states for THIS key, remembered for the key in Redis;
- it waits for the slot the window frees, never longer than its budget: a shaper, never a
  gate, the provider's own 429 handling stays the net behind it;
- it composes the one sliding window there is (``RedisRateLimiter.acquire_slot``); Redis
  failing raises to the caller, which falls back to its own local pacing.
"""

from __future__ import annotations

import asyncio
import math
import re
import time
from collections.abc import Mapping
from dataclasses import dataclass
from typing import Final

import structlog

from src.core.constants import CLIENT_LEARNED_WINDOW_TTL_SECONDS
from src.infrastructure.rate_limiting.redis_limiter import get_rate_limiter

logger = structlog.get_logger(__name__)

#: The headers a provider states its windows in (IETF ``RateLimit-Policy``, and the
#: ``X-`` spelling Brave and others send): ``quota;w=seconds`` items, comma-separated.
POLICY_HEADERS: Final[tuple[str, ...]] = ("ratelimit-policy", "x-ratelimit-policy")

_WINDOW_PARAMETER: Final = re.compile(r"^\s*w\s*=\s*(\d+)\s*$")
_QUOTA_PARAMETER: Final = re.compile(r"^\s*q\s*=\s*(\d+)\s*$")
_BARE_QUOTA: Final = re.compile(r"^\s*(\d+)\s*$")


@dataclass(frozen=True)
class CallWindow:
    """At most ``calls`` calls in any ``seconds``-second window.

    Attributes:
        calls: Calls the window admits, at least one.
        seconds: The window's width, at least one second.
    """

    calls: int
    seconds: int

    @classmethod
    def per_second(cls, rate: float) -> CallWindow:
        """The window a rate per second means, in whole calls and whole seconds.

        Args:
            rate: Calls per second, fractional for a slow provider (0.5 → one per 2 s).

        Returns:
            ``(floor(rate), 1)`` from one call per second up, else one call per
            ``ceil(1 / rate)`` seconds.
        """
        if rate >= 1:
            return cls(calls=math.floor(rate), seconds=1)
        return cls(calls=1, seconds=max(1, math.ceil(1 / max(rate, 1e-6))))

    def tighter(self, other: CallWindow | None) -> CallWindow:
        """The stricter of two windows, compared by their rate.

        Args:
            other: Another window, or ``None``.

        Returns:
            This window when ``other`` is ``None`` or looser.
        """
        if other is None:
            return self
        return other if other.calls / other.seconds < self.calls / self.seconds else self

    def encoded(self) -> str:
        """The window as it is remembered: ``calls/seconds``."""
        return f"{self.calls}/{self.seconds}"

    @classmethod
    def decoded(cls, raw: str | bytes | None) -> CallWindow | None:
        """A remembered window, or ``None`` for nothing readable.

        Args:
            raw: What :meth:`encoded` wrote.

        Returns:
            The window, or ``None``.
        """
        if raw is None:
            return None
        text = raw.decode() if isinstance(raw, bytes) else raw
        calls, _, seconds = text.partition("/")
        if not (calls.isdigit() and seconds.isdigit()):
            return None
        window = cls(calls=int(calls), seconds=int(seconds))
        return window if window.calls >= 1 and window.seconds >= 1 else None


def window_from_policy(header: str | None) -> CallWindow | None:
    """The shortest window a provider's policy header states.

    ``1;w=1, 15000;w=2592000`` (Brave: one per second, 15 000 per 30 days) gives one call
    per second; an item with no ``w`` names no window and is left out, as is anything
    unreadable — a header nobody can read changes nothing.

    Args:
        header: The ``RateLimit-Policy`` / ``X-RateLimit-Policy`` value, or ``None``.

    Returns:
        The window of the shortest width stated, or ``None``.
    """
    if not isinstance(header, str) or not header:
        return None
    windows: list[CallWindow] = []
    for item in header.split(","):
        quota: int | None = None
        seconds: int | None = None
        for part in item.split(";"):
            if (match := _WINDOW_PARAMETER.match(part)) is not None:
                seconds = int(match.group(1))
            elif (match := _QUOTA_PARAMETER.match(part) or _BARE_QUOTA.match(part)) is not None:
                quota = int(match.group(1))
        if quota is not None and quota >= 1 and seconds is not None and seconds >= 1:
            windows.append(CallWindow(calls=quota, seconds=seconds))
    return min(windows, key=lambda window: window.seconds) if windows else None


def policy_window(headers: Mapping[str, str]) -> CallWindow | None:
    """The window a response's headers state, from the first policy header present.

    Args:
        headers: The response's headers (``httpx.Headers``: names are case-insensitive).

    Returns:
        The window, or ``None`` when no header states one.
    """
    for name in POLICY_HEADERS:
        window = window_from_policy(headers.get(name))
        if window is not None:
            return window
    return None


def _learned_key(key: str) -> str:
    return f"{key}:policy"


async def learned_window(key: str) -> CallWindow | None:
    """The window the provider stated for this key, if it was remembered.

    Args:
        key: The client's rate-limit key (one per account and connector).

    Returns:
        The window, or ``None``.

    Raises:
        RedisError: When Redis cannot answer (the caller paces locally instead).
    """
    limiter = await get_rate_limiter()
    return CallWindow.decoded(await limiter.redis.get(_learned_key(key)))


async def remember_window(key: str, window: CallWindow) -> None:
    """Keep what the provider said of this key's window; a failure is no harm.

    Args:
        key: The client's rate-limit key.
        window: The window the provider stated.
    """
    try:
        limiter = await get_rate_limiter()
        await limiter.redis.set(
            _learned_key(key), window.encoded(), ex=CLIENT_LEARNED_WINDOW_TTL_SECONDS
        )
    except Exception as error:
        logger.debug("client_window_not_remembered", error_type=type(error).__name__)


async def pace(key: str, window: CallWindow, *, budget_seconds: float) -> bool:
    """Wait for a slot of ``window``, at most ``budget_seconds``; then go on regardless.

    Args:
        key: The client's rate-limit key.
        window: The window to pace in.
        budget_seconds: The longest this call may wait.

    Returns:
        True when a slot was taken, False when the budget ran out (the call proceeds).

    Raises:
        RedisError: When Redis cannot answer (the caller paces locally instead).
    """
    limiter = await get_rate_limiter()
    deadline = time.monotonic() + max(0.0, budget_seconds)
    while True:
        wait = await limiter.acquire_slot(key, window.calls, window.seconds)
        if wait is None:
            return True
        remaining = deadline - time.monotonic()
        if remaining <= 0:
            logger.debug("client_pace_budget_spent", calls=window.calls, seconds=window.seconds)
            return False
        await asyncio.sleep(min(max(wait, 0.01), remaining))


__all__ = [
    "POLICY_HEADERS",
    "CallWindow",
    "learned_window",
    "pace",
    "policy_window",
    "remember_window",
    "window_from_policy",
]
