"""The closed vocabulary of News categories.

An article may belong to several categories (owner, 2026-12-02). Thirteen are JUDGED, each by
its own condition over the article's title and lead (`labels/conditions.py`); « misc » is never
judged: it is what remains when no condition holds, so a model's silence is never read as a
category. Whether an article is advertising is judged too, and is no category: an
advertisement about a phone is not technology news.
"""

from collections.abc import Iterable
from enum import StrEnum
from typing import Final


class NewsCategory(StrEnum):
    """What an article is about, in the order a reader is offered the categories."""

    NEWS = "news"
    INTERNATIONAL = "international"
    POLITICS = "politics"
    ECONOMY = "economy"
    SOCIAL = "social"
    CULTURE = "culture"
    SPORT = "sport"
    PLANET = "planet"
    SCIENCE = "science"
    OPINION = "opinion"
    TECHNOLOGY = "technology"
    ENTERTAINMENT = "entertainment"
    HEALTH = "health"
    MISC = "misc"


#: The categories a condition judges: every one but the remainder.
JUDGED_CATEGORIES: Final[tuple[NewsCategory, ...]] = tuple(
    category for category in NewsCategory if category is not NewsCategory.MISC
)
#: The order a reader is offered the categories in, as a position per value.
CATEGORY_ORDER: Final[dict[str, int]] = {
    category.value: position for position, category in enumerate(NewsCategory)
}


def stored_categories(values: Iterable[str] | None) -> tuple[NewsCategory, ...]:
    """The categories a stored list names, as filed.

    Args:
        values: Stored values, or `None` for an article not judged.

    Returns:
        The declared categories among them, in their stored order; a value the vocabulary
        no longer holds is dropped, never an error.
    """
    return tuple(NewsCategory(value) for value in values or () if value in CATEGORY_ORDER)


def in_reading_order(categories: tuple[NewsCategory, ...]) -> tuple[NewsCategory, ...]:
    """The same categories, once each, in the order a reader is offered them.

    Args:
        categories: Categories in any order, possibly repeated.

    Returns:
        The canonical form: order and repetition never change a selection's identity.
    """
    return tuple(sorted(set(categories), key=lambda category: CATEGORY_ORDER[category.value]))
