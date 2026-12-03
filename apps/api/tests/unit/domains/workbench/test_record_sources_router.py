"""The « Source » routes at the door (``record_sources_router``, 2026-11-25).

A source is kept under the write window, the badges and the way back are read under the read
window; the badges of a screen are asked in ONE query — a kind, a container, its ids repeated —
and what is off the contract (a kind the Tools do not have, more ids than one read takes, an id of
the wrong shape) is refused before anything is read.
"""

from __future__ import annotations

from collections.abc import AsyncIterator
from datetime import UTC, datetime
from types import SimpleNamespace
from typing import Any
from unittest.mock import AsyncMock, MagicMock, patch
from uuid import uuid4

import pytest
from fastapi import FastAPI
from fastapi.responses import JSONResponse
from httpx import ASGITransport, AsyncClient

from src.core.constants import WORKBENCH_RECORD_SOURCES_LOOKUP_MAX
from src.core.exceptions import BaseAPIException
from src.core.session_dependencies import get_current_active_session_for_stream
from src.domains.workbench import record_sources
from src.domains.workbench import router as router_module
from src.domains.workbench.schemas.record_sources import (
    MailMark,
    MailMarks,
    MailWayBack,
    RecordSourceOut,
    RecordSources,
)
from src.domains.workbench.source_models import RecordSourceAct, RecordSourceKind

pytestmark = pytest.mark.unit


async def _handler(_: Any, exc: BaseAPIException) -> JSONResponse:
    return JSONResponse(status_code=exc.status_code, content={"detail": exc.detail})


@pytest.fixture
async def http(monkeypatch: pytest.MonkeyPatch) -> AsyncIterator[tuple[AsyncClient, Any]]:
    monkeypatch.setattr(
        "src.domains.feature_switches.guard.is_capability_enabled", AsyncMock(return_value=True)
    )
    limiter = MagicMock(acquire=AsyncMock(return_value=True))
    monkeypatch.setattr(
        "src.infrastructure.rate_limiting.user_limiter.get_rate_limiter",
        AsyncMock(return_value=limiter),
    )
    app = FastAPI()
    app.include_router(router_module.router)
    app.add_exception_handler(BaseAPIException, _handler)  # type: ignore[arg-type]
    user = SimpleNamespace(id=uuid4())
    app.dependency_overrides[get_current_active_session_for_stream] = lambda: user
    kept = RecordSourceOut(
        id=uuid4(),
        record_id="ev-1",
        act=RecordSourceAct.CREATED,
        sender="Claire Martin",
        subject="Dîner",
        received_at=None,
        recorded_at=datetime(2026, 11, 25, 9, 0, tzinfo=UTC),
    )
    services = {
        "record": AsyncMock(return_value=kept),
        "sources_of": AsyncMock(return_value=RecordSources(items=[])),
        "way_back": AsyncMock(return_value=MailWayBack(status="gone")),
        "mail_marks": AsyncMock(
            return_value=MailMarks(
                items=[MailMark(id="m-1", kinds=[RecordSourceKind.EVENT, RecordSourceKind.TASK])]
            )
        ),
    }
    with patch.multiple(record_sources, **services):
        async with AsyncClient(transport=ASGITransport(app), base_url="http://test") as client:
            yield client, SimpleNamespace(limiter=limiter, user=user, **services)


async def test_a_screen_asks_its_badges_in_one_query(http: tuple[AsyncClient, Any]) -> None:
    client, seen = http

    answer = await client.get(
        "/workbench/record-sources",
        params=[("kind", "event"), ("container", "primary"), ("ids", "ev-1"), ("ids", "ev-2")],
    )

    assert answer.status_code == 200 and answer.json() == {"items": []}
    (user_id, query), _ = seen.sources_of.await_args
    assert user_id == seen.user.id
    assert (query.kind, query.container, query.ids) == (
        RecordSourceKind.EVENT,
        "primary",
        ["ev-1", "ev-2"],
    )
    assert "auth:workbench_read:user:" in seen.limiter.acquire.await_args.kwargs["key"]


@pytest.mark.parametrize(
    "params",
    [
        [("kind", "contact"), ("ids", "c-1")],
        [("kind", "task"), ("container", "l1")],
        [("kind", "task"), ("ids", "has space")],
        [("kind", "reminder")]
        + [("ids", f"r-{index}") for index in range(WORKBENCH_RECORD_SOURCES_LOOKUP_MAX + 1)],
    ],
    ids=["a kind the Tools lack", "no id", "an id of the wrong shape", "past one read"],
)
async def test_a_query_off_the_contract_is_refused_before_anything_is_read(
    http: tuple[AsyncClient, Any], params: list[tuple[str, str]]
) -> None:
    client, seen = http

    answer = await client.get("/workbench/record-sources", params=params)

    assert answer.status_code == 422
    seen.sources_of.assert_not_awaited()


async def test_the_way_back_is_read_under_the_read_window(http: tuple[AsyncClient, Any]) -> None:
    client, seen = http
    source = uuid4()

    answer = await client.get(f"/workbench/record-sources/{source}/mail")

    assert answer.json() == {"status": "gone", "message_id": None}
    seen.way_back.assert_awaited_once_with(seen.user.id, source)
    assert "auth:workbench_read:user:" in seen.limiter.acquire.await_args.kwargs["key"]
    assert (await client.get("/workbench/record-sources/not-a-uuid/mail")).status_code == 422


async def test_a_source_is_kept_under_the_write_window(http: tuple[AsyncClient, Any]) -> None:
    client, seen = http
    body = {
        "record": {"kind": "event", "container": "primary", "id": "ev-1"},
        "act": "created",
        "message_id": "18f0",
    }

    answer = await client.post("/workbench/record-sources", json=body)

    assert answer.status_code == 201 and answer.json()["record_id"] == "ev-1"
    (user_id, request), _ = seen.record.await_args
    assert (user_id, request.message_id, request.record.kind) == (
        seen.user.id,
        "18f0",
        RecordSourceKind.EVENT,
    )
    assert "auth:workbench_write:user:" in seen.limiter.acquire.await_args.kwargs["key"]
    # Nothing the page could choose about the mail travels: the server reads its headers.
    refused = await client.post("/workbench/record-sources", json={**body, "subject": "x"})
    assert refused.status_code == 422


async def test_a_page_of_mails_asks_its_marks_under_the_read_window(
    http: tuple[AsyncClient, Any],
) -> None:
    client, seen = http
    body = {"messages": [{"id": "m-1", "rfc_id": "<m-1@example.com>"}, {"id": "m-2"}]}

    answer = await client.post("/workbench/record-sources/mail-marks", json=body)

    assert answer.status_code == 200
    assert answer.json() == {"items": [{"id": "m-1", "kinds": ["event", "task"]}]}
    (user_id, request), _ = seen.mail_marks.await_args
    assert user_id == seen.user.id
    assert [(ref.id, ref.rfc_id) for ref in request.messages] == [
        ("m-1", "<m-1@example.com>"),
        ("m-2", None),
    ]
    assert "auth:workbench_read:user:" in seen.limiter.acquire.await_args.kwargs["key"]


@pytest.mark.parametrize(
    "body",
    [
        {"messages": []},
        {"messages": [{"id": f"m-{n}"} for n in range(WORKBENCH_RECORD_SOURCES_LOOKUP_MAX + 1)]},
        {"messages": [{"id": "has space"}]},
        {"messages": [{"id": "m-1", "subject": "x"}]},
    ],
    ids=["no mail", "past one read", "an id of the wrong shape", "a field off the contract"],
)
async def test_marks_asked_off_the_contract_are_refused_before_anything_is_read(
    http: tuple[AsyncClient, Any], body: dict[str, Any]
) -> None:
    client, seen = http

    answer = await client.post("/workbench/record-sources/mail-marks", json=body)

    assert answer.status_code == 422
    seen.mail_marks.assert_not_awaited()
