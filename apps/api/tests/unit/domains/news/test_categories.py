"""The News categories are a closed, ordered vocabulary."""

import pytest

from src.core.constants import NEWS_CATEGORY_MAX_CHARS, NEWS_FAVOURITE_CATEGORIES_MAX
from src.domains.news.categories import (
    CATEGORY_ORDER,
    JUDGED_CATEGORIES,
    NewsCategory,
    in_reading_order,
)

pytestmark = pytest.mark.unit


def test_the_reader_is_offered_the_categories_in_the_declared_order() -> None:
    assert [category.value for category in NewsCategory] == [
        "news",
        "international",
        "politics",
        "economy",
        "social",
        "culture",
        "sport",
        "planet",
        "science",
        "opinion",
        "technology",
        "entertainment",
        "health",
        "misc",
    ]
    assert list(CATEGORY_ORDER) == [category.value for category in NewsCategory]


def test_the_remainder_is_the_only_category_no_condition_judges() -> None:
    assert set(NewsCategory) - set(JUDGED_CATEGORIES) == {NewsCategory.MISC}


def test_every_value_fits_its_column_and_every_category_can_be_a_favourite() -> None:
    assert max(len(category.value) for category in NewsCategory) <= NEWS_CATEGORY_MAX_CHARS
    assert len(NewsCategory) <= NEWS_FAVOURITE_CATEGORIES_MAX


def test_a_selection_is_the_same_whatever_its_order_or_its_repetitions() -> None:
    asked = (NewsCategory.SPORT, NewsCategory.NEWS, NewsCategory.SPORT, NewsCategory.MISC)
    assert in_reading_order(asked) == (NewsCategory.NEWS, NewsCategory.SPORT, NewsCategory.MISC)
    assert in_reading_order(()) == ()
