"""What an account reads of itself, over HTTP: whether a model lives there, and its notebook.

Whoever is signed in reads their OWN account and nothing else: no route takes an account,
and none is an administrator's. An account no model lives in answers a 404 that tells
nothing. Nothing here writes, nothing is kept by a cache, and the operator's switch, which
starts and stops sessions, closes neither reading (a record).
"""

from __future__ import annotations

import uuid
from collections.abc import Iterator
from contextlib import AbstractContextManager
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from src.core.config import settings
from src.core.dependencies import get_db
from src.core.session_dependencies import get_current_active_session
from src.domains.resident import notebook_router
from src.domains.resident.notebook import Notebook
from tests._routes import capabilities_closing, served_routes

pytestmark = pytest.mark.unit

ACCOUNT = SimpleNamespace(id=uuid.uuid4(), is_superuser=False)
ADMIN = SimpleNamespace(id=uuid.uuid4(), is_superuser=True)
DB = object()


def _client(caller: SimpleNamespace) -> TestClient:
    app = FastAPI()
    app.include_router(notebook_router.router)
    app.dependency_overrides[get_current_active_session] = lambda: caller
    app.dependency_overrides[get_db] = lambda: DB
    return TestClient(app)


@pytest.fixture
def notes() -> Iterator[AsyncMock]:
    """The notes the account's model keeps, read without a database."""
    with patch.object(Notebook, "notes", AsyncMock(return_value=["Une idée", "à suivre"])) as read:
        yield read


def _account_is(lived_in: bool) -> AbstractContextManager[AsyncMock]:
    """What the one door answers of the account that asks."""
    return patch.object(notebook_router, "lived_in", AsyncMock(return_value=lived_in))


@pytest.mark.parametrize("caller", [ACCOUNT, ADMIN], ids=["a person", "an administrator"])
def test_an_account_no_model_lives_in_has_no_notebook(
    caller: SimpleNamespace, notes: AsyncMock
) -> None:
    with _account_is(False) as asked:
        answer = _client(caller).get("/residents/me/notebook")

    assert answer.status_code == 404
    # The words of a route that is not there: neither the account nor what it lacks is named.
    assert answer.json() == _client(caller).get("/residents/nobody").json()
    asked.assert_awaited_once_with(DB, caller.id)
    notes.assert_not_awaited()


def test_a_lived_in_account_reads_its_notes_numbered_from_one(notes: AsyncMock) -> None:
    with _account_is(True) as asked, patch.object(settings, "resident_notebook_max_chars", 6000):
        answer = _client(ACCOUNT).get("/residents/me/notebook")

    assert answer.status_code == 200
    assert answer.json() == {
        "notes": [{"number": 1, "text": "Une idée"}, {"number": 2, "text": "à suivre"}],
        "size": len("Une idée") + len("à suivre"),
        "limit": 6000,
    }
    asked.assert_awaited_once_with(DB, ACCOUNT.id)


def test_the_notebook_read_is_the_signed_in_accounts(notes: AsyncMock) -> None:
    opened: list[tuple[object, object]] = []

    def open_one(self: Notebook, db: object, user_id: object) -> None:
        opened.append((db, user_id))

    with _account_is(True), patch.object(Notebook, "__init__", open_one):
        _client(ACCOUNT).get("/residents/me/notebook")

    assert opened == [(DB, ACCOUNT.id)]


def test_an_empty_notebook_is_empty_and_not_absent(notes: AsyncMock) -> None:
    notes.return_value = []
    with _account_is(True):
        answer = _client(ACCOUNT).get("/residents/me/notebook")

    assert answer.status_code == 200
    assert (answer.json()["notes"], answer.json()["size"]) == ([], 0)


@pytest.mark.parametrize("lived_in", [True, False])
def test_an_account_is_told_whether_a_model_lives_in_it(lived_in: bool) -> None:
    with _account_is(lived_in) as asked:
        answer = _client(ACCOUNT).get("/residents/me")

    assert (answer.status_code, answer.json()) == (200, {"lived_in": lived_in})
    asked.assert_awaited_once_with(DB, ACCOUNT.id)


def test_no_answer_is_kept_by_a_cache(notes: AsyncMock) -> None:
    client = _client(ACCOUNT)
    with _account_is(True):
        kept = {
            path: client.get(path).headers.get("cache-control")
            for path in ("/residents/me", "/residents/me/notebook")
        }

    assert set(kept.values()) == {"no-store"}


def test_nothing_here_writes_names_an_account_or_follows_the_operators_switch() -> None:
    served = served_routes(notebook_router.router)

    assert {route.path for route in served} == {"/residents/me", "/residents/me/notebook"}
    assert {method for route in served for method in route.methods or ()} == {"GET"}
    assert not any(capabilities_closing(route) for route in served)
