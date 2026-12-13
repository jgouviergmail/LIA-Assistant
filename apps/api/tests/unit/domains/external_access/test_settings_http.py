"""The settings routes over HTTP: what a cache may keep, and what a closed door says first."""

from __future__ import annotations

import uuid
from collections.abc import Iterator
from contextlib import AbstractContextManager
from datetime import UTC, datetime
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from src.core.dependencies import get_db
from src.core.session_dependencies import get_current_active_session, require_recent_step_up
from src.domains.external_access import settings_router
from src.domains.external_access.keys import IssuedKey
from src.domains.external_access.schemas import ExternalAccessView, KeyView
from src.domains.external_access.vocabulary import AccessLevel

pytestmark = pytest.mark.unit

OWNER = SimpleNamespace(id=uuid.uuid4())
KEY = KeyView(
    id=uuid.uuid4(),
    label="iPhone",
    prefix="lak_abcdefgh",
    level=AccessLevel.STANDARD,
    concise_answers=False,
    created_at=datetime(2026, 12, 11, tzinfo=UTC),
    last_used_at=None,
)
SECRET = "lak_a-secret-shown-once"


class _App:
    def __init__(self) -> None:
        self.step_ups = 0
        app = FastAPI()
        app.include_router(settings_router.router)
        app.dependency_overrides[get_current_active_session] = lambda: OWNER
        app.dependency_overrides[require_recent_step_up] = self._step_up
        app.dependency_overrides[get_db] = lambda: object()
        app.dependency_overrides[settings_router.rate_limit_writes] = lambda: None
        self.client = TestClient(app)

    def _step_up(self) -> SimpleNamespace:
        self.step_ups += 1
        return OWNER


@pytest.fixture
def app() -> Iterator[_App]:
    yield _App()


def _door(open_: bool) -> AbstractContextManager[AsyncMock]:
    return patch(
        "src.domains.feature_switches.guard.is_capability_enabled",
        AsyncMock(return_value=open_),
    )


def test_a_secret_and_a_list_of_keys_are_never_kept_by_a_cache(app: _App) -> None:
    issued = IssuedKey(key=KEY, secret=SECRET)
    view = ExternalAccessView(
        enabled=True,
        rest_url="https://api.example/api/v1/assistant",
        keys=[KEY],
        full_dispenses=["mail"],
        wait_default_seconds=25,
        wait_max_seconds=90,
    )
    with (
        _door(True),
        patch.object(settings_router, "issue_key", AsyncMock(return_value=issued)),
        patch.object(settings_router, "external_access_view", AsyncMock(return_value=view)),
        patch.object(settings_router, "revoke_key", AsyncMock(return_value=None)),
    ):
        made = app.client.post("/external-access/keys", json={"label": "iPhone"})
        read = app.client.get("/external-access")
        revoked = app.client.delete(f"/external-access/keys/{KEY.id}")

    assert (made.status_code, made.json()["secret"]) == (201, SECRET)
    for answer in (made, read, revoked):
        assert answer.headers.get("cache-control") == "no-store"
    assert revoked.status_code == 204 and app.step_ups == 1


def test_a_closed_door_says_so_before_asking_to_re_authenticate(app: _App) -> None:
    with _door(False), patch.object(settings_router, "issue_key", AsyncMock()) as issue:
        refused = app.client.post("/external-access/keys", json={"label": "iPhone"})

    assert refused.status_code == 403
    assert refused.json()["detail"]["error_code"] == "capability_disabled"
    assert app.step_ups == 0 and issue.await_count == 0


def test_a_closed_door_still_revokes_and_turns_the_option(app: _App) -> None:
    with (
        _door(False),
        patch.object(settings_router, "revoke_key", AsyncMock(return_value=None)) as revoke,
        patch.object(settings_router, "set_concise_answers", AsyncMock(return_value=KEY)) as option,
    ):
        revoked = app.client.delete(f"/external-access/keys/{KEY.id}")
        turned = app.client.patch(f"/external-access/keys/{KEY.id}", json={"concise_answers": True})

    assert (revoked.status_code, turned.status_code) == (204, 200)
    assert revoke.await_count == option.await_count == 1


@pytest.mark.parametrize(
    "body",
    [
        {"label": ""},
        {"label": "   "},
        {"label": "x" * 129},
        {"label": "a\x00b"},
        {"label": "ok", "level": "owner"},
        {"label": "ok", "concise_answers": "yes"},
        {"label": "ok", "unexpected": 1},
    ],
)
def test_a_malformed_key_request_is_refused_before_any_act(
    app: _App, body: dict[str, object]
) -> None:
    with _door(True), patch.object(settings_router, "issue_key", AsyncMock()) as issue:
        refused = app.client.post("/external-access/keys", json=body)

    assert refused.status_code == 422 and issue.await_count == 0
