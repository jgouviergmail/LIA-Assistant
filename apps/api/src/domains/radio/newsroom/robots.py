"""The Radio crawler keeps its identity while sharing public robots handling."""

import time
from collections.abc import Callable

from src.domains.radio.newsroom.fetch import NEWSROOM_USER_AGENT
from src.infrastructure.web_content.robots import RobotsCache as PublicRobotsCache
from src.infrastructure.web_content.robots import RobotsVerdict as RobotsVerdict


class RobotsCache(PublicRobotsCache):
    """Compatibility constructor for Radio's existing crawler policy."""

    def __init__(self, clock: Callable[[], float] = time.monotonic) -> None:
        super().__init__(user_agent=NEWSROOM_USER_AGENT, clock=clock)
