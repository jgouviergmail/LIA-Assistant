"""Where an interest's stories come from: the source contract (ADR-407).

A source SEARCHES the recent web for one interest and answers the dated articles
it found (:class:`~src.domains.interests.stories.InterestStory`). It writes
nothing: what LIA says about a story is one writer's work, whichever source found
it. Three exist, each asked only for a person it serves:

- ``brave`` — the person's own Brave key, its news endpoint;
- ``perplexity`` — the person's own Perplexity key, the articles its answer rests on;
- ``searxng`` — the instance's search, for a person with no Brave key (ADR-382).

Two rules every source keeps:

- a search that FAILED raises; « nothing found » is an empty list. Read as empty, an
  outage would put an interest to rest as if it had nothing new (ADR-303);
- :meth:`StorySource.applies` is asked BEFORE the search: a source that would ask
  nothing for this person is skipped and files no consultation. A source that could
  not tell — the person's key could not be read — RAISES: the finder counts it blind,
  never absent.

The person's keys are read through ONE :class:`ConnectorKeys` the sources of a search
share: once per person and connector, never once per question.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from typing import Final, Literal, Protocol, runtime_checkable

from src.domains.connectors.models import ConnectorType
from src.domains.interests.helpers import read_connector_api_key
from src.domains.interests.stories import InterestStory

#: The recency every search service's filter speaks (Perplexity, SearXNG).
SearchRecency = Literal["day", "week", "month", "year"]


def recency_covering(max_age_days: int) -> SearchRecency:
    """The narrowest recency filter that still covers ``max_age_days``.

    One horizon decides every service's window: the exact age is then held by the
    stories' own dates (:func:`~src.domains.interests.stories.untold_stories`).

    Args:
        max_age_days: The oldest story worth telling, in days.

    Returns:
        ``day``, ``week``, ``month`` or ``year``.
    """
    if max_age_days <= 1:
        return "day"
    if max_age_days <= 7:
        return "week"
    return "month" if max_age_days <= 31 else "year"


#: The days each recency filter reaches back to, at most.
_RECENCY_REACH_DAYS: Final[dict[SearchRecency, int]] = {
    "day": 1,
    "week": 7,
    "month": 31,
    "year": 366,
}


def search_reach_days(max_age_days: int) -> int:
    """How far back a search for this horizon can reach, in days.

    A service asked for a recency filter answers over the filter's whole window, which
    may be wider than the horizon (ten days are asked as a month), and a story it gives
    no date is dated when it was found: its age cannot leave it out, only the memory
    of what the person was told can. That memory is sized on this reach.

    Args:
        max_age_days: The oldest story worth telling, in days.

    Returns:
        The widest window any service is asked for.
    """
    return max(max_age_days, _RECENCY_REACH_DAYS[recency_covering(max_age_days)])


class ConnectorKeys:
    """A person's own connector keys, read once for every source of a search (ADR-407).

    The sources ask it before their search and during it. It lives as long as its
    finder — one sweep, or one heartbeat enrichment — and keeps every answer per
    person and connector: a key, or the fact that there is none. A read that failed
    is never kept: it raises each time it is asked
    (:class:`~src.domains.interests.helpers.ConnectorKeyUnreadable`).
    """

    def __init__(self) -> None:
        """Start with nothing read."""
        self._known: dict[tuple[str, ConnectorType], str | None] = {}

    async def get(self, user_id: str, connector_type: ConnectorType) -> str | None:
        """The person's key for a connector, read on its first question only.

        Args:
            user_id: The account (UUID as a string).
            connector_type: The connector.

        Returns:
            The key, or None when the person has none to use.

        Raises:
            ConnectorKeyUnreadable: The read failed; nothing is kept.
        """
        known = (user_id, connector_type)
        if known not in self._known:
            self._known[known] = await read_connector_api_key(user_id, connector_type)
        return self._known[known]

    def forget(self) -> None:
        """Drop every key read: the finder is closed."""
        self._known.clear()


@dataclass(frozen=True)
class StoryRequest:
    """One search for an interest's stories.

    Attributes:
        interest_id: The interest's id, or the caller's own label when it has none
            (the heartbeat's enrichment of a topic it could not resolve).
        topic: What is searched, as the person named the interest.
        user_id: Whose interest: the keys a source reads, the account its
            consultation is filed under.
        user_language: The person's language.
        now: The instant of the search (aware): the ceiling of every date.
        told_keys: The keys of every story the person was already told.
        locality: Their city, when content is anchored locally (None otherwise).
    """

    interest_id: str
    topic: str
    user_id: str
    user_language: str
    now: datetime
    told_keys: frozenset[str] = frozenset()
    locality: str | None = None


@runtime_checkable
class StorySource(Protocol):
    """One place an interest's stories are searched."""

    source_name: str
    """What the source is filed under (``brave``, ``perplexity``, ``searxng``)."""

    async def applies(self, user_id: str | None) -> bool:
        """Whether this source would ask its service for this person at all.

        Args:
            user_id: Whose interest.

        Returns:
            True when running it would ask its service.

        Raises:
            Exception: It could not tell (a key could not be read) — never « no ».
        """
        ...

    async def search(
        self, topic: str, *, user_id: str, language: str, found_at: datetime
    ) -> list[InterestStory]:
        """The recent articles about a topic.

        Args:
            topic: What to search.
            user_id: Whose interest.
            language: The person's language (canonical code).
            found_at: The instant of the search (aware).

        Returns:
            The stories found, possibly none.

        Raises:
            Exception: The service could not answer — never read as « nothing found ».
        """
        ...

    async def close(self) -> None:
        """Release what the source holds (clients)."""
        ...
