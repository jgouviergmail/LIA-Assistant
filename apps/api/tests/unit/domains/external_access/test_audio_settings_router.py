"""The Audio Direct settings routes over HTTP: what a cache may keep, what a closed door says
first, whose account every act names, and which routes the operator's switch closes."""

from __future__ import annotations

import uuid
from collections.abc import Callable, Iterator
from contextlib import AbstractContextManager
from datetime import UTC, datetime
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from src.core.config import settings
from src.core.dependencies import get_db
from src.core.session_dependencies import get_current_active_session, require_recent_step_up
from src.domains.external_access import audio_settings_router
from src.domains.external_access.audio_schemas import AudioKeyView
from src.domains.external_access.keys import IssuedAudioKey
from src.domains.external_access.settings_view import live_door_url
from tests._routes import served_routes

pytestmark = pytest.mark.unit

OWNER = SimpleNamespace(id=uuid.uuid4())
DB = object()
KEY = AudioKeyView(
    id=uuid.uuid4(),
    label="Kitchen companion",
    prefix="lak_abcdefgh",
    created_at=datetime(2026, 12, 16, tzinfo=UTC),
    last_used_at=None,
)
SECRET = "lak_a-secret-shown-once"
_BASE = "/external-access/audio"


class _App:
    def __init__(self) -> None:
        self.step_ups = 0
        app = FastAPI()
        app.include_router(audio_settings_router.router)
        app.dependency_overrides[get_current_active_session] = lambda: OWNER
        app.dependency_overrides[require_recent_step_up] = self._step_up
        app.dependency_overrides[get_db] = lambda: DB
        app.dependency_overrides[audio_settings_router.rate_limit_writes] = lambda: None
        self.client = TestClient(app)

    def _step_up(self) -> SimpleNamespace:
        self.step_ups += 1
        return OWNER


@pytest.fixture
def app() -> Iterator[_App]:
    # The deployment offers Audio Direct unless a test says otherwise.
    with _deployment_offers(True):
        yield _App()


def _door(open_: bool) -> AbstractContextManager[AsyncMock]:
    return patch(
        "src.domains.feature_switches.guard.is_capability_enabled",
        AsyncMock(return_value=open_),
    )


def _deployment_offers(offered: bool) -> AbstractContextManager[MagicMock]:
    return patch.object(
        audio_settings_router, "audio_direct_deployed", MagicMock(return_value=offered)
    )


def test_the_view_a_secret_and_every_act_are_never_kept_by_a_cache(app: _App) -> None:
    issued = IssuedAudioKey(key=KEY, secret=SECRET)
    with (
        _door(True),
        patch.object(audio_settings_router, "list_audio_keys", AsyncMock(return_value=[KEY])),
        patch.object(audio_settings_router, "issue_audio_key", AsyncMock(return_value=issued)),
        patch.object(audio_settings_router, "rotate_audio_key", AsyncMock(return_value=issued)),
        patch.object(audio_settings_router, "revoke_audio_key", AsyncMock(return_value=None)),
    ):
        read = app.client.get(_BASE)
        made = app.client.post(f"{_BASE}/keys", json={"label": "Kitchen companion"})
        rotated = app.client.post(f"{_BASE}/keys/{KEY.id}/rotate")
        revoked = app.client.delete(f"{_BASE}/keys/{KEY.id}")

    assert read.status_code == 200
    assert read.json() == {"live_url": live_door_url(), "keys": [KEY.model_dump(mode="json")]}
    assert (made.status_code, made.json()["secret"]) == (201, SECRET)
    assert (rotated.status_code, rotated.json()["secret"]) == (200, SECRET)
    assert "secret" not in read.text and revoked.status_code == 204
    for answer in (read, made, rotated, revoked):
        assert answer.headers.get("cache-control") == "no-store"
    assert app.step_ups == 2


def test_every_act_names_the_sessions_account(app: _App) -> None:
    issued = IssuedAudioKey(key=KEY, secret=SECRET)
    with (
        _door(True),
        patch.object(audio_settings_router, "list_audio_keys", AsyncMock(return_value=[])) as ls,
        patch.object(
            audio_settings_router, "issue_audio_key", AsyncMock(return_value=issued)
        ) as issue,
        patch.object(
            audio_settings_router, "rotate_audio_key", AsyncMock(return_value=issued)
        ) as rotate,
        patch.object(audio_settings_router, "revoke_audio_key", AsyncMock()) as revoke,
    ):
        app.client.get(_BASE)
        app.client.post(f"{_BASE}/keys", json={"label": "  Desk  "})
        app.client.post(f"{_BASE}/keys/{KEY.id}/rotate")
        app.client.delete(f"{_BASE}/keys/{KEY.id}")

    ls.assert_awaited_once_with(DB, OWNER.id)
    issue.assert_awaited_once_with(DB, OWNER.id, label="Desk")
    rotate.assert_awaited_once_with(DB, OWNER.id, KEY.id)
    revoke.assert_awaited_once_with(DB, OWNER.id, KEY.id)


def test_a_closed_door_says_so_before_asking_to_re_authenticate(app: _App) -> None:
    with (
        _door(False),
        patch.object(audio_settings_router, "issue_audio_key", AsyncMock()) as issue,
        patch.object(audio_settings_router, "rotate_audio_key", AsyncMock()) as rotate,
    ):
        made = app.client.post(f"{_BASE}/keys", json={"label": "Desk"})
        rotated = app.client.post(f"{_BASE}/keys/{KEY.id}/rotate")

    for refused in (made, rotated):
        assert refused.status_code == 403
        assert refused.json()["detail"]["error_code"] == "capability_disabled"
    assert app.step_ups == 0 and issue.await_count == rotate.await_count == 0


def test_a_closed_door_still_lists_and_revokes(app: _App) -> None:
    with (
        _door(False),
        patch.object(audio_settings_router, "list_audio_keys", AsyncMock(return_value=[KEY])),
        patch.object(audio_settings_router, "revoke_audio_key", AsyncMock()) as revoke,
    ):
        read = app.client.get(_BASE)
        revoked = app.client.delete(f"{_BASE}/keys/{KEY.id}")

    assert (read.status_code, revoked.status_code) == (200, 204)
    assert revoke.await_count == 1


def test_the_two_acts_wait_for_the_deployment_to_offer_audio_direct(app: _App) -> None:
    # The routes live with the API keys' ones (the external-access ceiling); the deployment's
    # own flag, Live included, is asked by the two acts that open a door, in the very words of
    # the capability's guard, before any re-authentication.
    with (
        _door(True),
        _deployment_offers(False),
        patch.object(audio_settings_router, "issue_audio_key", AsyncMock()) as issue,
        patch.object(audio_settings_router, "rotate_audio_key", AsyncMock()) as rotate,
    ):
        made = app.client.post(f"{_BASE}/keys", json={"label": "Desk"})
        rotated = app.client.post(f"{_BASE}/keys/{KEY.id}/rotate")

    for refused in (made, rotated):
        assert refused.status_code == 403
        detail = refused.json()["detail"]
        assert (detail["error_code"], detail["capability"]) == (
            "capability_disabled",
            "external_access",
        )
    assert app.step_ups == 0 and issue.await_count == rotate.await_count == 0


def test_a_deployment_that_withdrew_audio_direct_still_lists_and_revokes(app: _App) -> None:
    # A key made before the operator withdrew Audio Direct stays visible and revocable: a
    # switch removes the capability, never the record (ADR-280).
    with (
        _door(True),
        _deployment_offers(False),
        patch.object(audio_settings_router, "list_audio_keys", AsyncMock(return_value=[KEY])),
        patch.object(audio_settings_router, "revoke_audio_key", AsyncMock()) as revoke,
    ):
        read = app.client.get(_BASE)
        revoked = app.client.delete(f"{_BASE}/keys/{KEY.id}")

    assert (read.status_code, revoked.status_code) == (200, 204)
    assert revoke.await_count == 1


@pytest.mark.parametrize(
    "body",
    [
        {},
        {"label": ""},
        {"label": "   "},
        {"label": "x" * 129},
        {"label": "a\x00b"},
        {"label": "ok", "level": "read"},
        {"label": "ok", "concise_answers": True},
    ],
)
def test_a_malformed_key_request_is_refused_before_any_act(
    app: _App, body: dict[str, object]
) -> None:
    with _door(True), patch.object(audio_settings_router, "issue_audio_key", AsyncMock()) as issue:
        refused = app.client.post(f"{_BASE}/keys", json=body)

    assert refused.status_code == 422 and issue.await_count == 0


def _routes_with(predicate: Callable[[object], bool]) -> set[tuple[str, str | None]]:
    return {
        (method, route.path)
        for route in served_routes(audio_settings_router.router)
        for method in route.methods or ()
        if any(predicate(dependency.dependency) for dependency in route.dependencies)
    }


def test_the_operators_switch_closes_the_two_acts_that_open_a_door() -> None:
    guarded = _routes_with(
        lambda d: getattr(d, "__name__", "") == "require_capability_external_access"
    )

    assert guarded == {("POST", f"{_BASE}/keys"), ("POST", f"{_BASE}/keys/{{key_id}}/rotate")}
    assert not audio_settings_router.router.dependencies


def test_every_write_is_bounded_per_minute() -> None:
    bounded = _routes_with(lambda d: d is audio_settings_router.rate_limit_writes)

    assert bounded == {
        ("POST", f"{_BASE}/keys"),
        ("POST", f"{_BASE}/keys/{{key_id}}/rotate"),
        ("DELETE", f"{_BASE}/keys/{{key_id}}"),
    }


def test_the_live_door_address_is_the_device_routes_own(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(settings, "api_url", "https://lia.example/")
    monkeypatch.setattr(settings, "api_prefix", "/api/v1")

    assert live_door_url() == "https://lia.example/api/v1/assistant/live"
