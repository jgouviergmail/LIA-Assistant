"""A local correction stays interactive and preserves the edit-distance grading contract."""

from itertools import product
from time import perf_counter

import pytest

from src.core.constants import LANGUAGE_DRILL_ITEMS_MAX, LANGUAGE_LINE_MAX_CHARS
from src.domains.language_learning.answers import Grade, grade

pytestmark = pytest.mark.unit


def _reference_distance(left: str, right: str) -> int:
    """Independent unrestricted matrix oracle for the optimized production reader."""
    table = [[0] * (len(right) + 1) for _ in range(len(left) + 1)]
    for row in range(len(left) + 1):
        table[row][0] = row
    for column in range(len(right) + 1):
        table[0][column] = column
    for row, a in enumerate(left, 1):
        for column, b in enumerate(right, 1):
            table[row][column] = min(
                table[row - 1][column] + 1,
                table[row][column - 1] + 1,
                table[row - 1][column - 1] + (a != b),
            )
    return table[-1][-1]


@pytest.mark.parametrize("prefix", ["", "prefix", "longerprefix"])
def test_bounded_comparison_preserves_every_edit_shape(prefix: str) -> None:
    forms = [prefix + "".join(chars) for n in range(4) for chars in product("ab𠀀", repeat=n)]
    for target, given in product(forms, repeat=2):
        expected: Grade = "wrong"
        allowance = 0 if len(target) < 5 else 1 if len(target) < 12 else 2
        if given and target == given:
            expected = "exact"
        elif given and 0 < _reference_distance(target, given) <= allowance:
            expected = "typo"
        assert grade([target], given, "en") == expected, (target, given)


def test_a_whole_set_of_long_wrong_answers_does_not_block_the_event_loop() -> None:
    """One second leaves ample CI margin for this synchronous, request-path batch."""
    width = LANGUAGE_LINE_MAX_CHARS
    expected = [letter * width for letter in "acde"]
    start = perf_counter()
    for _ in range(LANGUAGE_DRILL_ITEMS_MAX):
        assert grade(expected, "b" * width, "en") == "wrong"
    assert perf_counter() - start < 1.0
