"""The settings form reads the same bounds that command validators and admission enforce."""

from decimal import Decimal

from pydantic import BaseModel, Field

from src.core.config import settings
from src.core.constants import (
    NEWS_ACCOUNT_DAILY_EUR_MAX,
    NEWS_AI_COMPARISON_MAX,
    NEWS_AI_DAY_WINDOW_HOURS,
    NEWS_AI_EVIDENCE_MAX_BYTES,
    NEWS_AI_POINT_ARTICLES_MAX,
    NEWS_AI_QUESTION_MAX_CHARS,
    NEWS_AI_SELECTION_MAX,
    NEWS_AI_WEB_SOURCES_MAX,
    NEWS_LABEL_MAX_CHARS,
    NEWS_PAGE_SIZE_MAX,
    NEWS_REFRESH_MINUTES_MAX,
    NEWS_REFRESH_MINUTES_MIN,
    NEWS_RETENTION_DAYS_MAX,
    NEWS_SEARCH_MAX_CHARS,
    NEWS_SWEEP_SECONDS_MAX,
    NEWS_SWEEP_SECONDS_MIN,
    NEWS_TOPIC_TERMS_MAX,
    NEWS_TOPIC_WHOLE_WORD_MAX_CHARS,
    NEWS_TOPICS_MAX_BOUND,
    NEWS_URL_MAX_BYTES,
)
from src.core.i18n_news_research import NEWS_RESEARCH_ANGLES
from src.domains.news.schemas import NewsPreferencesView


class NewsLimits(BaseModel):
    comparison_articles: int = Field(
        description="Maximum explicitly selected articles per comparison."
    )
    question_characters: int = Field(description="Maximum private question length.")
    assist_selection: int = Field(
        description="Maximum documents a scheduled reading of the feed selects as its evidence."
    )
    point_articles: int = Field(
        description=(
            "Maximum articles the digest a person asks of the articles shown reads: a page's, "
            "at its longest."
        )
    )
    assist_evidence_bytes: int = Field(
        description="Maximum complete serialized evidence; the slot window also applies."
    )
    assist_day_hours: int = Field(
        description=(
            "How many hours of publications a scheduled reading of the feed covers: "
            "« the essentials » are that day's."
        )
    )
    assist_web_sources: int = Field(
        description="Maximum public pages an explanation may read around its article."
    )
    assist_web_searches: int = Field(
        description="How many searches an explanation makes around its article, one per angle."
    )
    sources: int = Field(description="Maximum owned subscriptions.")
    topics: int = Field(description="Maximum owned topic rules.")
    topics_max_bound: int = Field(description="Largest supported personal topic allowance.")
    retention_max_days: int = Field(description="Largest supported personal retention horizon.")
    sweep_min_seconds: int = Field(
        description="Minimum automatic check interval and polling resolution."
    )
    sweep_max_seconds: int = Field(description="Maximum automatic check interval.")
    account_daily_max_eur: Decimal = Field(
        description="Exact storage bound for a personal allowance."
    )
    terms_per_topic: int = Field(description="Maximum terms in each inclusion or exclusion list.")
    topic_whole_word_characters: int = Field(
        description="A term this short matches a whole word only; a longer one, a word's start."
    )
    label_characters: int = Field(description="Maximum characters in a label or individual term.")
    source_url_characters: int = Field(description="Maximum source URL input length.")
    frequency_min_minutes: int = Field(description="Smallest requested automatic refresh interval.")
    frequency_max_minutes: int = Field(description="Largest requested automatic refresh interval.")
    frequency_default_minutes: int = Field(description="Initial automatic interval when selected.")
    saved_articles: int = Field(description="Maximum retained copies.")
    saved_bytes: int = Field(
        description="Maximum logical UTF-8 bytes of retained content and views."
    )
    retention_days: int = Field(description="Feed retention measured from first observation.")
    search_characters: int = Field(description="Maximum literal search length.")
    page_size: int = Field(description="Maximum items per page; exact totals are separate.")
    account_daily_eur: Decimal = Field(
        description="News account ceiling in addition to native platform limits."
    )
    background_share: Decimal = Field(description="Automatic work's share of the News ceiling.")
    optional_share: Decimal = Field(
        description="Optional work's share, included within automatic work."
    )
    labelling: bool = Field(
        description=(
            "Whether this instance files articles under categories and judges advertising "
            "now; the screens offer both exactly where it does."
        )
    )
    labelling_daily_articles: int = Field(
        description="Maximum articles judged per account and UTC day."
    )


def read_limits(preferences: NewsPreferencesView, *, labelling: bool) -> NewsLimits:
    """Publish current enforced settings, with no external read and no stored duplicate.

    Args:
        preferences: The account's effective preferences.
        labelling: Whether the instance judges articles now (`labelling_offered`).

    Returns:
        The bounds the forms and the commands share.
    """
    return NewsLimits(
        comparison_articles=NEWS_AI_COMPARISON_MAX,
        question_characters=NEWS_AI_QUESTION_MAX_CHARS,
        assist_selection=NEWS_AI_SELECTION_MAX,
        point_articles=NEWS_AI_POINT_ARTICLES_MAX,
        assist_evidence_bytes=NEWS_AI_EVIDENCE_MAX_BYTES,
        assist_day_hours=NEWS_AI_DAY_WINDOW_HOURS,
        assist_web_sources=NEWS_AI_WEB_SOURCES_MAX,
        assist_web_searches=len(NEWS_RESEARCH_ANGLES),
        sources=settings.news_sources_max,
        topics=preferences.topics_max,
        topics_max_bound=NEWS_TOPICS_MAX_BOUND,
        retention_max_days=NEWS_RETENTION_DAYS_MAX,
        sweep_min_seconds=NEWS_SWEEP_SECONDS_MIN,
        sweep_max_seconds=NEWS_SWEEP_SECONDS_MAX,
        account_daily_max_eur=Decimal(NEWS_ACCOUNT_DAILY_EUR_MAX),
        terms_per_topic=NEWS_TOPIC_TERMS_MAX,
        topic_whole_word_characters=NEWS_TOPIC_WHOLE_WORD_MAX_CHARS,
        label_characters=NEWS_LABEL_MAX_CHARS,
        source_url_characters=NEWS_URL_MAX_BYTES,
        frequency_min_minutes=NEWS_REFRESH_MINUTES_MIN,
        frequency_max_minutes=NEWS_REFRESH_MINUTES_MAX,
        frequency_default_minutes=settings.news_refresh_minutes,
        saved_articles=settings.news_saved_max,
        saved_bytes=settings.news_saved_max_bytes,
        retention_days=preferences.retention_days,
        search_characters=NEWS_SEARCH_MAX_CHARS,
        page_size=NEWS_PAGE_SIZE_MAX,
        account_daily_eur=preferences.account_daily_eur,
        background_share=settings.news_background_share,
        optional_share=settings.news_optional_share,
        labelling=labelling,
        labelling_daily_articles=settings.news_labelling_daily_max,
    )
