"""One vocabulary for independent feed preferences and their fair attempt cursors."""

from collections.abc import Sequence
from datetime import datetime
from typing import NamedTuple

from sqlalchemy.orm import InstrumentedAttribute

from src.domains.news.ai.planning import AUTOMATIC_ASSISTS
from src.domains.news.ai.schemas import NewsAssistKind
from src.domains.news.models import NewsPreferences
from src.infrastructure.startup.errors import StartupCompletenessError


class NewsAssistOption(NamedTuple):
    """The option's switch and cursor are both owned by the account preferences row."""

    kind: NewsAssistKind
    enabled: InstrumentedAttribute[bool]
    attempted: InstrumentedAttribute[datetime | None]


NEWS_ASSIST_OPTIONS = (
    NewsAssistOption(
        NewsAssistKind.DIGEST,
        NewsPreferences.digest_enabled,
        NewsPreferences.last_digest_attempt_at,
    ),
    NewsAssistOption(
        NewsAssistKind.CLASSIFY,
        NewsPreferences.topics_enabled,
        NewsPreferences.last_topics_attempt_at,
    ),
    NewsAssistOption(
        NewsAssistKind.GROUP,
        NewsPreferences.grouping_enabled,
        NewsPreferences.last_grouping_attempt_at,
    ),
)


def assert_assist_options_complete(options: Sequence[NewsAssistOption]) -> None:
    """Refuse a missing, duplicated or shared option cursor before serving scheduled work."""
    kinds = {option.kind for option in options}
    expected = len(AUTOMATIC_ASSISTS)
    if (
        kinds != set(AUTOMATIC_ASSISTS)
        or len({enabled.key for _, enabled, _ in options}) != expected
        or len({attempted.key for _, _, attempted in options}) != expected
        or len(options) != expected
    ):
        raise StartupCompletenessError("news_assist_options_incomplete")


assert_assist_options_complete(NEWS_ASSIST_OPTIONS)
