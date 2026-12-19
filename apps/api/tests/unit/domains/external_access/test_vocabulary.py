"""What a level means is read through two predicates only, and `full` is not offered yet."""

import pytest

from src.domains.external_access.vocabulary import (
    AccessLevel,
    api_key_level,
    level_allows_acts,
    level_dispenses,
)

pytestmark = pytest.mark.unit


def test_an_api_key_level_is_read_and_never_invented() -> None:
    assert [api_key_level(level.value) for level in AccessLevel] == list(AccessLevel)
    with pytest.raises(ValueError):
        api_key_level(None)
    with pytest.raises(ValueError):
        api_key_level("admin")


def test_only_read_withholds_the_acting_tools() -> None:
    assert not level_allows_acts(AccessLevel.READ)
    assert level_allows_acts(AccessLevel.STANDARD) and level_allows_acts(AccessLevel.FULL)


def test_only_full_dispenses() -> None:
    assert level_dispenses(AccessLevel.FULL)
    assert not level_dispenses(AccessLevel.STANDARD) and not level_dispenses(AccessLevel.READ)
