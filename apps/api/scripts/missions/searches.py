"""The instance's search as a bench asks it: of whom, and what nobody answered.

A bench asks within the hour what a person asks in a month, and the public engines behind
the instance's SearXNG then refuse its address: on 2026-12-25 every one of them did, for an
hour and more. Such a search comes back empty and reads as « nothing found », so a run that
met one measures the engines, not the work.

:func:`searched_on` asks other engines of the same service, in this process alone (the
shared configuration is left as it is), and counts the searches nobody answered: whoever
reads the runs sets those apart.
"""

from __future__ import annotations

from collections.abc import Iterator, Sequence
from contextlib import contextmanager
from dataclasses import dataclass
from typing import Any
from unittest.mock import patch

import httpx

from src.core.config import settings
from src.domains.connectors.clients.searxng_client import SearXNGAnswer, SearXNGClient


@dataclass
class SearchTally:
    """How the instance's search answered one run.

    Attributes:
        asked: The searches made.
        unanswered: Those that failed, or came back empty while an engine refused.
    """

    asked: int = 0
    unanswered: int = 0


async def engines_of_the_instance() -> set[str]:
    """The names of the engines the instance's SearXNG knows, those it leaves off included.

    One it does not know would be searched as a word of the query.

    Returns:
        The names, as its own configuration page spells them.
    """
    async with httpx.AsyncClient(timeout=settings.http_timeout_searxng) as client:
        response = await client.get(f"{settings.searxng_url.strip().rstrip('/')}/config")
    response.raise_for_status()
    return {str(engine["name"]) for engine in response.json()["engines"]}


@contextmanager
def searched_on(engines: Sequence[str], tally: SearchTally) -> Iterator[None]:
    """Ask the instance's search of the engines named, and count what nobody answered.

    Args:
        engines: Their names (:func:`engines_of_the_instance`); none leaves the choice to
            the instance.
        tally: Where the searches are counted.
    """
    search = SearXNGClient.search
    named = [f"!{engine.replace(' ', '_')}" for engine in engines]

    async def asked(client: SearXNGClient, query: str, **told: Any) -> SearXNGAnswer:
        tally.asked += 1
        try:
            answer = await search(client, " ".join((*named, query)), **told)
        except Exception:
            tally.unanswered += 1
            raise
        if answer.unresponsive_engines and not answer.results:
            tally.unanswered += 1
        return answer

    with patch.object(SearXNGClient, "search", asked):
        yield
