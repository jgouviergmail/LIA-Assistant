"""robots.txt, honoured for every page the reader reads.

The caller chooses which resources require this crawler policy. One
parsed robots.txt per origin, kept a day; a site whose robots.txt cannot be
read right now (timeout, 5xx, 429) is treated as a refusal for an hour — doubt
never reads a page. A robots.txt that does not exist (any other 4xx) allows
everything, as RFC 9309 says.

The cache is per process and bounded: the collector runs on the scheduler
leader, and a worker validating a person's new feed keeps its own few entries.
Loads are serialised, so concurrent checks on one origin read its robots.txt
once — a burst of article fetches must not become a burst of robots.txt ones.
"""

from __future__ import annotations

import asyncio
import time
import urllib.robotparser
import weakref
from collections import OrderedDict
from collections.abc import Callable
from dataclasses import dataclass
from enum import StrEnum
from urllib.parse import urlparse

from src.core.constants import PUBLIC_ROBOTS_ALLOW_TTL_SECONDS as _ALLOW_TTL_S
from src.core.constants import PUBLIC_ROBOTS_DOUBT_TTL_SECONDS as _DOUBT_TTL_S
from src.core.constants import PUBLIC_ROBOTS_MAX_BYTES as _ROBOTS_MAX_BYTES
from src.core.constants import PUBLIC_ROBOTS_MAX_ORIGINS as _MAX_ORIGINS
from src.infrastructure.utils.pinned_transport import PinnedAsyncClient
from src.infrastructure.web_content.fetch import FetchOutcome, fetch_public


class RobotsVerdict(StrEnum):
    """What robots.txt says of one URL."""

    ALLOWED = "allowed"
    DISALLOWED = "disallowed"
    #: robots.txt could not be read right now — a refusal, for an hour (a site
    #: that does not answer for its robots.txt does not answer for its pages).
    UNREADABLE = "unreadable"


@dataclass(frozen=True, slots=True)
class _Entry:
    parser: urllib.robotparser.RobotFileParser | None  # None = refuse everything
    expires_at: float


def _origin(url: str) -> str | None:
    parts = urlparse(url)
    if parts.scheme not in ("http", "https") or not parts.netloc:
        return None
    return f"{parts.scheme}://{parts.netloc}"


class RobotsCache:
    """The parsed robots.txt of the origins the reader reads.

    Args:
        user_agent: The crawler identity whose rules must be honored.
        clock: A monotonic clock in seconds (injected by tests).
    """

    def __init__(self, *, user_agent: str, clock: Callable[[], float] = time.monotonic) -> None:
        self._user_agent = user_agent
        self._clock = clock
        self._entries: OrderedDict[str, _Entry] = OrderedDict()
        self._load_lock = asyncio.Lock()

    def _fresh(self, origin: str) -> _Entry | None:
        entry = self._entries.get(origin)
        return entry if entry is not None and entry.expires_at > self._clock() else None

    async def allows(self, client: PinnedAsyncClient, url: str) -> bool:
        """Whether the reader may read ``url``.

        Args:
            client: The caller's HTTP client.
            url: The page to read.

        Returns:
            True when robots.txt allows our user agent; False when it forbids
            it, when the URL is not a web URL, or while robots.txt is unreadable.
        """
        return await self.verdict(client, url) is RobotsVerdict.ALLOWED

    async def verdict(self, client: PinnedAsyncClient, url: str) -> RobotsVerdict:
        """What robots.txt says of ``url`` — why a page may not be read, when it may not.

        Args:
            client: The caller's HTTP client.
            url: The page to read.

        Returns:
            ``ALLOWED``; ``DISALLOWED`` when robots.txt forbids our user agent or
            the URL is not a web URL; ``UNREADABLE`` while robots.txt cannot be read.
        """
        origin = _origin(url)
        if origin is None:
            return RobotsVerdict.DISALLOWED
        entry = self._fresh(origin)
        if entry is None:
            async with self._load_lock:
                entry = self._fresh(origin) or await self._load(client, origin)
                self._remember(origin, entry)
        else:
            self._entries.move_to_end(origin)
        if entry.parser is None:
            return RobotsVerdict.UNREADABLE
        if entry.parser.can_fetch(self._user_agent, url):
            return RobotsVerdict.ALLOWED
        return RobotsVerdict.DISALLOWED

    def _remember(self, origin: str, entry: _Entry) -> None:
        self._entries[origin] = entry
        self._entries.move_to_end(origin)
        while len(self._entries) > _MAX_ORIGINS:
            self._entries.popitem(last=False)

    async def _load(self, client: PinnedAsyncClient, origin: str) -> _Entry:
        result = await fetch_public(
            client, f"{origin}/robots.txt", max_bytes=_ROBOTS_MAX_BYTES, user_agent=self._user_agent
        )
        now = self._clock()
        parser = urllib.robotparser.RobotFileParser()
        if result.outcome is FetchOutcome.OK:
            # RFC 9309: robots.txt is UTF-8, whatever the header says.
            parser.parse(result.content.decode("utf-8", errors="replace").splitlines())
            return _Entry(parser, now + _ALLOW_TTL_S)
        status = result.status or 0
        if result.outcome is FetchOutcome.HTTP_ERROR and 400 <= status < 500 and status != 429:
            parser.parse([])  # no robots.txt: everything is allowed
            return _Entry(parser, now + _ALLOW_TTL_S)
        return _Entry(None, now + _DOUBT_TTL_S)


#: One cache per crawler identity and event loop: a loop that ends takes its caches with it.
_LOOP_CACHES: weakref.WeakKeyDictionary[asyncio.AbstractEventLoop, dict[str, RobotsCache]] = (
    weakref.WeakKeyDictionary()
)


def loop_robots(user_agent: str) -> RobotsCache:
    """The robots.txt cache every read of one crawler identity shares on the running loop.

    A cache built for each read keeps nothing, so each read became two requests to the
    publisher; one per loop is one per worker in production.

    Args:
        user_agent: The identity the reads announce, and robots.txt is read for.

    Returns:
        The cache of that identity, created at the loop's first read.

    Raises:
        RuntimeError: Called outside a running event loop.
    """
    loop = asyncio.get_running_loop()
    caches = _LOOP_CACHES.get(loop)
    if caches is None:
        caches = _LOOP_CACHES[loop] = {}
    cache = caches.get(user_agent)
    if cache is None:
        cache = caches[user_agent] = RobotsCache(user_agent=user_agent)
    return cache


__all__ = ["RobotsCache", "RobotsVerdict", "loop_robots"]
