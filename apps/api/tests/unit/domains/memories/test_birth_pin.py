"""The pin a memory is born with (ADR-415).

A memory has one of two lifetimes, and its pin says which: pinned, it lasts; unpinned,
it fades when nothing recalls it. The lifetime is decided once, at birth:

- a directive (``procedural``) is always pinned and is never judged;
- whatever the person creates themselves is pinned;
- a fact the extraction learns is pinned unless it was read as passing, by the native
  judgement or by the extraction itself: where nobody said, the pin stays, because a
  lasting fact that fades is the grave error and a passing one that stays only costs room.
"""

from __future__ import annotations

import pytest

from src.domains.memories.models import MemoryCategory
from src.domains.memories.protection import PINNED_AT_CREATION, is_directive, pin_at_birth

pytestmark = pytest.mark.unit

_FACT_CATEGORIES = [
    member.value for member in MemoryCategory if member is not MemoryCategory.PROCEDURAL
]


def test_what_the_person_creates_is_pinned() -> None:
    assert PINNED_AT_CREATION is True


@pytest.mark.parametrize("lasting", [True, False, None])
def test_a_directive_is_pinned_whatever_a_judgement_says(lasting: bool | None) -> None:
    assert pin_at_birth(MemoryCategory.PROCEDURAL.value, lasting) is True


@pytest.mark.parametrize("category", _FACT_CATEGORIES)
def test_a_fact_judged_passing_is_born_unpinned(category: str) -> None:
    assert pin_at_birth(category, False) is False


@pytest.mark.parametrize("category", _FACT_CATEGORIES)
@pytest.mark.parametrize("lasting", [True, None])
def test_a_fact_judged_lasting_or_not_judged_is_born_pinned(
    category: str, lasting: bool | None
) -> None:
    assert pin_at_birth(category, lasting) is True


def test_only_the_procedural_category_is_a_directive() -> None:
    assert is_directive(MemoryCategory.PROCEDURAL.value) is True
    assert [is_directive(category) for category in _FACT_CATEGORIES] == [False] * len(
        _FACT_CATEGORIES
    )
    assert is_directive(None) is False
