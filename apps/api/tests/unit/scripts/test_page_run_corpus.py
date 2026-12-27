"""The table of fictional pages a real browser is proved on says what it means.

Each page carries one known fault, and the table states what its run must establish. What
can be checked without a browser is checked here: the data tells every document apart, a
page holds its data and its declaration, and what each page is HELD to show is what the
table says.
"""

from __future__ import annotations

import pytest

from scripts.rag_bench.page_run_corpus import CASES, PageCase, _variant, sheets
from src.domains.interactive_pages.data_slot import declared, without_data
from src.domains.interactive_pages.run_check import held_to_show
from src.domains.interactive_pages.verdict import PageDefect, Shows

pytestmark = pytest.mark.unit


def test_every_document_of_the_data_has_values_no_other_has() -> None:
    held = held_to_show(sheets(), None)

    assert dict(held.fields).keys() == {"discipline", "score", "note", "remark.text"}
    assert sum(len(values) for _, values in held.fields) == 76
    # 8 scores, 8 notes and a remark of its own: a document left out is told apart.
    assert [len(document.own) for document in held.documents] == [17, 17, 17, 17]


def test_the_cases_have_names_of_their_own() -> None:
    names = [case.name for case in CASES]

    assert len(set(names)) == len(names)


@pytest.mark.parametrize("case", CASES, ids=lambda case: case.name)
def test_a_page_of_the_table_holds_its_data_and_says_what_it_declares(case: PageCase) -> None:
    data = sheets()

    page = case.page(data)

    _, held = without_data(page)
    assert held is not None and "sheet-4.pdf" in held
    assert declared(page) == case.declaration


@pytest.mark.parametrize("case", CASES, ids=lambda case: case.name)
def test_what_a_page_is_held_to_show_is_what_the_table_says(case: PageCase) -> None:
    held = held_to_show(sheets(), case.declaration)

    assert held.shows.value == case.shows
    assert sum(len(values) for _, values in held.fields) == case.held
    assert case.shown <= case.held


@pytest.mark.parametrize("case", CASES, ids=lambda case: case.name)
def test_the_faults_of_the_table_are_of_the_vocabulary_in_its_order(case: PageCase) -> None:
    order = [defect.value for defect in PageDefect]

    assert all(defect in order for defect in case.defects)
    assert list(case.defects) == sorted(case.defects, key=order.index)
    assert case.shows in {shows.value for shows in Shows}


def test_a_page_whose_run_must_find_nothing_missing_shows_all_it_is_held_to() -> None:
    for case in CASES:
        misses = "missing" in case.defects
        partial = case.shown < case.held
        # A page that shows a part, or whose run ended early, misses nothing by the table.
        if case.shows != "part" and case.settled:
            assert misses == partial, case.name


def test_a_variant_of_a_page_refuses_a_piece_the_page_does_not_hold() -> None:
    # A fault that was not seeded would be « found » in a page that never changed.
    with pytest.raises(ValueError, match="found 0"):
        _variant("<main></main>", "<nav>", "<nav hidden>")
    with pytest.raises(ValueError, match="found 2"):
        _variant("<p></p><p></p>", "<p>", "<p hidden>")
    assert _variant("<main></main>", "<main>", "<main hidden>") == "<main hidden></main>"
