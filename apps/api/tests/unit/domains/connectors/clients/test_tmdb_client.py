"""The TMDB client: one GET, shaped, retried only where a retry cannot repeat an act.

Every answer is played by an ``httpx.MockTransport``: no request leaves the test.
"""

from __future__ import annotations

import json
from collections.abc import Callable
from typing import Any

import httpx
import pytest
from prometheus_client import REGISTRY
from structlog.testing import capture_logs

from src.core.constants import TMDB_RATE_LIMITED_ATTEMPTS, TMDB_RETRY_AFTER_MAX_SECONDS
from src.domains.connectors.clients import tmdb_client
from src.domains.connectors.clients.tmdb_client import TmdbClient, TmdbError, _retry_after

pytestmark = pytest.mark.unit

KEY = "test-key-never-logged"
Handler = Callable[[httpx.Request], httpx.Response]


@pytest.fixture(autouse=True)
def shaper(monkeypatch: pytest.MonkeyPatch) -> list[str]:
    """The instance shaper, recorded instead of asked of Redis."""
    asked: list[str] = []

    async def wait_for_slot(key: str, *_args: object, **_kwargs: object) -> None:
        asked.append(key)

    monkeypatch.setattr(tmdb_client, "wait_for_slot", wait_for_slot)
    monkeypatch.setattr(tmdb_client.settings, "rate_limit_enabled", True)
    return asked


def _scripted(*responses: httpx.Response | Exception) -> tuple[Handler, list[httpx.Request]]:
    """A transport handler answering ``responses`` in order, and the requests it saw."""
    seen: list[httpx.Request] = []
    queue = list(responses)

    def handle(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        answer = queue.pop(0)
        if isinstance(answer, Exception):
            raise answer
        return answer

    return handle, seen


def _ok(payload: Any = None) -> httpx.Response:
    return httpx.Response(200, json={"results": []} if payload is None else payload)


def _count(outcome: str, endpoint: str = "movie") -> float:
    value = REGISTRY.get_sample_value(
        "media_tmdb_requests_total", {"endpoint": endpoint, "outcome": outcome}
    )
    return value or 0.0


async def _get(
    handler: Handler, path: str = "/movie/now_playing", key: str = KEY
) -> dict[str, Any]:
    async with TmdbClient(key, transport=httpx.MockTransport(handler)) as tmdb:
        return await tmdb.get(path, {"language": "fr-FR", "region": "FR", "page": 1})


async def test_an_answer_is_its_json_and_is_counted(shaper: list[str]) -> None:
    before = _count("ok")
    handler, seen = _scripted(_ok({"page": 1, "results": [{"id": 1}]}))
    payload = await _get(handler)
    assert payload == {"page": 1, "results": [{"id": 1}]}
    assert len(seen) == 1
    query = dict(seen[0].url.params)
    assert query == {"language": "fr-FR", "region": "FR", "page": "1", "api_key": KEY}
    assert seen[0].url.path == "/3/movie/now_playing"
    assert seen[0].headers["accept"] == "application/json"
    assert shaper == ["keyless:instance:tmdb"]
    assert _count("ok") == before + 1


@pytest.mark.parametrize(
    ("status", "reason"),
    [(401, "unauthorized"), (403, "unauthorized"), (404, "not_found"), (400, "refused")],
)
async def test_a_refusal_is_typed_and_never_retried(status: int, reason: str) -> None:
    before = _count(reason)
    handler, seen = _scripted(httpx.Response(status, json={"status_code": 7}))
    with pytest.raises(TmdbError) as raised:
        await _get(handler)
    assert (raised.value.reason, raised.value.status) == (reason, status)
    assert len(seen) == 1
    assert _count(reason) == before + 1


async def test_a_429_is_answered_by_its_retry_after(shaper: list[str]) -> None:
    handler, seen = _scripted(httpx.Response(429, headers={"retry-after": "0"}), _ok())
    assert await _get(handler) == {"results": []}
    assert len(seen) == 2
    # Each attempt is shaped: the retry leaves through the same instance key.
    assert shaper == ["keyless:instance:tmdb"] * 2


async def test_a_429_that_persists_is_rate_limited_after_bounded_attempts() -> None:
    attempts = 1 + TMDB_RATE_LIMITED_ATTEMPTS
    handler, seen = _scripted(
        *[httpx.Response(429, headers={"retry-after": "0"}) for _ in range(attempts + 3)]
    )
    with pytest.raises(TmdbError) as raised:
        await _get(handler)
    assert raised.value.reason == "rate_limited"
    assert len(seen) == attempts


async def test_a_server_failure_is_asked_again_once() -> None:
    handler, seen = _scripted(httpx.Response(502), _ok())
    assert await _get(handler) == {"results": []}
    assert len(seen) == 2

    handler, seen = _scripted(httpx.Response(500), httpx.Response(503), _ok())
    with pytest.raises(TmdbError) as raised:
        await _get(handler)
    assert (raised.value.reason, raised.value.status) == ("unavailable", 503)
    assert len(seen) == 2


async def test_a_transport_failure_is_said_not_retried() -> None:
    handler, seen = _scripted(httpx.ConnectError("refused"))
    with pytest.raises(TmdbError) as raised:
        await _get(handler)
    assert (raised.value.reason, raised.value.status) == ("transport", None)
    assert len(seen) == 1


@pytest.mark.parametrize("body", [b"<html>maintenance</html>", json.dumps([1, 2]).encode()])
async def test_an_answer_that_is_not_a_json_object_is_unreadable(body: bytes) -> None:
    before = _count("unreadable")
    handler, _seen = _scripted(httpx.Response(200, content=body))
    with pytest.raises(TmdbError) as raised:
        await _get(handler)
    assert raised.value.reason == "unreadable"
    assert _count("unreadable") == before + 1


async def test_no_key_asks_nothing(shaper: list[str]) -> None:
    handler, seen = _scripted()
    with pytest.raises(TmdbError) as raised:
        await _get(handler, key="   ")
    assert raised.value.reason == "unauthorized"
    assert seen == []
    assert shaper == []


async def test_the_key_reaches_no_log_and_no_error() -> None:
    handler, _seen = _scripted(httpx.Response(401), httpx.ConnectError(f"boom {KEY}"))
    with capture_logs() as logs:
        for _ in range(2):
            with pytest.raises(TmdbError) as raised:
                await _get(handler)
            assert KEY not in str(raised.value)
    assert logs, "a failure is logged"
    assert all(KEY not in repr(entry) for entry in logs)
    assert {entry["reason"] for entry in logs} == {"unauthorized", "transport"}


async def test_the_endpoint_label_is_the_path_family() -> None:
    before = _count("ok", endpoint="genre")
    handler, _seen = _scripted(_ok({"genres": []}))
    await _get(handler, path="/genre/movie/list")
    assert _count("ok", endpoint="genre") == before + 1


async def test_the_client_closes_its_pool() -> None:
    client = TmdbClient(KEY, transport=httpx.MockTransport(_scripted(_ok())[0]))
    async with client:
        await client.get("/movie/1", {})
    assert client._http.is_closed


@pytest.mark.parametrize(
    ("header", "wait"),
    [
        ("2", 2.0),
        ("120", TMDB_RETRY_AFTER_MAX_SECONDS),
        ("-5", 0.0),
        ("nan", 1.0),
        ("inf", TMDB_RETRY_AFTER_MAX_SECONDS),
        ("Wed, 26 Nov 2026 20:00:00 GMT", 1.0),
        (None, 1.0),
    ],
)
def test_the_wait_a_429_asks_for_is_bounded(header: str | None, wait: float) -> None:
    headers = {"retry-after": header} if header is not None else {}
    assert _retry_after(httpx.Response(429, headers=headers)) == wait


async def test_an_answer_past_its_ceiling_is_unreadable_never_held(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(tmdb_client, "TMDB_RESPONSE_MAX_BYTES", 64)
    handler, seen = _scripted(_ok({"results": [{"id": index} for index in range(100)]}))
    with pytest.raises(TmdbError) as raised:
        await _get(handler)
    assert raised.value.reason == "unreadable"
    assert len(seen) == 1, "an oversized answer is not asked again"


async def test_it_asks_only_the_codings_it_can_bound() -> None:
    handler, seen = _scripted(_ok())
    await _get(handler)
    assert seen[0].headers["accept-encoding"] == tmdb_client.ACCEPT_ENCODING_HEADER
