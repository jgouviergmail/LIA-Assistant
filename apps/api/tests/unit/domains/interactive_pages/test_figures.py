"""Numbers compared by their value: what a page shows of a figure, however it writes it.

A page parses a figure to draw or to sort, and shows it back in its own way: « 14,50 »
becomes « 14.5 », « 1 234,56 » becomes « 1,234.56 ». Compared by their characters, three
figures a page did show were counted missing (measured 2026-12-23). A figure is shown when
one of the values its writing may mean is among the values the page's text may mean.
"""

from __future__ import annotations

import time

import pytest

from src.domains.interactive_pages.figures import figures_in, figures_of

pytestmark = pytest.mark.unit


def _shown(value: str, page: str) -> bool:
    """Whether every number of a value is among those a page's text writes."""
    seen = figures_in(page)
    return all(readings & seen for readings in figures_of(value))


@pytest.mark.parametrize(
    ("value", "page"),
    [
        # A decimal comma and a decimal point write the same number, zeros apart.
        ("14,50", "Moyenne : 14.5"),
        ("14.5", "14,50 / 20"),
        ("16", "16,0"),
        ("16,00", "16"),
        ("07", "7"),
        ("0,5", "0.50"),
        ("12,5 %", "12.5%"),
        # Digits grouped by three, by whatever groups them, are one number.
        ("1\u00a0234,56", "1234.56"),
        ("1\u202f234,56 €", "1,234.56"),
        ("1 234,56", "1.234,56"),
        ("1234,56", "1\u202f234,56"),
        ("12 345 678", "12,345,678"),
        ("1'234", "1234"),
        # Three digits after one mark: a thousand in one language, a decimal in another.
        ("1,234", "1234"),
        ("1,234", "1.234"),
        ("1.234", "1\u00a0234"),
        # A date or a ratio is its numbers, whatever joins them.
        ("03/09/2025", "3 septembre 2025, page 9"),
        ("12.01.2025", "12/01/2025"),
        ("2025-09-03", "03/09/2025"),
        ("14/20", "14 sur 20"),
        ("14:30", "14 h 30"),
        ("-3,5", "\u22123.5"),
        # Two numbers a page writes side by side read like one grouped number: either
        # reading is what the page may mean, and neither figure is counted missing.
        ("12", "Rang 12 345 points"),
        ("345", "Rang 12 345 points"),
        ("12345", "Rang 12 345 points"),
    ],
)
def test_a_figure_is_shown_whatever_way_the_page_writes_it(value: str, page: str) -> None:
    assert _shown(value, page)


@pytest.mark.parametrize(
    ("value", "page"),
    [
        ("14,50", "14.6"),
        ("14,50", "1450"),
        ("14,5", "145"),
        ("1 234,56", "1 234"),
        ("1234", "1 235"),
        ("16,28", "16 puis 28"),
        ("2025", "20 25"),
        ("12", "T12 et 12e"),
        ("7", "17, 70 et 0.7"),
        ("03/09/2025", "3 septembre"),
    ],
)
def test_a_figure_the_page_does_not_write_is_not_shown(value: str, page: str) -> None:
    assert not _shown(value, page)


@pytest.mark.parametrize("value", ["Nage libre", "", "T1", "1ER", "CM2", "—", "n/a"])
def test_a_value_that_writes_no_number_asks_for_none(value: str) -> None:
    assert figures_of(value) == []


def test_every_number_of_a_value_is_asked_for() -> None:
    assert len(figures_of("du 03/09 au 12/09/2025")) == 5
    assert len(figures_of("1\u00a0234,56 € sur 2 000")) == 2


@pytest.mark.parametrize("written", ["1.234,567.89", "12,34,56.7"])
def test_marks_that_group_no_single_number_join_several(written: str) -> None:
    # Two kinds of mark interleaved, or runs that are no groups of three: no language
    # writes ONE number so. Each run of digits is then a number of its own.
    assert len(figures_of(written)) == 4


def test_a_text_that_touches_a_letter_is_a_word_never_a_number() -> None:
    assert figures_in("Groupe T12, 3e ligne, CM2") == set()


@pytest.mark.parametrize(
    "text",
    [
        # Thousands of groups that end against a letter: the last group is given back once.
        "1 " + "111 " * 30_000 + "111x",
        "1" * 120_000 + "x",
        "1.1" * 40_000 + "x",
        "1,5 " * 30_000,
    ],
    ids=["groups", "digits", "marks", "decimals"],
)
def test_the_numbers_of_a_long_text_are_read_in_time_that_follows_its_length(text: str) -> None:
    # What a page shows is read whole, and a page may show anything (ADR-326): measured
    # 2026-12-24, 5 ms for 8 000 groups. A reading that went quadratic would take minutes.
    started = time.perf_counter()

    figures_in(text)

    assert time.perf_counter() - started < 2.0
