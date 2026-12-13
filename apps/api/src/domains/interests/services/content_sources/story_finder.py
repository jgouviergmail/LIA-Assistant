"""Finds what is left to tell about an interest (ADR-407).

One search of the person's own sources, in a random order so that no service is
always the first asked, until one of them has a story the person was not told yet:

- every source that RUNS is one consultation of the surface, filed here — the one
  place every source runs (they reach their services through clients, never through
  the tool gate that fills the consultation register);
- what comes back is held against the person's told stories and the age a story is
  worth telling at (:func:`~src.domains.interests.stories.untold_stories`);
- the answer says WHY it holds nothing (ADR-292): nothing new is not an outage, and
  a person with no search source is neither. A source that could not tell whether it
  serves the person (their key could not be read) is BLIND: counted with the
  outages, never with the absences — a note from knowledge never stands in for it.

The default sources share ONE reading of the person's keys (:class:`ConnectorKeys`),
forgotten when the finder is closed.
"""

from __future__ import annotations

import random
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import datetime, timedelta
from enum import StrEnum
from time import perf_counter

from src.core.config import settings
from src.domains.interests.helpers import anchor_topic_locally
from src.domains.interests.services.content_sources.base import (
    ConnectorKeys,
    StoryRequest,
    StorySource,
    search_reach_days,
)
from src.domains.interests.services.content_sources.brave_source import BraveSearchContentSource
from src.domains.interests.services.content_sources.perplexity_source import (
    PerplexityContentSource,
)
from src.domains.interests.services.content_sources.searxng_source import SearXNGContentSource
from src.domains.interests.stories import InterestStory, untold_stories
from src.domains.shared.consultation_surfaces import record_surface_consultations
from src.infrastructure.observability.logging import get_logger

#: This surface's key, shared with ``CONSULTATION_RECORDERS``.
INTEREST_SURFACE = "interest"

logger = get_logger(__name__)


def told_memory_start(now: datetime) -> datetime:
    """The instant the memory of the stories a person was told reaches back to.

    The one reading of « how long is a told story remembered », for both flows that
    tell stories (the interest notification and the heartbeat's enrichment): at least
    as far back as the ledger is read, and a day past the widest window a search can
    reach, so that no story a search can still find has been forgotten.

    Args:
        now: The instant (aware).

    Returns:
        The oldest instant a told story is still remembered from.
    """
    days = max(
        settings.interest_content_lookback_days,
        search_reach_days(settings.interest_story_max_age_days) + 1,
    )
    return now - timedelta(days=days)


class SearchOutcome(StrEnum):
    """Why a search holds stories, or why it holds none."""

    FOUND = "found"
    #: At least one source answered, and nothing it listed is left to tell.
    NOTHING_NEW = "nothing_new"
    #: Sources may serve this person and none could answer, or tell: « could not look ».
    UNAVAILABLE = "unavailable"
    #: No search source applies to this person: « did not look ».
    NO_SOURCE = "no_source"


@dataclass(frozen=True)
class StorySearch:
    """What a search for an interest's stories answers.

    Attributes:
        outcome: Why it holds stories or none.
        stories: What is left to tell, newest first (empty unless ``FOUND``).
        source: The source the stories come from (None unless ``FOUND``).
        sources_tried: Every source that ran, in order.
        sources_blind: Every source that could not tell whether it serves the person.
    """

    outcome: SearchOutcome
    stories: tuple[InterestStory, ...] = ()
    source: str | None = None
    sources_tried: tuple[str, ...] = ()
    sources_blind: tuple[str, ...] = ()


class InterestStoryFinder:
    """Searches a person's own sources for the stories of one interest."""

    def __init__(self, sources: Sequence[StorySource] | None = None) -> None:
        """Initialize the finder.

        Args:
            sources: The sources to search; the three the product ships by default,
                sharing the finder's reading of the person's keys.
        """
        self._keys = ConnectorKeys()
        self._sources: list[StorySource] = (
            list(sources)
            if sources is not None
            else [
                BraveSearchContentSource(self._keys),
                PerplexityContentSource(self._keys),
                SearXNGContentSource(self._keys),
            ]
        )

    async def find(self, request: StoryRequest) -> StorySearch:
        """Search the person's sources until one has a story left to tell.

        Args:
            request: The interest, the person, the instant and what they were told.

        Returns:
            The stories of the first source that has any, or why there is none.
        """
        sources, blind = await self._serving(request)
        if not sources:
            return StorySearch(
                SearchOutcome.UNAVAILABLE if blind else SearchOutcome.NO_SOURCE,
                sources_blind=blind,
            )

        # P9 — local anchoring, once: every source searches the same words.
        topic = anchor_topic_locally(request.topic, request.user_language, request.locality)
        tried: list[str] = []
        answered = False
        for source in sources:
            tried.append(source.source_name)
            found = await self._search(source, topic, request)
            if found is None:
                continue
            answered = True
            left = untold_stories(
                found,
                request.told_keys,
                now=request.now,
                max_age=timedelta(days=settings.interest_story_max_age_days),
                limit=settings.interest_stories_per_telling,
            )
            logger.info(
                "interest_stories_searched",
                user_id=request.user_id,
                interest_id=request.interest_id,
                source=source.source_name,
                found_count=len(found),
                untold_count=len(left),
            )
            if left:
                return StorySearch(
                    SearchOutcome.FOUND,
                    stories=tuple(left),
                    source=source.source_name,
                    sources_tried=tuple(tried),
                    sources_blind=blind,
                )
        return StorySearch(
            SearchOutcome.NOTHING_NEW if answered else SearchOutcome.UNAVAILABLE,
            sources_tried=tuple(tried),
            sources_blind=blind,
        )

    async def _serving(self, request: StoryRequest) -> tuple[list[StorySource], tuple[str, ...]]:
        """The sources that serve the person, in a random order, and those that could not tell.

        Args:
            request: The interest, the person, the instant and what they were told.

        Returns:
            (the sources to ask, the names of the blind ones).
        """
        serving: list[StorySource] = []
        blind: list[str] = []
        for source in random.sample(self._sources, len(self._sources)):
            try:
                if await source.applies(request.user_id):
                    serving.append(source)
            except Exception as error:  # noqa: BLE001 — one blind source, never the sweep
                blind.append(source.source_name)
                logger.warning(
                    "interest_story_source_blind",
                    user_id=request.user_id,
                    interest_id=request.interest_id,
                    source=source.source_name,
                    error_type=type(error).__name__,
                )
        return serving, tuple(blind)

    async def _search(
        self, source: StorySource, topic: str, request: StoryRequest
    ) -> list[InterestStory] | None:
        """Run one source and file the consultation; None when it could not answer."""
        started = perf_counter()
        try:
            found = await source.search(
                topic,
                user_id=request.user_id,
                language=request.user_language,
                found_at=request.now,
            )
        except Exception as error:  # noqa: BLE001 — one blind source, never the sweep
            self._record(request, source.source_name, failed=True, started=started)
            logger.warning(
                "interest_story_search_failed",
                user_id=request.user_id,
                interest_id=request.interest_id,
                source=source.source_name,
                error_type=type(error).__name__,
            )
            return None
        # It ran and answered — « nothing to report » is not « I could not look ».
        self._record(request, source.source_name, failed=False, started=started)
        return found

    @staticmethod
    def _record(request: StoryRequest, source_name: str, *, failed: bool, started: float) -> None:
        """Tell the register which source the search actually asked."""
        record_surface_consultations(
            surface=INTEREST_SURFACE,
            user_id=request.user_id,
            opened=[source_name],
            failed=[source_name] if failed else (),
            duration_ms=int((perf_counter() - started) * 1000),
        )

    async def close(self) -> None:
        """Release what every source holds, and forget the keys read."""
        for source in self._sources:
            await source.close()
        self._keys.forget()
