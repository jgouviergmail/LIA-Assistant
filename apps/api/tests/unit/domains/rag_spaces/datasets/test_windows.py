"""What one transcription call reads of a document, and what a type decision sees of a set."""

from __future__ import annotations

import pytest

from src.domains.rag_spaces.datasets.windows import (
    LINE_CHARS,
    extracts_of,
    windows_of,
    wrapped_lines,
)

pytestmark = pytest.mark.unit


def test_a_short_document_is_one_window() -> None:
    lines = wrapped_lines("Fiche de Camille\nNage libre 16,28\n\nSérieux.", 100)

    windows = windows_of(lines, 100)

    assert lines == ["Fiche de Camille", "Nage libre 16,28", "", "Sérieux."]
    assert [(window.first_line, window.text) for window in windows] == [
        (0, "Fiche de Camille\nNage libre 16,28\n\nSérieux.")
    ]


def test_a_long_document_is_cut_at_line_boundaries_and_every_line_is_read_once() -> None:
    lines = [f"ligne {number:03d} " + "x" * 20 for number in range(40)]

    windows = windows_of(lines, 200)

    assert len(windows) > 1
    assert all(len(window.text) <= 200 for window in windows)
    # Contiguous, in order, nothing twice and nothing left out.
    assert [line for window in windows for line in window.lines] == lines
    assert [window.first_line for window in windows] == [
        sum(len(before.lines) for before in windows[:at]) for at in range(len(windows))
    ]
    assert all(
        window.holds(window.first_line) and not window.holds(window.first_line - 1)
        for window in windows
    )


def test_a_line_longer_than_a_window_is_wrapped_at_a_space() -> None:
    line = " ".join(f"mot{number}" for number in range(60))

    wrapped = wrapped_lines(f"titre\n{line}\nfin", 50)

    assert wrapped[0] == "titre" and wrapped[-1] == "fin"
    pieces = wrapped[1:-1]
    assert len(pieces) > 1 and all(len(piece) <= 50 for piece in pieces)
    # No word is cut and none is lost.
    assert " ".join(pieces) == line


def test_a_line_is_never_longer_than_one_the_data_may_keep() -> None:
    # A text laid out with no line break is ONE line: a figure of it left out would
    # have the whole text listed to a repair, then kept as one remark.
    line = " ".join(f"mot{number}" for number in range(900))

    pieces = wrapped_lines(line, 30_000)

    assert len(line) > 5 * LINE_CHARS
    assert len(pieces) > 5 and all(len(piece) <= LINE_CHARS for piece in pieces)
    assert " ".join(pieces) == line


def test_a_word_that_ends_where_the_window_does_stays_in_it() -> None:
    assert wrapped_lines("aa bbb ccc", 6) == ["aa bbb", "ccc"]


def test_a_run_with_no_space_is_cut_where_the_window_ends() -> None:
    run = "0123456789" * 12

    pieces = wrapped_lines(run, 50)

    assert all(len(piece) <= 50 for piece in pieces)
    assert "".join(pieces) == run


def test_a_long_line_that_opens_on_a_space_gives_no_empty_piece() -> None:
    line = " " + "x" * 120

    pieces = wrapped_lines(line, 50)

    assert all(pieces) and all(len(piece) <= 50 for piece in pieces)
    assert "".join(pieces) == line


def test_a_window_is_filled_to_its_size_and_never_past_it() -> None:
    lines = ["a" * 30, "b" * 30, "c" * 30]

    # Two lines and the break between them make 61 characters.
    assert [len(window.lines) for window in windows_of(lines, 61)] == [2, 1]
    assert [len(window.lines) for window in windows_of(lines, 60)] == [1, 1, 1]
    # A line as long as a window is a window, and none is empty: not even before a line
    # nobody wrapped, which is read as a window of its own.
    assert [window.lines for window in windows_of(["x" * 100, "y"], 100)] == [("x" * 100,), ("y",)]
    assert [window.lines for window in windows_of(["x" * 150, "y"], 100)] == [("x" * 150,), ("y",)]


def test_an_empty_document_has_no_window() -> None:
    assert windows_of(wrapped_lines("", 100), 100) == []
    assert windows_of(wrapped_lines(" \n\n ", 100), 100) == []


def test_a_small_set_shows_the_opening_of_every_document() -> None:
    texts = ["a" * 30, "b" * 10, "c" * 20]

    shown = extracts_of(texts, count=12, chars=15)

    # Smallest first: the order of the sizes, each with its whole size.
    assert shown == [(10, "b" * 10), (20, "c" * 15), (30, "a" * 15)]


def test_a_large_set_shows_an_even_sample_that_holds_its_extremes() -> None:
    texts = [str(size % 10) * size for size in range(1, 45)]

    shown = extracts_of(texts, count=5, chars=8)

    sizes = [size for size, _ in shown]
    assert len(shown) <= 5 + 1
    assert sizes == sorted(sizes) and sizes[0] == 1 and sizes[-1] == 44
    # Spread over the sizes, not the first five documents.
    assert sizes[1] - sizes[0] == sizes[2] - sizes[1] > 1
    assert all(len(opening) <= 8 for _, opening in shown)


def test_a_document_with_no_text_is_not_shown() -> None:
    assert extracts_of(["", "  ", "texte"], count=12, chars=10) == [(5, "texte")]
