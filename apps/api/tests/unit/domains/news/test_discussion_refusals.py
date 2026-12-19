"""News' refusals as a discussion reads them: by what News declares, never guessed.

News answers 409 for several things (a selection that moved, a job busy, a conflict, a
switch off): only the code it declares for a moved selection reads as a stale
continuation. Any other refusal is said as it is, so the source gateway reports a source
it could not read instead of a fact gone stale.
"""

from __future__ import annotations

import pytest

from src.core.exceptions import BaseAPIException, ResourceConflictError, ResourceNotFoundError
from src.domains.news.discussion_source import _raise_as_fact
from src.domains.news.errors import NewsError, refuse

pytestmark = pytest.mark.unit


def _refusal(code: NewsError, status: int) -> BaseAPIException:
    """A refusal exactly as News raises it."""
    with pytest.raises(BaseAPIException) as raised:
        refuse(code, status)
    return raised.value


def test_a_selection_that_moved_is_a_stale_continuation() -> None:
    with pytest.raises(ResourceConflictError) as stale:
        _raise_as_fact(_refusal(NewsError.STALE_CURSOR, 409), None)

    assert stale.value.detail == {"error_code": "STALE_CURSOR"}


@pytest.mark.parametrize("code", [NewsError.BUSY, NewsError.CONFLICT, NewsError.DISABLED])
def test_another_conflict_is_said_as_it_is(code: NewsError) -> None:
    refusal = _refusal(code, 409)

    with pytest.raises(BaseAPIException) as said:
        _raise_as_fact(refusal, None)

    assert said.value is refusal


def test_an_article_no_longer_there_is_a_fact_gone() -> None:
    with pytest.raises(ResourceNotFoundError):
        _raise_as_fact(
            _refusal(NewsError.NOT_FOUND, 404), "news:00000000-0000-0000-0000-000000000001"
        )
