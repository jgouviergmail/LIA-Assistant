"""The notebook publishes the bounds its doors enforce, so a form can hold to them (ADR-184).

A field the browser lets the person fill past what the store accepts is a refusal the person
could not see coming: every bound a notebook form needs travels with the page that feeds it, and
is the one the request schema applies.
"""

from __future__ import annotations

import pytest
from pydantic import ValidationError

from src.domains.language_learning.notebook_schemas import EntryCreate, NotebookPage

pytestmark = pytest.mark.unit


def _entry(**words: str) -> EntryCreate:
    fields = {"term": "il binario", "gloss": "the platform", "example": "", "note": ""}
    fields.update(words)
    return EntryCreate(language="it", kind="word", **fields)


@pytest.mark.parametrize(
    ("field", "bound"),
    [
        ("term", "term_chars"),
        ("gloss", "gloss_chars"),
        ("example", "example_chars"),
        ("note", "note_chars"),
    ],
)
def test_a_published_bound_is_the_one_the_door_enforces(field: str, bound: str) -> None:
    limit = getattr(NotebookPage(items=[], total=0, offset=0).bounds, bound)

    _entry(**{field: "x" * limit})
    with pytest.raises(ValidationError):
        _entry(**{field: "x" * (limit + 1)})


def test_the_page_says_how_many_entries_a_notebook_holds_and_shows() -> None:
    page = NotebookPage(items=[], total=0, offset=0)

    assert page.bounds.entries_max > page.bounds.page_size == page.limit
