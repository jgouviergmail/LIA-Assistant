"""One robots.txt cache for every News read of a worker, as the Radio has its own.

``RobotsCache`` keeps one parsed robots.txt per origin for a day: a feed swept every few
minutes, an article body or a picture read later never asks its publisher for robots.txt again.
A cache built for each read keeps nothing, so each read became two requests to the publisher.

The cache belongs to the running event loop, the one its lock waits on: one loop per worker
in production, so one cache per worker; a loop that ends takes its cache with it.
"""

import asyncio
import weakref

from src.core.constants import NEWS_USER_AGENT
from src.infrastructure.web_content.robots import RobotsCache

_CACHES: weakref.WeakKeyDictionary[asyncio.AbstractEventLoop, RobotsCache] = (
    weakref.WeakKeyDictionary()
)


def news_robots() -> RobotsCache:
    """The robots.txt cache every News read of the running event loop shares.

    Returns:
        The cache of the News crawler identity, created at the loop's first read.

    Raises:
        RuntimeError: Called outside a running event loop.
    """
    loop = asyncio.get_running_loop()
    cache = _CACHES.get(loop)
    if cache is None:
        cache = _CACHES[loop] = RobotsCache(user_agent=NEWS_USER_AGENT)
    return cache


__all__ = ["news_robots"]
