"""Deterministic literal topic matching and shared SQL filters, with exact owned selectors."""

import hashlib
from dataclasses import dataclass
from uuid import UUID

from sqlalchemy import and_, false, func, or_, select, true
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.sql import ColumnElement
from sqlalchemy.sql.selectable import CTE

from src.core.security.utils import decrypt_data
from src.domains.news.errors import NewsError, refuse
from src.domains.news.models import NewsTopic
from src.domains.news.read_schemas import NewsQuery
from src.domains.news.schemas import NewsPreferencesView, NewsTopicRules
from src.domains.news.search import news_search_text
from src.domains.news.topic_terms import term_pattern


@dataclass(frozen=True, slots=True)
class TopicSelection:
    """A detached bounded rule set; its fingerprint participates in cursor validation."""

    rules: tuple[NewsTopicRules, ...]
    version: str


async def read_topics(db: AsyncSession, owner: UUID, query: NewsQuery) -> TopicSelection:
    """The topics a query selects: the ones it names, else all of them when it asks for topics.

    A removed/foreign explicit selector is refused, never dropped to broaden a search. Named
    topics narrow « my topics » to themselves: a filter the page shows as applied is applied.
    """
    rows = (
        await db.scalars(select(NewsTopic).where(NewsTopic.user_id == owner).order_by(NewsTopic.id))
    ).all()
    named = set(query.topic_ids)
    if named - {row.id for row in rows}:
        refuse(NewsError.NOT_FOUND, 404)
    if named:
        selected = [row for row in rows if row.id in named]
    else:
        selected = list(rows) if query.topics_only else []
    rules = tuple(
        NewsTopicRules.model_validate_json(decrypt_data(row.content_encrypted)) for row in selected
    )
    version = hashlib.sha256(
        ";".join(f"{row.id}:{row.version}" for row in selected).encode()
    ).hexdigest()
    return TopicSelection(tuple(rule for rule in rules if rule.enabled), version)


@dataclass(frozen=True, slots=True)
class LabelSelection:
    """What a query reads of the articles' labels; its fingerprint joins cursor validation.

    Attributes:
        categories: The categories the query selects, any of them; ``None`` when it selects
            by no category, empty when « my categories » names none (nothing matches).
        curated: Whether the account sets advertising aside from its readings.
        set_aside: Whether the query asks for what was set aside instead.
        shown: Whether the account's readings say what an article is filed under: an account
            that switched its categories off reads none, on any surface.
        version: Fingerprint of the three that select, so a changed favourite refuses a
            continuation.
    """

    categories: tuple[str, ...] | None
    curated: bool
    set_aside: bool
    shown: bool
    version: str

    @property
    def reads_labels(self) -> bool:
        """Whether an article's label can change what this selection holds."""
        return self.categories is not None or self.curated or self.set_aside


def read_label_selection(preferences: NewsPreferencesView, query: NewsQuery) -> LabelSelection:
    """The label choices a query reads: named categories, else the favourites it asks for.

    Named categories narrow « my categories » to themselves, as named topics do: a filter
    the page shows as applied is applied. Curation is the account's standing choice: every
    reader of the feed inherits it, and only the view of what was set aside lifts it.

    Args:
        preferences: The account's effective preferences.
        query: The selection asked for.

    Returns:
        The detached selection.
    """
    selected: tuple[str, ...] | None = None
    if query.categories:
        selected = tuple(category.value for category in query.categories)
    elif query.my_categories:
        selected = tuple(category.value for category in preferences.favourite_categories)
    curated = preferences.curation_enabled and query.surface == "feed"
    version = hashlib.sha256(f"{selected}:{curated}:{query.set_aside}".encode()).hexdigest()
    return LabelSelection(
        selected, curated, query.set_aside, preferences.categories_enabled, version
    )


def advertising_filters(cohort: CTE, labels: LabelSelection) -> tuple[ColumnElement[bool], ...]:
    """What was set aside when asked for; else everything but it, under curation.

    An article not judged yet is no advertisement: it stays in the regular selection.
    """
    if labels.set_aside:
        return (cohort.c.commercial.is_(True),)
    if labels.curated:
        return (cohort.c.commercial.is_not(True),)
    return ()


def category_filters(cohort: CTE, labels: LabelSelection) -> tuple[ColumnElement[bool], ...]:
    """An article filed under any selected category; none selected by name matches nothing."""
    if labels.categories is None:
        return ()
    if not labels.categories:
        return (false(),)
    return (cohort.c.categories.overlap(list(labels.categories)),)


def _names(text: ColumnElement[str], term: str) -> ColumnElement[bool]:
    """Whether prepared words name a topic term: where a word starts, never inside one.

    The literal substring comes first and the rule (`topic_terms`) second, and the order is
    load-bearing: PostgreSQL keeps few compiled patterns per connection, so a person's whole
    set of terms tried as patterns on every row would compile them again row after row. The
    substring is the more permissive of the two (a pattern holds its term literally), so it
    narrows without deciding, and only the rows that hold the letters meet the pattern.
    """
    return and_(
        text.contains(news_search_text(term), autoescape=True),
        text.regexp_match(term_pattern(term)),
    )


def _topic(cohort: CTE, rule: NewsTopicRules) -> ColumnElement[bool]:
    """OR inclusions, exclusion wins, AND the rule's optional source restriction."""
    text = cohort.c.search_text
    includes = [_names(text, term) for term in rule.include]
    excludes = [_names(text, term) for term in rule.exclude]
    source = (
        cohort.c.subscription_id.in_(rule.subscription_ids) if rule.subscription_ids else true()
    )
    return and_(
        source,
        or_(*includes) if includes else true(),
        ~or_(*excludes) if excludes else true(),
        text.is_not(None),
    )


def structural_filters(cohort: CTE, query: NewsQuery) -> tuple[ColumnElement[bool], ...]:
    """Every count and page reads these same non-text predicates."""
    filters: list[ColumnElement[bool]] = [cohort.c.hidden == query.hidden]
    if query.source_ids:
        filters.append(cohort.c.subscription_id.in_(query.source_ids))
    if query.read != "all":
        filters.append(cohort.c.is_read == (query.read == "read"))
    if query.translation != "all":
        filters.append(cohort.c.translation == query.translation)
    if query.content_kind is not None:
        filters.append(cohort.c.content_kind == query.content_kind)
    if query.source_language is not None:
        language = func.lower(cohort.c.source_language)
        filters.append(
            or_(language == query.source_language, language.startswith(query.source_language + "-"))
        )
    if query.since is not None:
        filters.append(cohort.c.published_at >= query.since)
    if query.until is not None:
        filters.append(cohort.c.published_at < query.until)
    return tuple(filters)


def textual_filters(
    cohort: CTE, query: NewsQuery, topics: TopicSelection
) -> tuple[ColumnElement[bool], ...]:
    """Prepared translated words alone can establish a literal match."""
    filters: list[ColumnElement[bool]] = []
    if query.search is not None:
        filters.append(cohort.c.search_text.contains(query.search, autoescape=True))
    if query.topics_only or query.topic_ids:
        filters.append(
            or_(*(_topic(cohort, rule) for rule in topics.rules)) if topics.rules else false()
        )
    return tuple(filters)
