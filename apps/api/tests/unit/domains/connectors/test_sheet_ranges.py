"""Cells named in A1 notation, read once for every road that names them.

The OneDrive client addresses Graph with them, and a spreadsheet write — drafted by its tool
or edited on its card — is held by them to the rule both providers apply: a rectangle holds
its values or refuses them; one cell names where they start. What this reader cannot read (a
column, a named range) it does not judge: the provider does.
"""

from __future__ import annotations

import pytest

from src.domains.connectors.sheet_ranges import Cells, cells, column_letters, overflows

pytestmark = pytest.mark.unit


@pytest.mark.parametrize(
    ("a1_range", "named"),
    [
        ("B2", Cells(column=2, row=2)),
        ("b2", Cells(column=2, row=2)),
        ("B2:C3", Cells(column=2, row=2, columns=2, rows=2)),
        ("AA10:AB10", Cells(column=27, row=10, columns=2, rows=1)),
    ],
)
def test_a_cell_or_a_rectangle_is_read(a1_range: str, named: Cells) -> None:
    assert cells(a1_range) == named


@pytest.mark.parametrize(
    "a1_range",
    ["", "B", "2", "A1:B", "A:C", "Feuil!A1", "A1')/x", "A1;B2", "A0", "ABCD1", "$A$1", "B2:A1"],
)
def test_what_names_no_plain_cell_or_rectangle_is_not_read(a1_range: str) -> None:
    """A rectangle named backwards is no plain one either: which corner starts is unsaid."""
    assert cells(a1_range) is None


@pytest.mark.parametrize("number", [1, 2, 26, 27, 52, 53, 702, 703, 16384])
def test_a_column_s_letters_read_back_as_its_number(number: int) -> None:
    named = cells(f"{column_letters(number)}1")

    assert named is not None and named.column == number


class TestWhatARectangleHolds:
    def test_one_cell_holds_any_rows_written_from_it(self) -> None:
        assert not overflows("B2", [["1", "2", "3"]] * 40)

    def test_a_rectangle_holds_values_its_size_or_smaller(self) -> None:
        assert not overflows("A1:B2", [["1", "2"], ["3", "4"]])
        assert not overflows("A1:B2", [["1"]])

    def test_one_row_too_many_overflows(self) -> None:
        assert overflows("A1:A2", [["1"], ["2"], ["3"]])

    def test_one_cell_too_wide_overflows(self) -> None:
        assert overflows("A1:B2", [["1", "2"], ["3", "4", "5"]])

    @pytest.mark.parametrize("a1_range", ["A:C", "Budget", "A1:B", "B2:A1"])
    def test_a_range_this_reader_cannot_read_is_left_to_the_provider(self, a1_range: str) -> None:
        assert not overflows(a1_range, [["1"]] * 40)
