"""What a level means is read through two predicates only, and `full` is not offered yet."""

import pytest

from src.domains.external_access.vocabulary import (
    AccessLevel,
    level_allows_acts,
    level_dispenses,
)

pytestmark = pytest.mark.unit


def test_only_read_withholds_the_acting_tools() -> None:
    assert not level_allows_acts(AccessLevel.READ)
    assert level_allows_acts(AccessLevel.STANDARD) and level_allows_acts(AccessLevel.FULL)


def test_only_full_dispenses() -> None:
    assert level_dispenses(AccessLevel.FULL)
    assert not level_dispenses(AccessLevel.STANDARD) and not level_dispenses(AccessLevel.READ)
