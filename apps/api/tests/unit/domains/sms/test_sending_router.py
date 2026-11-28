"""The session routes of SMS sending (spec 2026-11-18, § 5.2, § 5.4, § 5.6).

Each route reads the account without holding a request session (the mailbox is asked over the
network, ADR-304), sits behind a per-account window, and — when it IS sending — closes with the
``sms_sending`` switch; reading the fold, turning sending off and revealing the code stay open.
The code is never cached.
"""

from __future__ import annotations

import inspect
from collections.abc import Iterator
from types import SimpleNamespace
from typing import Any
from unittest.mock import AsyncMock, patch
from uuid import uuid4

import pytest
from fastapi import FastAPI
from fastapi.routing import RouteContext
from fastapi.testclient import TestClient

from src.core.constants import EMAIL_SHARE_RECIPIENT_QUERY_MAX_CHARS
from src.core.i18n import resolve_language
from src.core.i18n_sms import SMS_TEST_TEXT
from src.core.session_dependencies import (
    get_current_active_session,
    get_current_active_session_for_stream,
)
from src.domains.sms import rate_limits, sending_router
from src.domains.sms.sending_schemas import (
    SmsRecipientOutcome,
    SmsRecipientSuggestions,
    SmsSendingCode,
    SmsSendingStatus,
    SmsSendRequest,
    SmsSendResult,
)
from tests._routes import capabilities_closing, served_routes

pytestmark = pytest.mark.unit

_USER = uuid4()
_LIMITERS = (
    rate_limits.rate_limit_sms_read,
    rate_limits.rate_limit_sms_write,
    rate_limits.rate_limit_sms_send,
    rate_limits.rate_limit_sms_suggestions,
)
#: The routes that stay open while sending is switched off: the record, never the ability.
_OPEN = {("GET", "/sms/sending"), ("POST", "/sms/sending/deactivate"), ("GET", "/sms/sending/code")}


@pytest.fixture
def client() -> Iterator[TestClient]:
    app = FastAPI()
    app.include_router(sending_router.router)
    app.dependency_overrides[get_current_active_session_for_stream] = lambda: SimpleNamespace(
        id=_USER
    )
    # The switches and the windows are proven by the structure below and elsewhere.
    for dependency in (*sending_router.router.dependencies, *sending_router._SENDING):
        app.dependency_overrides[dependency.dependency] = lambda: None
    for limiter in _LIMITERS:
        app.dependency_overrides[limiter] = lambda: None
    with TestClient(app) as test_client:
        yield test_client


def _routes() -> list[RouteContext]:
    return served_routes(sending_router.router)


def _dependencies(route: RouteContext) -> set[Any]:
    found: set[Any] = set()
    pending = [getattr(route, "dependant", None)]
    while pending:
        dependant = pending.pop()
        if dependant is None:
            continue
        found.add(dependant.call)
        pending.extend(dependant.dependencies)
    return found


def _keys(route: RouteContext) -> set[tuple[str, str]]:
    return {(method, route.path) for method in route.methods or ()}


class TestEveryRoute:
    def test_reads_the_account_without_holding_a_request_session(self) -> None:
        for route in _routes():
            called = _dependencies(route)
            assert get_current_active_session_for_stream in called, route.path
            assert get_current_active_session not in called, route.path

    def test_sits_behind_one_of_the_sending_windows(self) -> None:
        for route in _routes():
            assert set(_LIMITERS) & _dependencies(route), route.path

    def test_closes_with_the_sending_switch_unless_it_reads_or_stops(self) -> None:
        for route in _routes():
            closing = capabilities_closing(route)
            assert "sms" in closing, route.path
            assert ("sms_sending" in closing) is not bool(_keys(route) & _OPEN), route.path


def test_the_code_is_never_cached(client: TestClient) -> None:
    with patch.object(
        sending_router, "reveal_code", AsyncMock(return_value=SmsSendingCode(code="C" * 32))
    ):
        response = client.get("/sms/sending/code")
    assert response.status_code == 200 and response.json() == {"code": "C" * 32}
    assert response.headers["Cache-Control"] == "no-store"


def test_a_send_is_the_person_s_own_through_the_one_door(client: TestClient) -> None:
    key = uuid4()
    result = SmsSendResult(submission_id=uuid4(), outcomes=[])
    with patch.object(sending_router, "send_sms", AsyncMock(return_value=result)) as door:
        response = client.post(
            "/sms/send",
            json={"recipients": ["06 12 34 56 78"], "body": "Coucou", "idempotency_key": str(key)},
        )
    assert response.status_code == 200
    assert door.await_args is not None
    owner, request = door.await_args.args
    assert (owner, door.await_args.kwargs) == (_USER, {"author": "person"})
    assert request == SmsSendRequest(
        recipients=("06 12 34 56 78",), body="Coucou", idempotency_key=key
    )


def test_a_test_sends_the_fixed_text_in_the_person_s_language(client: TestClient) -> None:
    key = uuid4()
    result = SmsSendResult(submission_id=uuid4(), outcomes=[])
    with patch.object(sending_router, "send_sms", AsyncMock(return_value=result)) as door:
        response = client.post(
            "/sms/sending/test",
            json={"recipient": "+33612345678", "idempotency_key": str(key)},
        )
    assert response.status_code == 200 and door.await_args is not None
    _owner, request = door.await_args.args
    assert request.recipients == ("+33612345678",)
    assert request.body == SMS_TEST_TEXT[resolve_language()]
    assert request.idempotency_key == key


_STATUS = SmsSendingStatus(
    offered=True,
    enabled=True,
    assistant_reads=True,
    connector="ready",
    destination_code_length=6,
    max_recipients=10,
    max_body_chars=1000,
    recipient_query_min_chars=2,
)


@pytest.mark.parametrize(
    ("method", "path", "body", "act", "args"),
    [
        (
            "POST",
            "/sms/sending/destination",
            {"address": "jeanne.phone@outlook.example"},
            "request_destination",
            ("jeanne.phone@outlook.example",),
        ),
        (
            "POST",
            "/sms/sending/destination/verify",
            {"code": "123456"},
            "verify_destination",
            ("123456",),
        ),
        ("DELETE", "/sms/sending/destination/pending", None, "cancel_destination_change", ()),
        ("DELETE", "/sms/sending/destination", None, "reset_destination", ()),
    ],
    ids=["request", "verify", "call-off", "reset"],
)
def test_a_destination_act_reaches_its_door_for_the_account_and_is_never_cached(
    client: TestClient,
    method: str,
    path: str,
    body: dict[str, str] | None,
    act: str,
    args: tuple[str, ...],
) -> None:
    with patch.object(sending_router, act, AsyncMock(return_value=_STATUS)) as door:
        response = client.request(method, path, json=body)
    assert response.status_code == 200 and response.json()["destination_code_length"] == 6
    assert response.headers["Cache-Control"] == "no-store"
    assert door.await_args is not None and door.await_args.args == (_USER, *args)


@pytest.mark.parametrize(
    ("path", "body"),
    [
        ("/sms/sending/destination", {}),
        ("/sms/sending/destination", {"address": "a@b.example", "extra": 1}),
        ("/sms/sending/destination", {"address": ""}),
        ("/sms/sending/destination/verify", {"code": 123456}),
    ],
    ids=["no-address", "extra-field", "empty-address", "code-not-text"],
)
def test_a_malformed_destination_act_never_reaches_its_door(
    client: TestClient, path: str, body: dict[str, object]
) -> None:
    with (
        patch.object(sending_router, "request_destination", AsyncMock()) as request_door,
        patch.object(sending_router, "verify_destination", AsyncMock()) as verify_door,
    ):
        response = client.post(path, json=body)
    assert response.status_code == 422
    request_door.assert_not_awaited()
    verify_door.assert_not_awaited()


def test_a_retry_names_its_message(client: TestClient) -> None:
    message = uuid4()
    outcome = SmsRecipientOutcome(message_id=message, line="+33612345678", state="emailed")
    with patch.object(sending_router, "retry_sms", AsyncMock(return_value=outcome)) as door:
        response = client.post(f"/sms/{message}/retry")
    assert response.status_code == 200 and response.json()["state"] == "emailed"
    assert door.await_args is not None and door.await_args.args == (_USER, message)


def test_the_suggestions_answer_their_bounded_query(client: TestClient) -> None:
    answer = SmsRecipientSuggestions(query="ali", suggestions=[])
    with patch.object(sending_router, "suggest_lines", AsyncMock(return_value=answer)) as door:
        response = client.get("/sms/recipients", params={"q": "ali"})
        too_long = client.get(
            "/sms/recipients", params={"q": "a" * (EMAIL_SHARE_RECIPIENT_QUERY_MAX_CHARS + 1)}
        )
    assert response.status_code == 200 and response.headers["Cache-Control"] == "no-store"
    assert door.await_count == 1 and too_long.status_code == 422


def test_a_malformed_send_never_reaches_the_door(client: TestClient) -> None:
    with patch.object(sending_router, "send_sms", AsyncMock()) as door:
        response = client.post(
            "/sms/send",
            json={"recipients": [], "body": "Coucou", "idempotency_key": str(uuid4())},
        )
    assert response.status_code == 422 and door.await_count == 0


def test_the_router_is_mounted_before_the_archive_reads_sending_as_a_message() -> None:
    """Served in match order: ``/sms/{message_id}`` would read « sending » as an id."""
    from src.api.v1.sms_routes import router

    paths = [context.path for context in served_routes(router)]
    archive = paths.index("/sms/{message_id}")
    assert paths.index("/sms/sending") < archive
    assert paths.index("/sms/sending/code") < archive
    assert paths.index("/sms/recipients") < archive


def test_the_handlers_are_coroutines_of_the_account() -> None:
    for route in _routes():
        assert inspect.iscoroutinefunction(route.endpoint), route.path
        assert "user" in inspect.signature(route.endpoint).parameters, route.path
