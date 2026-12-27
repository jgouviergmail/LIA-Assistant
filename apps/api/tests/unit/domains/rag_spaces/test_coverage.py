"""What a search's result says of what it covers.

A search answers a few passages. Told nothing else, a model takes them for the documents:
measured on a real turn (2026-12-23), a page asked about every value of thirteen documents was
built on five passages of four of them. The coverage is the search's own count of what it
shows against what matched and what the spaces hold, in words a model can act on.
"""

from __future__ import annotations

from dataclasses import dataclass
from uuid import UUID, uuid4

import pytest

from src.domains.rag_spaces.coverage import (
    CorpusSizes,
    SpaceSize,
    coverage_of,
    coverage_statement,
    place_lines,
    statement_lines,
)

pytestmark = pytest.mark.unit

LABELS = {
    "chunk_part": "Part {part} of {parts} of this document",
    "chunk_whole": "The whole document (a single part)",
    "coverage": "{shown} shown out of {matched} that matched.",
    "coverage_at_least": "{shown} shown out of at least {matched} that matched.",
    "coverage_all": "All {shown} that matched are shown.",
    "coverage_space": (
        'From {documents_shown} of the {documents} documents of "{space_name}" '
        "({passages} passages)."
    ),
    "coverage_meaning": "A SAMPLE.",
}


@dataclass(frozen=True)
class _Passage:
    document_id: str | None
    space_name: str = "Club"
    chunk_index: int = 0


def _corpus(parts: dict[UUID, int], *, documents: int, passages: int) -> tuple[CorpusSizes, UUID]:
    space = uuid4()
    return (
        CorpusSizes(
            parts=parts,
            space_of=dict.fromkeys(parts, space),
            spaces={space: SpaceSize(documents=documents, passages=passages)},
        ),
        space,
    )


def test_a_result_says_what_it_shows_of_what_matched_and_of_what_its_space_holds() -> None:
    first, second = uuid4(), uuid4()
    sizes, _space = _corpus({first: 7, second: 12}, documents=13, passages=138)
    passages = [_Passage(str(first)), _Passage(str(first)), _Passage(str(second))]

    coverage = coverage_of(passages, sizes, matched=24, more_may_match=False)

    assert (coverage.shown, coverage.matched, coverage.partial) == (3, 24, True)
    (space,) = coverage.spaces
    assert (space.name, space.documents_shown, space.documents, space.passages) == (
        "Club",
        2,
        13,
        138,
    )
    assert coverage_statement(LABELS, coverage) == (
        '3 shown out of 24 that matched. From 2 of the 13 documents of "Club" (138 passages). '
        "A SAMPLE."
    )


def test_a_search_that_stopped_looking_says_at_least() -> None:
    document = uuid4()
    sizes, _space = _corpus({document: 40}, documents=1, passages=40)

    coverage = coverage_of([_Passage(str(document))], sizes, matched=15, more_may_match=True)

    assert coverage.partial is True
    assert coverage_statement(LABELS, coverage).startswith(
        "1 shown out of at least 15 that matched."
    )


def test_a_result_that_holds_all_there_is_claims_no_sample() -> None:
    # Every passage that matched, every document of the space, each one whole.
    first, second = uuid4(), uuid4()
    sizes, _space = _corpus({first: 1, second: 1}, documents=2, passages=2)

    coverage = coverage_of(
        [_Passage(str(first)), _Passage(str(second))], sizes, matched=2, more_may_match=False
    )

    assert (coverage.partial, coverage.sample) == (False, False)
    assert coverage_statement(LABELS, coverage) == (
        'All 2 that matched are shown. From 2 of the 2 documents of "Club" (2 passages).'
    )


@pytest.mark.parametrize(
    ("parts", "documents", "why"),
    [
        (3, 1, "a document of several parts is not held whole by one of them"),
        (1, 5, "other documents of the space are not shown"),
    ],
)
def test_all_that_matched_is_still_a_sample_of_what_the_space_holds(
    parts: int, documents: int, why: str
) -> None:
    document = uuid4()
    sizes, _space = _corpus({document: parts}, documents=documents, passages=parts)

    coverage = coverage_of([_Passage(str(document))], sizes, matched=1, more_may_match=False)

    assert (coverage.partial, coverage.sample) == (False, True), why
    assert coverage_statement(LABELS, coverage).endswith("A SAMPLE.")


def test_what_matched_is_never_said_below_what_is_shown() -> None:
    # A reranking may serve a passage the semantic gate did not admit.
    document = uuid4()
    sizes, _space = _corpus({document: 9}, documents=1, passages=9)

    coverage = coverage_of([_Passage(str(document))] * 3, sizes, matched=1, more_may_match=False)

    assert (coverage.shown, coverage.matched, coverage.partial) == (3, 3, False)


def test_each_space_touched_is_said_in_the_order_its_passages_come() -> None:
    first, second = uuid4(), uuid4()
    club, accounts = uuid4(), uuid4()
    sizes = CorpusSizes(
        parts={first: 2, second: 2},
        space_of={first: club, second: accounts},
        spaces={club: SpaceSize(9, 40), accounts: SpaceSize(18, 60)},
    )
    passages = [_Passage(str(second), "Comptes"), _Passage(str(first), "Club")]

    coverage = coverage_of(passages, sizes, matched=2, more_may_match=False)

    assert [(space.name, space.documents) for space in coverage.spaces] == [
        ("Comptes", 18),
        ("Club", 9),
    ]


def test_a_passage_whose_document_was_not_counted_is_a_sample_and_names_no_space() -> None:
    coverage = coverage_of(
        [_Passage(None), _Passage(str(uuid4()))], CorpusSizes(), matched=2, more_may_match=False
    )

    assert (coverage.spaces, coverage.sample) == ((), True)
    assert coverage_statement(LABELS, coverage) == "All 2 that matched are shown. A SAMPLE."


def test_a_result_that_shows_nothing_says_nothing_of_its_coverage() -> None:
    coverage = coverage_of([], CorpusSizes(), matched=0, more_may_match=False)

    assert (coverage.shown, coverage.partial) == (0, False)
    assert coverage_statement(LABELS, coverage) == ""


def test_the_statement_can_leave_the_spaces_names_to_the_data() -> None:
    # A tool's own header carries counts and fixed words alone: a name is data.
    document = uuid4()
    sizes, _space = _corpus({document: 7}, documents=13, passages=138)
    coverage = coverage_of([_Passage(str(document))], sizes, matched=24, more_may_match=False)

    assert coverage_statement(LABELS, coverage, name_spaces=False) == (
        "1 shown out of 24 that matched. A SAMPLE."
    )


@pytest.mark.parametrize(
    ("index", "parts", "place", "line"),
    [
        (0, 7, (1, 7), ["Part 1 of 7 of this document"]),
        (6, 7, (7, 7), ["Part 7 of 7 of this document"]),
        (0, 1, (1, 1), ["The whole document (a single part)"]),
        # Nothing rather than a wrong place: a place its document denies.
        (7, 7, None, []),
        (-1, 7, None, []),
        (0, 0, None, []),
    ],
)
def test_a_passage_says_its_place_in_its_document(
    index: int, parts: int, place: tuple[int, int] | None, line: list[str]
) -> None:
    document = uuid4()
    sizes, _space = _corpus({document: parts}, documents=1, passages=parts)
    passage = _Passage(str(document), chunk_index=index)

    coverage = coverage_of([passage], sizes, matched=1, more_may_match=False)

    assert coverage.place_of(passage) == place
    assert place_lines(LABELS, coverage, passage) == line


def test_a_passage_whose_document_was_not_counted_says_no_place() -> None:
    known, unknown = uuid4(), uuid4()
    sizes, _space = _corpus({known: 4}, documents=1, passages=4)
    passages = [_Passage(str(known)), _Passage(str(unknown)), _Passage(None), _Passage("no id")]

    coverage = coverage_of(passages, sizes, matched=4, more_may_match=False)

    assert [coverage.place_of(passage) for passage in passages] == [(1, 4), None, None, None]
    assert coverage.sample is True


def test_a_result_with_no_coverage_adds_no_line() -> None:
    # A context built by hand, or the application's own knowledge base: nothing is said.
    passage = _Passage(str(uuid4()))

    assert place_lines(LABELS, None, passage) == []
    assert statement_lines(LABELS, None) == []


def test_the_statement_is_the_block_s_last_line_when_there_is_one() -> None:
    document = uuid4()
    sizes, _space = _corpus({document: 7}, documents=13, passages=138)
    coverage = coverage_of([_Passage(str(document))], sizes, matched=24, more_may_match=False)

    assert statement_lines(LABELS, coverage) == [coverage_statement(LABELS, coverage)]
    nothing = coverage_of([], sizes, matched=0, more_may_match=False)
    assert statement_lines(LABELS, nothing) == []
