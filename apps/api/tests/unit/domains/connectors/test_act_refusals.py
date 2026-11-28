"""What a provider failure amounts to, in ONE place every surface reads (ADR-303, ADR-221).

The classification lives with the providers' error types: the workbench's refusals and the SMS
sending door both read it, so « may this act have happened? » has one answer everywhere.
"""

from __future__ import annotations

import httpx
import pytest

from src.core.exceptions import AuthenticationError, ConnectorAPIError, RateLimitError
from src.domains.connectors.act_refusals import (
    OUTCOME_UNKNOWN,
    PROVIDER_RATE_LIMITED,
    PROVIDER_REFUSED,
    PROVIDER_UNAVAILABLE,
    RECONNECT_REQUIRED,
    classify_provider_failure,
)
from src.domains.workbench.errors import refusal_for

pytestmark = pytest.mark.unit

_REQUEST = httpx.Request("POST", "https://provider.example/send")


def _api_error(status: int) -> ConnectorAPIError:
    return ConnectorAPIError(connector_type="google_gmail", status_code=status, detail="x")


def _wrapped(cause: BaseException) -> RuntimeError:
    try:
        raise RuntimeError("client failure") from cause
    except RuntimeError as error:
        return error


_CASES: list[tuple[str, BaseException, bool, str]] = [
    ("lost-answer-act", httpx.ReadTimeout("t", request=_REQUEST), True, OUTCOME_UNKNOWN),
    ("lost-answer-read", httpx.ReadTimeout("t", request=_REQUEST), False, PROVIDER_UNAVAILABLE),
    ("never-left-act", httpx.ConnectError("c", request=_REQUEST), True, PROVIDER_UNAVAILABLE),
    ("wrapped-never-left", _wrapped(httpx.ConnectTimeout("c")), True, PROVIDER_UNAVAILABLE),
    ("wrapped-lost-answer", _wrapped(httpx.ReadTimeout("t")), True, OUTCOME_UNKNOWN),
    ("throttled", _api_error(429), True, PROVIDER_RATE_LIMITED),
    ("refused", _api_error(400), True, PROVIDER_REFUSED),
    ("server-error", _api_error(503), True, PROVIDER_UNAVAILABLE),
    ("auth", AuthenticationError(), True, RECONNECT_REQUIRED),
    (
        "rate-limit-error",
        RateLimitError(limit=1, window_seconds=60, retry_after=3),
        True,
        PROVIDER_RATE_LIMITED,
    ),
    ("unclassified-act", RuntimeError("boom"), True, OUTCOME_UNKNOWN),
    ("unclassified-read", RuntimeError("boom"), False, PROVIDER_UNAVAILABLE),
]


@pytest.mark.parametrize(
    ("error", "act", "expected"),
    [case[1:] for case in _CASES],
    ids=[case[0] for case in _CASES],
)
def test_a_provider_failure_is_classified_by_type_and_status(
    error: BaseException, act: bool, expected: str
) -> None:
    code, _facts = classify_provider_failure(error, act=act)
    assert code == expected


@pytest.mark.parametrize(
    ("error", "act"),
    [(case[1], case[2]) for case in _CASES],
    ids=[case[0] for case in _CASES],
)
def test_the_workbench_reads_the_same_classification(error: BaseException, act: bool) -> None:
    assert refusal_for(error, act=act) == classify_provider_failure(error, act=act)


def test_a_throttle_passes_its_wait_on() -> None:
    error = RateLimitError(limit=1, window_seconds=60, retry_after=7)
    assert classify_provider_failure(error, act=True) == (PROVIDER_RATE_LIMITED, {"retry_after": 7})
