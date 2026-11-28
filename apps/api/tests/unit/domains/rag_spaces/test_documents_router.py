"""The composer's catalogue over HTTP: every space, or one (ADR-295, 2026-11-19 picker)."""

from __future__ import annotations

import uuid
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

import pytest
from fastapi import FastAPI, status
from fastapi.testclient import TestClient

from src.core.dependencies import get_db
from src.core.session_dependencies import get_current_active_session
from src.domains.rag_spaces.document_catalogue import AttachableDocumentsResponse
from src.domains.rag_spaces.documents_router import router

pytestmark = pytest.mark.unit

MODULE = "src.domains.rag_spaces.documents_router"
OWNER = uuid.uuid4()


@pytest.fixture
def client() -> TestClient:
    app = FastAPI()
    app.include_router(router)
    app.dependency_overrides[get_current_active_session] = lambda: SimpleNamespace(id=OWNER)
    app.dependency_overrides[get_db] = lambda: object()
    return TestClient(app)


def _empty() -> AttachableDocumentsResponse:
    return AttachableDocumentsResponse(items=[], total=0, limit=50, offset=0, max_limit=100)


def test_without_a_space_every_space_is_read(client: TestClient) -> None:
    read = AsyncMock(return_value=_empty())
    with patch(f"{MODULE}.read_document_catalogue", read):
        response = client.get("/documents", params={"q": "lease"})

    assert response.status_code == status.HTTP_200_OK
    assert read.await_args.args[1] == OWNER
    assert read.await_args.kwargs["space_id"] is None
    assert read.await_args.kwargs["q"] == "lease"


def test_one_space_narrows_the_read_to_it(client: TestClient) -> None:
    space = uuid.uuid4()
    read = AsyncMock(return_value=_empty())
    with patch(f"{MODULE}.read_document_catalogue", read):
        response = client.get("/documents", params={"space_id": str(space)})

    assert response.status_code == status.HTTP_200_OK
    assert read.await_args.kwargs["space_id"] == space


def test_a_space_that_is_no_identifier_is_refused(client: TestClient) -> None:
    read = AsyncMock(return_value=_empty())
    with patch(f"{MODULE}.read_document_catalogue", read):
        response = client.get("/documents", params={"space_id": "../etc"})

    assert response.status_code == status.HTTP_422_UNPROCESSABLE_CONTENT
    read.assert_not_awaited()
