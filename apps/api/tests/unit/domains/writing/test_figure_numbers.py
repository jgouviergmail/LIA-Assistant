"""A chart's values are held to the numbers the selection holds, under every plausible reading.

What must hold: a figure written the French, English, German, Swiss or Chinese way is found;
a spelling that may mean two numbers yields both; a table cell is one figure where selected
words may be several; a number the selection does not hold is in no reading; a value the
model returns is accepted only as plain digits.
"""

from decimal import Decimal

import pytest

from src.domains.writing.figure_numbers import canonical_number, written_numbers

pytestmark = pytest.mark.unit

NARROW = "\N{NARROW NO-BREAK SPACE}"
NBSP = "\N{NO-BREAK SPACE}"
MINUS = "\N{MINUS SIGN}"
EN_DASH = "\N{EN DASH}"


def _numbers(*values: str) -> frozenset[Decimal]:
    return frozenset(Decimal(value) for value in values)


@pytest.mark.parametrize(
    ("cell", "expected"),
    [
        ("12", _numbers("12")),
        ("1234,5 kg", _numbers("1234.5")),
        ("1234.5 kg", _numbers("1234.5")),
        # Both marks: the last one is the decimal mark.
        ("1.234,56 €", _numbers("1234.56")),
        ("$1,234.56", _numbers("1234.56")),
        # The same mark twice can only group digits.
        ("1.234.567", _numbers("1234567")),
        ("1,234,567", _numbers("1234567")),
        # Spaced groups are one figure, whatever the space.
        ("12 345", _numbers("12345")),
        (f"1{NARROW}250,50 €", _numbers("1250.5")),
        (f"2{NBSP}500{NBSP}000", _numbers("2500000")),
        ("1'234.5", _numbers("1234.5")),
        # A unit glued to the figure does not hide it.
        ("120km", _numbers("120")),
        ("45 %", _numbers("45")),
        ("0,5", _numbers("0.5")),
        (".5", _numbers("0.5")),
        # Several figures in one cell stay apart.
        ("12 / 15", _numbers("12", "15")),
        ("15 000 20 000", _numbers("15000", "20000")),
    ],
)
def test_a_table_cell_is_read_as_the_figures_it_holds(
    cell: str, expected: frozenset[Decimal]
) -> None:
    assert written_numbers(cell, cell=True) == expected


def test_a_single_mark_before_three_digits_reads_both_ways() -> None:
    # Twelve hundred and thirty-four in London, one and a quarter in Paris.
    assert written_numbers("1,234", cell=True) == _numbers("1.234", "1234")
    assert written_numbers("1.234", cell=True) == _numbers("1.234", "1234")
    # Not three digits after the mark: a decimal part, nothing else.
    assert written_numbers("1,23", cell=True) == _numbers("1.23")
    # A leading zero is never a digit group.
    assert written_numbers("0,500", cell=True) == _numbers("0.5")


def test_a_cell_that_cannot_be_one_number_is_read_as_its_parts() -> None:
    assert written_numbers("12,15,18", cell=True) == _numbers("12", "15", "18")
    assert written_numbers("12.05.2024", cell=True) == _numbers("12", "5", "2024")


@pytest.mark.parametrize("space", [" ", NBSP, NARROW, "\N{THIN SPACE}", "'"])
def test_spaced_digit_groups_in_words_read_as_one_figure_and_as_their_parts(space: str) -> None:
    # One figure in a sentence, two neighbouring cells in a row copied as text.
    assert written_numbers(f"12{space}345") >= _numbers("12345", "12", "345")


@pytest.mark.parametrize(
    ("text", "held"),
    [
        # A series typed without a space is its items, never one long figure.
        ("12,15,18", _numbers("12", "15", "18")),
        # A row copied as text: a year beside a value, a label beside two values.
        ("2023,120", _numbers("2023", "120", "2023.120")),
        ("Jan,120,135", _numbers("120", "135")),
        # A grouped figure may also be three neighbours.
        ("1,234,567", _numbers("1234567", "1", "234", "567")),
        # Chinese writes a word and its figure without a space.
        ("一月销售额为123万元，二月为145万元", _numbers("123", "145")),
        # ... so a dash after a word may open a number or join two things: both stand.
        ("同比-5%", _numbers("-5", "5")),
        ("1月-3月", _numbers("1", "3", "-3")),
        ("p < .05", _numbers("0.05")),
    ],
)
def test_selected_words_hold_every_plausible_reading(text: str, held: frozenset[Decimal]) -> None:
    assert written_numbers(text) >= held


def test_a_series_is_never_read_as_one_figure_it_cannot_be() -> None:
    assert Decimal("121518") not in written_numbers("12,15,18")
    assert Decimal("12052024") not in written_numbers("12.05.2024")


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("écart -5", _numbers("-5")),
        (f"écart {MINUS}5,5", _numbers("-5.5")),
        # A word processor turns a typed hyphen into a dash.
        (f"écart {EN_DASH}5", _numbers("-5")),
        ("+7", _numbers("7")),
        ("-$1,234.56", _numbers("-1234.56")),
        ("(-45)", _numbers("-45")),
    ],
)
def test_a_sign_belongs_to_its_number(text: str, expected: frozenset[Decimal]) -> None:
    assert written_numbers(text, cell=True) == expected


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        # A dash after a figure, a unit or a word joins two things: it is no sign.
        ("2020-2021", _numbers("2020", "2021")),
        (f"2010{EN_DASH}2015", _numbers("2010", "2015")),
        ("5%-10%", _numbers("5", "10")),
        ("COVID-19", _numbers("19")),
    ],
)
def test_a_dash_between_two_things_is_not_a_sign(text: str, expected: frozenset[Decimal]) -> None:
    assert written_numbers(text, cell=True) == expected


def test_a_sign_reaches_the_first_item_of_a_list_only() -> None:
    assert written_numbers("-5,7,9") >= _numbers("-5", "7", "9")
    assert Decimal("-7") not in written_numbers("-5,7,9")


def test_a_bracketed_number_reads_as_a_count_and_as_a_loss() -> None:
    assert written_numbers("Paris (45)", cell=True) == _numbers("45", "-45")


def test_a_number_after_a_latin_letter_is_a_code() -> None:
    assert written_numbers("format A4, version v2, item_3") == frozenset()


def test_a_figure_the_selection_does_not_hold_is_in_no_reading() -> None:
    held = written_numbers(f"Janvier 1{NARROW}250,50 € ; février 980 €")
    assert Decimal("1250.5") in held
    assert Decimal("980") in held
    assert Decimal("1251") not in held
    assert Decimal("98") not in held
    assert Decimal("125050") not in held


def test_a_number_too_long_for_a_scale_is_not_a_value() -> None:
    assert written_numbers("1234567890123456", cell=True) == frozenset()
    assert Decimal("1.1234567") not in written_numbers("1,1234567", cell=True)


def test_a_long_run_of_digits_is_read_in_linear_time() -> None:
    # A selection is bounded, and its reading must stay proportional to it.
    text = " ".join(["123 456 789,12"] * 800) + " " + "9" * 4000
    assert Decimal("123456789.12") in written_numbers(text)


@pytest.mark.parametrize(
    ("spelled", "expected"),
    [("12", "12"), (" 12.50 ", "12.5"), ("-3.25", "-3.25"), ("0", "0")],
)
def test_a_plain_number_is_a_value(spelled: str, expected: str) -> None:
    assert canonical_number(spelled) == Decimal(expected)


@pytest.mark.parametrize(
    "spelled", ["", "1,5", "1 234", "12%", "1e3", "+4", "NaN", "12.", ".5", "1.1234567", "--1"]
)
def test_anything_else_is_not_a_value(spelled: str) -> None:
    assert canonical_number(spelled) is None
