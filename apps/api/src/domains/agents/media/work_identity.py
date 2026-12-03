"""One association between TMDB namespaces and assistant vocabulary."""

from dataclasses import dataclass
from typing import get_args

from src.domains.agents.constants import (
    AGENT_FILM,
    AGENT_SERIES,
    CONTEXT_DOMAIN_FILMS,
    CONTEXT_DOMAIN_SERIES,
)
from src.domains.agents.data_registry.models import RegistryItemType
from src.domains.media.works import WorkKind
from src.infrastructure.startup.errors import StartupCompletenessError


@dataclass(frozen=True)
class WorkVocabulary:
    """Every assistant identity derived from one provider kind."""

    domain: str
    result_key: str
    agent: str
    item_type: RegistryItemType
    semantic_id: str


WORK_VOCABULARY: dict[WorkKind, WorkVocabulary] = {
    "movie": WorkVocabulary(
        "film", CONTEXT_DOMAIN_FILMS, AGENT_FILM, RegistryItemType.FILM, "tmdb_film_id"
    ),
    "tv": WorkVocabulary(
        "series", CONTEXT_DOMAIN_SERIES, AGENT_SERIES, RegistryItemType.SERIES, "tmdb_series_id"
    ),
}


def assert_work_vocabulary() -> None:
    """Fail loudly when a newly admitted provider namespace has no assistant identity."""
    if set(WORK_VOCABULARY) != set(get_args(WorkKind.__value__)):
        raise StartupCompletenessError("Incomplete assistant work vocabulary")


assert_work_vocabulary()
