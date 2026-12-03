"""The News labels bench (ADR-402): its corpora are well-formed, a judgement is counted as a
reader would count it, and a run never spends past its budget.

The provider is injected: no test reaches a network or a database.
"""

from __future__ import annotations

import pytest

from scripts.news import measure_labels as bench
from scripts.news.measure_labels import Article, Row
from src.core.constants import NEWS_LANGUAGE_TAG_MAX_CHARS
from src.domains.news.categories import JUDGED_CATEGORIES

pytestmark = pytest.mark.unit

_JUDGED = {category.value for category in JUDGED_CATEGORIES}


def _article(
    article_id: str,
    *,
    expected: tuple[str, ...] = (),
    accepted: tuple[str, ...] = (),
    advertising: bool = False,
) -> Article:
    return Article(
        split="calibration",
        id=article_id,
        language="fr",
        title=f"title {article_id}",
        lead="",
        expected=frozenset(expected),
        accepted=frozenset(expected) | frozenset(accepted),
        advertising=advertising,
    )


def _row(
    article: Article,
    *,
    categories: tuple[str, ...] = (),
    commercial: bool = False,
    outcome: str = "labelled",
    cost_eur: float = 0.0001,
    score: float = 0.0,
) -> Row:
    return Row(
        article=article,
        outcome=outcome,
        categories=frozenset(categories),
        commercial=commercial,
        scores={"commercial": score, **dict.fromkeys(categories, 0.9)},
        cost_eur=cost_eur,
        seconds=0.15,
    )


@pytest.mark.parametrize("split", bench.SPLITS)
def test_a_corpus_names_only_judged_categories_and_each_article_once(split: str) -> None:
    """A category spelled wrong in a corpus would read as a miss of the provider's."""
    articles = bench.load(split)

    assert len({article.id for article in articles}) == len(articles)
    for article in articles:
        assert article.title and len(article.language) <= NEWS_LANGUAGE_TAG_MAX_CHARS, article.id
        assert article.accepted <= _JUDGED, article.id
        assert article.expected <= article.accepted, article.id
        # An advertisement is filed nowhere by right: only what a reader would also accept.
        assert not (article.advertising and article.expected), article.id
    # Both kinds are there, or the advertising lines would measure nothing.
    assert any(article.advertising for article in articles)
    assert any(not article.advertising for article in articles)


def test_the_two_corpora_share_no_article() -> None:
    """A margin chosen on one is read on the other: an article in both proves nothing."""
    calibration, holdout = (bench.load(split) for split in bench.SPLITS)

    assert not {article.id for article in calibration} & {article.id for article in holdout}
    assert not {article.title for article in calibration} & {article.title for article in holdout}


def test_a_category_also_accepted_is_neither_a_miss_nor_an_error() -> None:
    article = _article("a", expected=("economy",), accepted=("politics",))
    lines = bench.report(
        [
            _row(article, categories=("economy", "politics")),
            _row(_article("b", expected=("sport",)), categories=("culture",)),
        ]
    )

    assert "categories: 1/2 expected found, 1 of 3 filed are wrong, 0 left to « misc »" in lines
    # Only the article that disagrees is listed, with what was missed and what was wrong.
    listed = [line for line in lines if line.startswith("  b:")]
    assert listed and "missed ['sport'] wrong ['culture']" in listed[0]
    assert not [line for line in lines if line.startswith("  a:")]


def test_advertising_is_counted_apart_with_the_scores_that_bound_a_margin() -> None:
    lines = bench.report(
        [
            _row(_article("ad", advertising=True), commercial=True, score=0.71),
            _row(_article("missed", advertising=True), commercial=False, score=0.4),
            _row(_article("news", expected=("sport",)), categories=("sport",), score=0.03),
        ]
    )

    assert "advertising: 1/2 found, 0/1 editorial set aside" in lines
    assert "  lowest advertisement score: 0.40" in lines
    assert "  highest editorial score: 0.03" in lines
    # An advertisement's categories are no part of the categories' count.
    assert "categories: 1/1 expected found, 0 of 1 filed are wrong, 0 left to « misc »" in lines


def test_what_was_not_judged_is_said_by_its_outcome_and_counted_nowhere_else() -> None:
    lines = bench.report(
        [
            _row(_article("ok", expected=("sport",)), categories=("sport",)),
            _row(_article("lost", expected=("sport",)), outcome="timeout", cost_eur=0.0),
        ]
    )

    assert lines[0] == "1 of 2 articles judged"
    assert "  not judged (timeout): 1" in lines
    assert "categories: 1/1 expected found, 0 of 1 filed are wrong, 0 left to « misc »" in lines


async def test_a_run_stops_before_the_request_that_would_follow_a_spent_budget() -> None:
    articles = [_article(str(index)) for index in range(5)]
    asked: list[str] = []

    async def ask(article: Article) -> Row:
        asked.append(article.id)
        return _row(article, cost_eur=0.01)

    rows = await bench.ask_all(articles, ask, budget_eur=0.025)

    # 0.01, 0.02, then 0.03 reaches the budget: the fourth request never leaves.
    assert asked == ["0", "1", "2"] and len(rows) == 3


async def test_no_budget_asks_nothing() -> None:
    async def ask(article: Article) -> Row:
        raise AssertionError(f"asked {article.id}")

    assert await bench.ask_all([_article("a")], ask, budget_eur=0.0) == []
