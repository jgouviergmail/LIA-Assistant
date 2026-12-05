"""A refused request is a warning; a refusal a check reads as its answer is information.

Measured in production (2026-12-04): the home card asked « is the feed's brief still
current? » through the refusals of its evidence check, and the warnings held 63 of them a
day while every request succeeded. Budget refusals of work nobody asked for (the feed's
optional readings) added 47 more.
"""

from unittest.mock import MagicMock, patch

import pytest

from src.core.exceptions import BaseAPIException
from src.domains.news.errors import NewsError, refusals_answer, refuse

pytestmark = pytest.mark.unit


def _levels(logger: MagicMock) -> list[str]:
    """Which level each refusal logged at."""
    return [name for name in ("info", "warning") for _ in getattr(logger, name).call_args_list]


@patch("src.core._exceptions_base.logger")
def test_a_refused_request_is_a_warning(logger: MagicMock) -> None:
    with pytest.raises(BaseAPIException):
        refuse(NewsError.CONFLICT, 409)

    assert _levels(logger) == ["warning"]


@patch("src.core._exceptions_base.logger")
def test_inside_a_check_a_refusal_is_its_answer_and_logs_as_information(
    logger: MagicMock,
) -> None:
    with refusals_answer(), pytest.raises(BaseAPIException):
        refuse(NewsError.CONFLICT, 409)

    assert _levels(logger) == ["info"]
    # Out of the check, a refusal is a refused request again.
    with pytest.raises(BaseAPIException):
        refuse(NewsError.CONFLICT, 409)
    assert _levels(logger) == ["info", "warning"]


@patch("src.core._exceptions_base.logger")
def test_a_check_left_by_an_exception_restores_the_warning(logger: MagicMock) -> None:
    with pytest.raises(BaseAPIException), refusals_answer():
        refuse(NewsError.NOT_FOUND, 404)
    with pytest.raises(BaseAPIException):
        refuse(NewsError.NOT_FOUND, 404)

    assert _levels(logger) == ["info", "warning"]
