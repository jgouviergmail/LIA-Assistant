"""The operator's two doors on lost originals, over HTTP (ADR-395 §7)."""

from __future__ import annotations

import uuid
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

import pytest
from fastapi import FastAPI, status
from fastapi.testclient import TestClient

from src.core.exceptions import BaseAPIException
from src.core.session_dependencies import get_current_superuser_session
from src.domains.rag_spaces.original_restoration import (
    LostOriginalsScan,
    RestorationPlan,
)
from src.domains.rag_spaces.originals_router import router

pytestmark = pytest.mark.unit

MODULE = "src.domains.rag_spaces.originals_router"


@pytest.fixture
def client() -> TestClient:
    app = FastAPI()
    app.include_router(router)
    app.dependency_overrides[get_current_superuser_session] = lambda: SimpleNamespace(
        id=uuid.uuid4(), is_superuser=True
    )
    return TestClient(app)


def test_the_survey_counts_what_is_lost_and_how_it_comes_back(client: TestClient) -> None:
    scan = LostOriginalsScan(
        checked=120,
        lost_by_source={"upload": 4, "mail": 30},
        accounts=2,
        sources=(),
        reprojections=(),
        restorable=30,
        left_to_person=4,
    )
    with (
        patch(f"{MODULE}.scan_lost_originals", AsyncMock(return_value=scan)),
        patch(f"{MODULE}.restoration_running", AsyncMock(return_value=True)),
    ):
        response = client.get("/admin/originals")

    assert response.status_code == status.HTTP_200_OK
    assert response.json() == {
        "checked": 120,
        "lost_by_source": {"upload": 4, "mail": 30},
        "accounts": 2,
        "restorable": 30,
        "left_to_person": 4,
        "running": True,
    }


def test_a_restoration_answers_what_it_will_attempt(client: TestClient) -> None:
    plan = RestorationPlan(from_sources=2563, from_records=12, left_to_person=4)
    with patch(f"{MODULE}.start_restoration", AsyncMock(return_value=plan)):
        response = client.post("/admin/originals/restore")

    assert response.status_code == status.HTTP_202_ACCEPTED
    assert response.json() == {"from_sources": 2563, "from_records": 12, "left_to_person": 4}


def test_a_second_restoration_is_refused_with_its_code(client: TestClient) -> None:
    refusal = BaseAPIException(
        status_code=status.HTTP_409_CONFLICT,
        detail={"code": "originals_restoration_running"},
    )
    with patch(f"{MODULE}.start_restoration", AsyncMock(side_effect=refusal)):
        response = client.post("/admin/originals/restore")

    assert response.status_code == status.HTTP_409_CONFLICT
    assert response.json() == {"detail": {"code": "originals_restoration_running"}}


def test_without_a_session_neither_door_opens() -> None:
    app = FastAPI()
    app.include_router(router)
    anonymous = TestClient(app)

    with patch(f"{MODULE}.scan_lost_originals", AsyncMock()) as scan:
        assert anonymous.get("/admin/originals").status_code == status.HTTP_401_UNAUTHORIZED
    with patch(f"{MODULE}.start_restoration", AsyncMock()) as start:
        response = anonymous.post("/admin/originals/restore")
        assert response.status_code == status.HTTP_401_UNAUTHORIZED
    scan.assert_not_awaited()
    start.assert_not_awaited()
