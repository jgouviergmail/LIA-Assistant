"""Telemetry ingestion endpoint (ADR-178 Phase 4) — bounded and fail-silent.

What must hold:
- anonymous callers: pre-signup funnel accepted, session-only events DROPPED
  silently (never an error — telemetry must not degrade the UX);
- authenticated callers: full client-event set accepted;
- search/vitals route to their bounded Prometheus families (seconds vs ratio);
- out-of-vocabulary values and oversized batches are schema-rejected (422).
"""

from __future__ import annotations

from contextlib import asynccontextmanager
from types import SimpleNamespace
from typing import Any
from unittest.mock import AsyncMock, MagicMock
from uuid import uuid4

import pytest
from fastapi import FastAPI, WebSocket
from fastapi.testclient import TestClient
from structlog.testing import capture_logs

import src.domains.product.repository as repo_module
import src.infrastructure.database as db_module
from src.core.session_dependencies import get_optional_session
from src.domains.product.constants import (
    ANSWER_REFUSAL_PATH_MAX_CHARS,
    MAX_ANSWER_REFUSALS_PER_BATCH,
)
from src.domains.product.router import _rate_limit_product_events, router
from src.domains.product.schemas import MAX_EVENTS_PER_BATCH


class _StubRepo:
    events: list[dict[str, Any]] = []

    def __init__(self, db: Any) -> None:
        self.db = db

    async def record_event(self, **kwargs: Any) -> None:
        _StubRepo.events.append(kwargs)


@pytest.fixture
def client(monkeypatch: pytest.MonkeyPatch) -> TestClient:
    session = MagicMock()
    session.commit = AsyncMock()

    @asynccontextmanager
    async def _fake_ctx():  # noqa: ANN202
        yield session

    monkeypatch.setattr(db_module, "get_db_context", _fake_ctx)
    monkeypatch.setattr(repo_module, "ProductRepository", _StubRepo)
    _StubRepo.events = []

    app = FastAPI()
    app.include_router(router)
    app.dependency_overrides[_rate_limit_product_events] = lambda: None
    app.dependency_overrides[get_optional_session] = lambda: None
    return TestClient(app)


def _authed(client: TestClient) -> TestClient:
    user = SimpleNamespace(id=uuid4())
    client.app.dependency_overrides[get_optional_session] = lambda: user  # type: ignore[union-attr]
    return client


def test_anonymous_funnel_accepted_session_events_dropped(client: TestClient) -> None:
    resp = client.post(
        "/product/events",
        json={
            "events": [
                {"kind": "event", "event_type": "landing_view"},
                {"kind": "event", "event_type": "demo_started"},
                {"kind": "event", "event_type": "pwa_installed"},  # session-only
            ]
        },
    )
    assert resp.status_code == 202
    assert resp.json() == {"accepted": 2, "dropped": 1}
    assert [e["event_type"].value for e in _StubRepo.events] == [
        "landing_view",
        "demo_started",
    ]
    assert all(e["user_id"] is None for e in _StubRepo.events)


def test_showroom_vocabulary_rejected_even_authenticated(client: TestClient) -> None:
    # demo_completed moved to the exclusive showroom vocabulary (P0 program):
    # the ordinary route now schema-rejects it for EVERY caller, so the
    # showroom funnel cannot be polluted through this endpoint.
    for event_type in ("demo_completed", "demo_mission_started"):
        resp = _authed(client).post(
            "/product/events",
            json={"events": [{"kind": "event", "event_type": event_type}]},
        )
        assert resp.status_code == 422


def test_authenticated_full_set_accepted(client: TestClient) -> None:
    resp = _authed(client).post(
        "/product/events",
        json={"events": [{"kind": "event", "event_type": "pwa_installed"}]},
    )
    assert resp.status_code == 202
    assert resp.json() == {"accepted": 1, "dropped": 0}
    assert _StubRepo.events[0]["user_id"] is not None


def test_search_and_vitals_hit_bounded_families(client: TestClient) -> None:
    from src.infrastructure.observability.metrics_product import (
        product_search_total,
        product_web_vital_ratio,
        product_web_vital_seconds,
    )

    search_before = product_search_total.labels(
        surface="settings", outcome="zero_results", device_class="unknown"
    )._value.get()
    lcp_before = product_web_vital_seconds.labels(metric="lcp", device_class="unknown")._sum.get()
    cls_before = product_web_vital_ratio.labels(metric="cls", device_class="unknown")._sum.get()

    resp = client.post(
        "/product/events",
        json={
            "events": [
                {"kind": "search", "surface": "settings", "outcome": "zero_results"},
                {"kind": "vital", "metric": "lcp", "value": 2.5},
                {"kind": "vital", "metric": "cls", "value": 0.07},
                {"kind": "vital", "metric": "lcp"},  # incomplete -> dropped
            ]
        },
    )
    assert resp.status_code == 202
    assert resp.json() == {"accepted": 3, "dropped": 1}
    assert (
        product_search_total.labels(
            surface="settings", outcome="zero_results", device_class="unknown"
        )._value.get()
        == search_before + 1
    )
    assert product_web_vital_seconds.labels(
        metric="lcp", device_class="unknown"
    )._sum.get() == pytest.approx(lcp_before + 2.5)
    assert product_web_vital_ratio.labels(
        metric="cls", device_class="unknown"
    )._sum.get() == pytest.approx(cls_before + 0.07)
    assert _StubRepo.events == []  # search/vitals never touch the database


def test_journey_timings_hit_their_own_family(client: TestClient) -> None:
    """Spec 2026-10-21 O2: four client durations, seconds, no content, their own histogram."""
    from src.infrastructure.observability.metrics_product import product_client_timing_seconds

    names = ("chat_first_token", "dashboard_first_card", "dashboard_all_cards", "dashboard_text")
    before = {
        name: product_client_timing_seconds.labels(metric=name, device_class="unknown")._sum.get()
        for name in names
    }

    resp = client.post(
        "/product/events",
        json={"events": [{"kind": "timing", "metric": name, "value": 1.5} for name in names]},
    )

    assert resp.status_code == 202
    assert resp.json() == {"accepted": 4, "dropped": 0}
    for name in names:
        assert product_client_timing_seconds.labels(
            metric=name, device_class="unknown"
        )._sum.get() == pytest.approx(before[name] + 1.5)
    assert _StubRepo.events == []


def test_a_name_from_the_other_vocabulary_is_dropped(client: TestClient) -> None:
    """A timing name is no Web Vital, and a Web Vital no timing: each kind reads its own."""
    resp = client.post(
        "/product/events",
        json={
            "events": [
                {"kind": "vital", "metric": "chat_first_token", "value": 1.0},
                {"kind": "timing", "metric": "lcp", "value": 1.0},
            ]
        },
    )
    assert resp.status_code == 202
    assert resp.json() == {"accepted": 0, "dropped": 2}


@pytest.mark.parametrize(
    "bad_item",
    [
        {"kind": "event", "event_type": "totally_unknown"},
        {"kind": "search", "surface": "cli", "outcome": "results"},
        {"kind": "vital", "metric": "fid", "value": 1.0},
        {"kind": "vital", "metric": "lcp", "value": 999.0},
        {"kind": "timing", "metric": "page_rendered", "value": 1.0},
        {"kind": "timing", "metric": "chat_first_token", "value": 999.0},
    ],
)
def test_out_of_vocabulary_rejected(client: TestClient, bad_item: dict) -> None:
    resp = client.post("/product/events", json={"events": [bad_item]})
    assert resp.status_code == 422


def test_batch_size_capped(client: TestClient) -> None:
    events = [{"kind": "event", "event_type": "landing_view"}] * (MAX_EVENTS_PER_BATCH + 1)
    resp = client.post("/product/events", json={"events": events})
    assert resp.status_code == 422


async def test_a_rotated_forwarded_header_buys_no_fresh_budget(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """ADR-213: the bucket is keyed on the header the visitor cannot write.

    The limiter used to key on the LEFTMOST X-Forwarded-For entry, the one the
    visitor supplies (Cloudflare appends the real address after it): rotating
    it minted a fresh budget per request.
    """
    from starlette.requests import Request

    keys: list[str] = []

    class _RecordingLimiter:
        async def acquire(self, key: str, max_calls: int, window_seconds: int) -> bool:
            keys.append(key)
            return True

    monkeypatch.setattr(
        "src.infrastructure.rate_limiting.redis_limiter.get_rate_limiter",
        AsyncMock(return_value=_RecordingLimiter()),
    )

    for forged in ("127.0.0.1", "198.51.100.1"):
        await _rate_limit_product_events(
            Request(
                {
                    "type": "http",
                    "method": "POST",
                    "path": "/api/v1/product/events",
                    "headers": [
                        (b"x-forwarded-for", f"{forged}, 203.0.113.9".encode()),
                        (b"cf-connecting-ip", b"203.0.113.9"),
                    ],
                    "client": (forged, 443),
                }
            )
        )

    assert keys == ["product:events:203.0.113.9", "product:events:203.0.113.9"]


# --- A refused answer: the request succeeded, the page's own schema did not accept it ---


def _serving(client: TestClient) -> TestClient:
    """Give the application one route of its own for a report to name."""
    app = client.app
    assert isinstance(app, FastAPI)

    @app.get("/api/v1/things/{thing_id}")
    async def _thing(thing_id: str) -> dict[str, str]:  # pragma: no cover - never requested
        return {"id": thing_id}

    return client


def _refusals_counted() -> float:
    from src.infrastructure.observability.metrics_product import product_answer_refusals_total

    return product_answer_refusals_total._value.get()


def _refusal(**fields: str) -> dict[str, str]:
    return {
        "kind": "refusal",
        "method": "GET",
        "path": "/api/v1/things/8c0f5f0e-6b1f-4f0e-9d53-0f6a4f1f2b10",
        "code": "invalid_value",
        **fields,
    }


def test_a_refused_answer_is_counted_and_filed_under_the_servers_own_route(
    client: TestClient,
) -> None:
    before = _refusals_counted()
    report = _refusal(path="/api/v1/things/8c0f5f0e-6b1f-4f0e-9d53-0f6a4f1f2b10?q=private+words")

    with capture_logs() as logs:
        resp = _authed(_serving(client)).post("/product/events", json={"events": [report]})

    assert resp.status_code == 202
    assert resp.json() == {"accepted": 1, "dropped": 0}
    assert _refusals_counted() == before + 1
    # The line carries the server's own template: neither the identifier nor the
    # query the page sent reaches it.
    assert [entry for entry in logs if entry["event"] == "web_answer_refused"] == [
        {
            "event": "web_answer_refused",
            "log_level": "warning",
            "method": "GET",
            "endpoint": "/api/v1/things/{thing_id}",
            "code": "invalid_value",
        }
    ]


def test_a_refused_part_is_filed_with_the_reader_that_refused_it(client: TestClient) -> None:
    before = _refusals_counted()

    with capture_logs() as logs:
        resp = _authed(_serving(client)).post(
            "/product/events", json={"events": [_refusal(part="discussion_actions")]}
        )

    assert resp.json() == {"accepted": 1, "dropped": 0}
    assert _refusals_counted() == before + 1
    # Several readers share an answer: the part says which one refused its piece.
    assert [entry for entry in logs if entry["event"] == "web_answer_refused"] == [
        {
            "event": "web_answer_refused",
            "log_level": "warning",
            "method": "GET",
            "endpoint": "/api/v1/things/{thing_id}",
            "code": "invalid_value",
            "part": "discussion_actions",
        }
    ]


def test_a_socket_frame_is_filed_under_the_sockets_own_route(client: TestClient) -> None:
    app = client.app
    assert isinstance(app, FastAPI)

    @app.websocket("/api/v1/views/{view_id}/live")
    async def _view(websocket: WebSocket, view_id: str) -> None:  # pragma: no cover - never opened
        await websocket.close()

    before = _refusals_counted()
    frame = _refusal(path="/api/v1/views/7/live", part="live_frame")

    with capture_logs() as logs:
        resp = _authed(client).post(
            "/product/events", json={"events": [frame, {**frame, "method": "POST"}]}
        )

    # A socket is opened by a GET: a frame the page could not read is said under its
    # template; no other method serves it.
    assert resp.json() == {"accepted": 1, "dropped": 1}
    assert _refusals_counted() == before + 1
    assert [entry for entry in logs if entry["event"] == "web_answer_refused"] == [
        {
            "event": "web_answer_refused",
            "log_level": "warning",
            "method": "GET",
            "endpoint": "/api/v1/views/{view_id}/live",
            "code": "invalid_value",
            "part": "live_frame",
        }
    ]


def test_an_anonymous_refusal_is_dropped(client: TestClient) -> None:
    before = _refusals_counted()

    resp = _serving(client).post("/product/events", json={"events": [_refusal()]})

    assert resp.json() == {"accepted": 0, "dropped": 1}
    assert _refusals_counted() == before


@pytest.mark.parametrize(
    "report",
    [
        _refusal(path="/api/v1/nowhere"),  # no such route
        _refusal(method="DELETE"),  # the route does not serve that method
        {"kind": "refusal", "method": "GET", "code": "invalid_value"},  # no path
        {"kind": "refusal", "path": "/api/v1/things/1", "code": "invalid_value"},  # no method
        {"kind": "refusal", "method": "GET", "path": "/api/v1/things/1"},  # no code
    ],
)
def test_a_refusal_the_server_cannot_file_is_dropped_never_counted(
    client: TestClient, report: dict[str, str]
) -> None:
    before = _refusals_counted()

    with capture_logs() as logs:
        resp = _authed(_serving(client)).post("/product/events", json={"events": [report]})

    assert resp.json() == {"accepted": 0, "dropped": 1}
    assert _refusals_counted() == before
    assert not [entry for entry in logs if entry["event"] == "web_answer_refused"]


@pytest.mark.parametrize(
    "report",
    [
        _refusal(method="TRACE"),
        _refusal(code="Invalid value!"),
        _refusal(code="x" * 41),
        _refusal(part="Discussion actions"),
        _refusal(part="x" * 41),
        _refusal(path="/" + "p" * ANSWER_REFUSAL_PATH_MAX_CHARS),
    ],
)
def test_a_refusal_outside_its_bounds_is_schema_rejected(
    client: TestClient, report: dict[str, str]
) -> None:
    assert _authed(client).post("/product/events", json={"events": [report]}).status_code == 422


def test_one_batch_files_a_bounded_number_of_refusals(client: TestClient) -> None:
    before = _refusals_counted()
    reports = [_refusal()] * (MAX_ANSWER_REFUSALS_PER_BATCH + 2)

    resp = _authed(_serving(client)).post("/product/events", json={"events": reports})

    assert resp.json() == {"accepted": MAX_ANSWER_REFUSALS_PER_BATCH, "dropped": 2}
    assert _refusals_counted() == before + MAX_ANSWER_REFUSALS_PER_BATCH


def test_refusals_ride_a_batch_beside_the_other_kinds(client: TestClient) -> None:
    resp = _authed(_serving(client)).post(
        "/product/events",
        json={
            "events": [
                {"kind": "event", "event_type": "pwa_installed"},
                _refusal(),
                {"kind": "search", "surface": "settings", "outcome": "results"},
            ]
        },
    )

    assert resp.json() == {"accepted": 3, "dropped": 0}
