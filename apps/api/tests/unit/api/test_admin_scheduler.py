"""The jobs' agenda over HTTP (ADR-046 amendment 2026-12-04): superusers only.

The route serves what the leader published, or says there is none — with the
cadence of publication either way, so the screen can tell how fresh it is.
"""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Any
from unittest.mock import MagicMock
from uuid import uuid4

import httpx
import pytest
from fastapi import FastAPI

from src.api.v1 import admin_scheduler as route_module
from src.core.config import settings
from src.core.session_dependencies import get_current_active_session
from src.infrastructure.scheduler.agenda import AgendaJob, SchedulerAgenda

pytestmark = pytest.mark.unit

_AGENDA = SchedulerAgenda(
    published_at=datetime(2026, 12, 4, 12, 0, tzinfo=UTC),
    timezone="UTC",
    jobs=[
        AgendaJob(
            id="memory_cleanup",
            trigger="interval",
            interval_seconds=300,
            jitter_seconds=45,
            next_run_at=datetime(2026, 12, 4, 12, 4, tzinfo=UTC),
        )
    ],
)


def _client(*, is_superuser: bool) -> httpx.AsyncClient:
    app = FastAPI()
    app.include_router(route_module.router)
    user = MagicMock()
    user.id = uuid4()
    user.is_superuser = is_superuser

    async def _user() -> Any:
        return user

    app.dependency_overrides[get_current_active_session] = _user
    return httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test")


@pytest.fixture
def published(monkeypatch: pytest.MonkeyPatch) -> list[SchedulerAgenda | None]:
    holder: list[SchedulerAgenda | None] = [_AGENDA]

    async def _read() -> SchedulerAgenda | None:
        return holder[0]

    monkeypatch.setattr(route_module, "read_agenda", _read)
    return holder


async def test_a_superuser_reads_the_published_agenda(
    published: list[SchedulerAgenda | None],
) -> None:
    async with _client(is_superuser=True) as client:
        response = await client.get("/admin/scheduler/agenda")

    assert response.status_code == 200
    body = response.json()
    assert body["publish_interval_seconds"] == settings.scheduler_agenda_publish_interval_seconds
    assert body["agenda"]["timezone"] == "UTC"
    assert body["agenda"]["jobs"][0]["id"] == "memory_cleanup"
    assert body["agenda"]["jobs"][0]["next_run_at"] == "2026-12-04T12:04:00Z"


async def test_no_published_agenda_is_said_with_its_cadence(
    published: list[SchedulerAgenda | None],
) -> None:
    published[0] = None
    async with _client(is_superuser=True) as client:
        response = await client.get("/admin/scheduler/agenda")

    assert response.status_code == 200
    assert response.json() == {
        "agenda": None,
        "publish_interval_seconds": settings.scheduler_agenda_publish_interval_seconds,
    }


async def test_anyone_else_is_refused(published: list[SchedulerAgenda | None]) -> None:
    async with _client(is_superuser=False) as client:
        response = await client.get("/admin/scheduler/agenda")

    assert response.status_code == 403
