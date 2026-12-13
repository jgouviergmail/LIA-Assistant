"""The device door over HTTP: plain text in, plain text out, the status in headers (D9)."""

from __future__ import annotations

from collections.abc import Iterator
from typing import Any
from unittest.mock import AsyncMock, patch
from uuid import uuid4

import pytest
from fastapi import FastAPI, status
from fastapi.testclient import TestClient

from src.core.access_levels import AccessLevel
from src.core.config import settings
from src.core.constants import (
    INSTANCE_BUDGET_EXHAUSTED_ERROR_CODE,
    USAGE_LIMIT_EXCEEDED_ERROR_CODE,
)
from src.core.conversation_target import ConversationKind
from src.core.exceptions import UsageLimitExceededError
from src.domains.external_access import errors
from src.domains.external_access import router as device_router
from src.domains.external_access.principal import ExternalPrincipal
from src.domains.external_access.turns import SubmitCommand
from src.domains.external_access.views import DiscussionView, TurnStatus, TurnView
from src.domains.external_access.vocabulary import CredentialKind

pytestmark = pytest.mark.unit

PRINCIPAL = ExternalPrincipal(
    user_id=uuid4(),
    grant_id=uuid4(),
    kind=CredentialKind.PERSONAL_KEY,
    level=AccessLevel.STANDARD,
    concise_answers=False,
    language="fr",
    timezone="Europe/Paris",
)
MAIN = DiscussionView(id=uuid4(), kind=ConversationKind.MAIN, title=None)
KEY = {"Authorization": "Bearer lak_test"}


def _view(status_: TurnStatus, **fields: Any) -> TurnView:
    base: dict[str, Any] = {"status": status_, "request": "h1", "discussion": MAIN, "text": "Oui."}
    base.update(fields)
    return TurnView(**base)


@pytest.fixture
def client() -> Iterator[tuple[TestClient, AsyncMock]]:
    app = FastAPI()
    app.include_router(device_router.router, prefix=settings.api_prefix)
    submit = AsyncMock(return_value=_view(TurnStatus.ANSWERED))
    with (
        patch.object(device_router, "authenticate_key", AsyncMock(return_value=PRINCIPAL)),
        patch.object(device_router.ExternalTurnService, "submit", submit),
    ):
        yield TestClient(app), submit


def _post(client: TestClient, body: bytes | str = "Quelle météo ?", **kwargs: Any) -> Any:
    headers = {**KEY, "Content-Type": "text/plain; charset=utf-8", **kwargs.pop("headers", {})}
    return client.post(
        f"{settings.api_prefix}/assistant/messages", content=body, headers=headers, **kwargs
    )


def _is_plain(response: Any) -> None:
    assert response.headers["content-type"].startswith("text/plain")
    assert response.headers["cache-control"] == "no-store"


def test_a_message_answered_is_its_text(client: tuple[TestClient, AsyncMock]) -> None:
    http, submit = client

    response = _post(
        http, params={"discussion": "Maison", "create": "1", "wait": "40", "mode": "react"}
    )

    _is_plain(response)
    assert (response.status_code, response.text) == (200, "Oui.")
    assert response.headers["X-LIA-Status"] == "answered"
    assert response.headers["X-LIA-Request"] == "h1"
    command: SubmitCommand = submit.await_args.args[1]
    assert (command.text, command.discussion, command.create_discussion_if_missing) == (
        "Quelle météo ?",
        "Maison",
        True,
    )
    assert (command.wait_seconds, command.execution_mode) == (40, "react")


def test_a_missing_content_type_is_read_as_text(client: tuple[TestClient, AsyncMock]) -> None:
    http, submit = client

    response = http.post(
        f"{settings.api_prefix}/assistant/messages", content=b"Bonjour", headers=KEY
    )

    assert response.status_code == 200 and submit.await_args.args[1].text == "Bonjour"


@pytest.mark.parametrize(
    "media",
    [
        "application/json",
        "application/x-www-form-urlencoded",
        "multipart/form-data; boundary=x",
        "application/vnd.api+json",
    ],
)
def test_json_and_forms_are_415_and_say_why(
    client: tuple[TestClient, AsyncMock], media: str
) -> None:
    http, submit = client

    response = _post(http, '{"text": "hi"}', headers={"Content-Type": media})

    _is_plain(response)
    assert response.status_code == status.HTTP_415_UNSUPPORTED_MEDIA_TYPE
    assert response.headers["X-LIA-Status"] == "error"
    assert response.headers["X-LIA-Error"] == errors.PLAIN_TEXT_REQUIRED
    assert "text/plain" in response.text and submit.await_count == 0


@pytest.mark.parametrize(
    ("body", "code", "http_status"),
    [
        ("   ", errors.REQUEST_INVALID, 422),
        (b"\xff\xfe\xfa", errors.REQUEST_INVALID, 422),
        ("x" * (16384 + 1), errors.BODY_TOO_LARGE, 413),
    ],
)
def test_an_empty_unreadable_or_oversized_message_is_refused(
    client: tuple[TestClient, AsyncMock], body: bytes | str, code: str, http_status: int
) -> None:
    http, submit = client

    response = _post(http, body)

    _is_plain(response)
    assert (response.status_code, response.headers["X-LIA-Error"]) == (http_status, code)
    assert submit.await_count == 0


def test_an_unknown_parameter_is_named(client: tuple[TestClient, AsyncMock]) -> None:
    http, _ = client

    response = _post(http, params={"discusion": "Maison"})

    assert response.status_code == 422
    assert response.headers["X-LIA-Error"] == errors.UNKNOWN_PARAMETER
    assert "discusion" in response.text


@pytest.mark.parametrize(
    "params",
    [
        {"lat": "45.7"},
        {"lon": "4.8"},
        {"accuracy": "10"},
        {"lat": "95", "lon": "4"},
        {"wait": "soon"},
        {"mode": "fast"},
    ],
)
def test_a_malformed_option_is_refused_as_text(
    client: tuple[TestClient, AsyncMock], params: dict[str, str]
) -> None:
    http, submit = client

    response = _post(http, params=params)

    _is_plain(response)
    assert response.status_code == 422 and submit.await_count == 0
    assert response.headers["X-LIA-Status"] == "error"


@pytest.mark.parametrize("key", ["has space", "x" * 129])
def test_a_malformed_idempotency_key_is_refused(
    client: tuple[TestClient, AsyncMock], key: str
) -> None:
    http, submit = client

    response = _post(http, headers={"Idempotency-Key": key})

    assert response.status_code == 422 and submit.await_count == 0


@pytest.mark.parametrize(
    ("view", "http_status", "extra"),
    [
        (_view(TurnStatus.QUESTION), 200, {}),
        (_view(TurnStatus.FAILED, error_code="interrupted"), 200, {"X-LIA-Error": "interrupted"}),
        (_view(TurnStatus.RUNNING), 202, {"Retry-After": "5"}),
        (_view(TurnStatus.BUSY, request=None, retry_after_seconds=15), 409, {"Retry-After": "15"}),
        (_view(TurnStatus.QUESTION_PENDING, request=None), 409, {}),
        (_view(TurnStatus.REFUSED), 429, {}),
    ],
)
def test_each_status_has_its_code_and_headers(
    client: tuple[TestClient, AsyncMock], view: TurnView, http_status: int, extra: dict[str, str]
) -> None:
    http, submit = client
    submit.return_value = view

    response = _post(http)

    _is_plain(response)
    assert response.status_code == http_status
    assert response.headers["X-LIA-Status"] == view.status.value
    for header, value in extra.items():
        assert response.headers[header] == value
    if view.status is TurnStatus.RUNNING:
        assert response.headers["Location"].endswith("/assistant/requests/h1")


def test_a_refused_key_is_401_text_with_its_challenge() -> None:
    app = FastAPI()
    app.include_router(device_router.router, prefix=settings.api_prefix)
    http = TestClient(app)

    with patch.object(
        device_router,
        "authenticate_key",
        AsyncMock(
            side_effect=lambda _: errors.raise_external_access_refused(
                errors.KEY_REFUSED, 401, headers={"WWW-Authenticate": "Bearer"}
            )
        ),
    ):
        response = _post(http)

    _is_plain(response)
    assert response.status_code == 401
    assert response.headers["WWW-Authenticate"] == "Bearer"
    assert response.headers["X-LIA-Error"] == errors.KEY_REFUSED


def test_the_latest_request_is_routed_before_a_handle(client: tuple[TestClient, AsyncMock]) -> None:
    http, _ = client
    latest = AsyncMock(return_value=_view(TurnStatus.ANSWERED, text="La suite."))
    observe = AsyncMock()

    with (
        patch.object(device_router.ExternalTurnService, "observe_latest", latest),
        patch.object(device_router.ExternalTurnService, "observe", observe),
    ):
        response = http.get(f"{settings.api_prefix}/assistant/requests/latest?wait=50", headers=KEY)

    assert (response.status_code, response.text) == (200, "La suite.")
    assert latest.await_args.kwargs == {"wait_seconds": 50} and observe.await_count == 0


@pytest.mark.parametrize(
    ("error_code", "said"),
    [
        (None, USAGE_LIMIT_EXCEEDED_ERROR_CODE),
        (INSTANCE_BUDGET_EXHAUSTED_ERROR_CODE, INSTANCE_BUDGET_EXHAUSTED_ERROR_CODE),
    ],
)
def test_a_ceiling_met_at_admission_is_refused_under_a_ceiling_code(
    client: tuple[TestClient, AsyncMock], error_code: str | None, said: str
) -> None:
    http, submit = client
    submit.side_effect = UsageLimitExceededError(
        limit_name="cost", reason="limit reached", error_code=error_code
    )

    response = _post(http)

    _is_plain(response)
    assert response.status_code == 429
    assert response.headers["X-LIA-Status"] == "refused"
    assert response.headers["X-LIA-Error"] == said
