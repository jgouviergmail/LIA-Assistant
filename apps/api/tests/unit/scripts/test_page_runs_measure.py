"""The bench of page runs reads a run against the table, and says every fact that differs.

A bench that could not tell a run that differs from the table would prove nothing on a
real browser: its oracle is checked here, without one.
"""

from __future__ import annotations

import pytest

from scripts.rag_bench.measure_page_runs import row_of, said, sized_row, sizes_of
from scripts.rag_bench.page_run_corpus import CASES, PageCase, mismatches
from src.domains.interactive_pages.run_check import FieldShown
from src.domains.interactive_pages.verdict import NotRun, PageDefect, PageVerdict

pytestmark = pytest.mark.unit


def _as_the_table_says(case: PageCase, **changed: object) -> PageVerdict:
    facts: dict[str, object] = {
        "ran": True,
        "defects": tuple(PageDefect(defect) for defect in case.defects),
        "shows": case.shows,
        "fields": (FieldShown("score", case.held, case.shown),),
        "documents": 4,
        "documents_absent": case.absent,
        "settled": case.settled,
        "controls": 4,
        "pressed": 7,
        "seconds": 0.5,
    }
    return PageVerdict(**{**facts, **changed})  # type: ignore[arg-type]


@pytest.mark.parametrize("case", CASES, ids=lambda case: case.name)
def test_a_run_that_established_what_the_table_says_differs_in_nothing(case: PageCase) -> None:
    assert mismatches(case, _as_the_table_says(case)) == []


def test_every_fact_that_differs_is_named_with_both_values() -> None:
    case = CASES[0]
    verdict = _as_the_table_says(
        case,
        defects=(PageDefect.MISSING,),
        fields=(FieldShown("score", 76, 40),),
        documents_absent=2,
        settled=False,
    )

    assert mismatches(case, verdict) == [
        "defects: expected (), found ('missing',)",
        "shown: expected 76, found 40",
        "absent: expected 0, found 2",
        "settled: expected True, found False",
    ]


def test_a_run_that_did_not_happen_is_never_read_as_what_the_table_says() -> None:
    assert mismatches(CASES[0], PageVerdict.not_run(NotRun.UNAVAILABLE)) == [
        "ran: expected a run, found none (unavailable)"
    ]


def test_the_sizes_asked_are_read_in_their_order() -> None:
    assert sizes_of("13x40, 50x60") == [(13, 40), (50, 60)]
    assert sizes_of("") == []


@pytest.mark.parametrize("written", ["13", "13x", "x40", "0x40", "a x b", "13x40;50x60"])
def test_a_size_that_is_no_two_numbers_is_refused(written: str) -> None:
    with pytest.raises(ValueError, match="<documents>x<records>"):
        sizes_of(written)


def test_a_page_differs_when_any_of_its_runs_does() -> None:
    case = CASES[0]
    runs = [
        _as_the_table_says(case, seconds=0.4),
        _as_the_table_says(case, settled=False, seconds=0.9),
        _as_the_table_says(case, seconds=0.6),
    ]

    row = row_of(case, runs)

    assert row["as_the_table_says"] is False
    assert row["differing"] == ["settled: expected True, found False"]
    assert (row["seconds"], row["seconds_median"]) == ([0.4, 0.9, 0.6], 0.6)
    assert "DIFFERS: settled: expected True, found False" in said(row)


def test_a_page_as_the_table_says_is_said_so_with_its_durations() -> None:
    row = row_of(CASES[0], [_as_the_table_says(CASES[0])])

    assert said(row).startswith(CASES[0].name)
    assert "as the table says | [0.5] s | controls 4 pressed 7" in said(row)


def test_a_run_on_larger_data_is_told_by_its_counts() -> None:
    verdict = _as_the_table_says(CASES[0], fields=(FieldShown("score", 925, 925),), seconds=0.66)

    assert sized_row(13, 40, "a tab per document", verdict) == {
        "page": "a tab per document",
        "documents": 13,
        "records": 40,
        "ran": True,
        "defects": [],
        "shown": 925,
        "held": 925,
        "settled": True,
        "pressed": 7,
        "seconds": 0.66,
    }
