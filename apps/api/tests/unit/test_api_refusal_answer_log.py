"""A refusal is logged and counted where it is ANSWERED, once (ADR-023 amendment 2026-12-13).

Constructing an API exception used to log at its level and count an HTTP error, wherever
it was raised: 349 sites catch one to decide something (a consent probe, a stale check, a
fallback), and each probe was logged as a refused request — a daily
``authorization_failed`` from a routine that refused nothing (measured 2026-12-13). The
API's exception handler is the door that turns a refusal into an answer: it logs at the
level the refusal declares, counts it under the route that answered, and answers exactly
as FastAPI does.
"""

from typing import Any

import httpx
import pytest
from fastapi import FastAPI
from prometheus_client import REGISTRY

from src.core import _exceptions_base
from src.core.exceptions import AuthorizationError, BaseAPIException, ResourceNotFoundError
from src.main import _api_exception_handler

pytestmark = pytest.mark.unit


class _Recorder:
    """Keeps every line the exception module logs, by level."""

    def __init__(self) -> None:
        self.lines: list[tuple[str, str]] = []

    def __getattr__(self, level: str) -> Any:
        return lambda event, **fields: self.lines.append((level, event))


@pytest.fixture
def recorder(monkeypatch: pytest.MonkeyPatch) -> _Recorder:
    recorded = _Recorder()
    monkeypatch.setattr(_exceptions_base, "logger", recorded)
    return recorded


def _counted(endpoint: str) -> float:
    labels = {"status_code": "403", "exception_type": "AuthorizationError", "endpoint": endpoint}
    return REGISTRY.get_sample_value("http_errors_total", labels) or 0.0


async def _get(path: str) -> httpx.Response:
    app = FastAPI()
    app.add_exception_handler(BaseAPIException, _api_exception_handler)  # type: ignore[arg-type]

    @app.get("/items/{item_id}")
    async def refused(item_id: str) -> None:
        raise AuthorizationError(detail={"error_code": "SMS_CONSENT_REQUIRED"})

    @app.get("/probe")
    async def probe() -> dict[str, bool]:
        try:
            raise ResourceNotFoundError("item", "x")
        except ResourceNotFoundError:
            return {"stale": True}

    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app), base_url="http://test"
    ) as client:
        return await client.get(path)


async def test_an_answered_refusal_is_logged_and_counted_once_under_its_route(
    recorder: _Recorder,
) -> None:
    before = _counted("/items/{item_id}")

    response = await _get("/items/42")

    assert response.status_code == 403
    assert response.json() == {"detail": {"error_code": "SMS_CONSENT_REQUIRED"}}
    assert [line for line in recorder.lines if line[0] != "debug"] == [
        ("warning", "authorization_failed")
    ]
    assert _counted("/items/{item_id}") == before + 1


async def test_a_refusal_a_route_catches_to_decide_is_no_answer(recorder: _Recorder) -> None:
    response = await _get("/probe")

    assert response.status_code == 200
    assert [line for line in recorder.lines if line[0] != "debug"] == []
