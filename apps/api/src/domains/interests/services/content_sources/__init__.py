"""Where an interest's stories come from (ADR-407).

A source searches the recent web for one interest and answers dated articles; the
finder asks the sources that serve a person until one has a story left to tell.
What LIA says about a story is written elsewhere (``interests/writer.py``): a
source never writes.

- :class:`StorySource` — the contract every source keeps;
- :class:`BraveSearchContentSource`, :class:`PerplexityContentSource` — the person's
  own keys; :class:`SearXNGContentSource` — the instance's search;
- :class:`InterestStoryFinder` — the search over a person's sources, which files
  every consultation and says why it holds nothing.
"""

from src.domains.interests.services.content_sources.base import (
    SearchRecency,
    StoryRequest,
    StorySource,
    recency_covering,
)
from src.domains.interests.services.content_sources.brave_source import (
    BraveSearchContentSource,
)
from src.domains.interests.services.content_sources.perplexity_source import (
    PerplexityContentSource,
)
from src.domains.interests.services.content_sources.searxng_source import (
    SearXNGContentSource,
)
from src.domains.interests.services.content_sources.story_finder import (
    InterestStoryFinder,
    SearchOutcome,
    StorySearch,
)

__all__ = [
    "BraveSearchContentSource",
    "InterestStoryFinder",
    "PerplexityContentSource",
    "SearXNGContentSource",
    "SearchOutcome",
    "SearchRecency",
    "StoryRequest",
    "StorySearch",
    "StorySource",
    "recency_covering",
]
