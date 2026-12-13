"""A refused request is answered as a warning; a refusal a check reads as its answer says nothing.

Measured in production (2026-12-04): the home card asked « is the feed's brief still
current? » through the refusals of its evidence check, and the warnings held 63 of them a
day while every request succeeded. A refusal is recorded where it is ANSWERED (ADR-023
amendment 2026-12-13): one a check catches never is, and logs nothing above DEBUG.
"""

from contextlib import suppress
from unittest.mock import MagicMock, patch

import pytest

from src.core.exceptions import BaseAPIException
from src.domains.news.errors import NewsError, refuse

pytestmark = pytest.mark.unit


def _levels(logger: MagicMock) -> list[str]:
    """Which level each refusal logged at, above DEBUG."""
    return [name for name in ("info", "warning") for _ in getattr(logger, name).call_args_list]


@patch("src.core._exceptions_base.logger")
def test_a_refused_request_is_answered_as_a_warning(logger: MagicMock) -> None:
    with pytest.raises(BaseAPIException) as refused:
        refuse(NewsError.CONFLICT, 409)
    refused.value.record_answer("/api/v1/news/feed")

    assert _levels(logger) == ["warning"]


@patch("src.core._exceptions_base.logger")
def test_a_refusal_a_check_catches_logs_nothing_above_debug(logger: MagicMock) -> None:
    # Read as « stale » by the check that caught it: never answered.
    with suppress(BaseAPIException):
        refuse(NewsError.CONFLICT, 409)

    assert _levels(logger) == []
    assert logger.debug.call_count == 1


@patch("src.core._exceptions_base.logger")
def test_an_ordinary_fact_is_answered_as_information(logger: MagicMock) -> None:
    with pytest.raises(BaseAPIException) as refused:
        refuse(NewsError.NOT_FOUND, 404, log_level="info")
    refused.value.record_answer("/api/v1/news/feed")

    assert _levels(logger) == ["info"]
