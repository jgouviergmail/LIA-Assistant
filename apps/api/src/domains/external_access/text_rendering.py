"""Every answer of the device routes, as plain text, its status in headers (D9).

A device reads text and nothing else: the body is the answer, the question or one sentence in
the person's language; ``X-LIA-Status`` says the status (``error`` for a refusal before the
turn), ``X-LIA-Request`` the handle whenever a run exists, ``X-LIA-Error`` the code. Nothing of
these routes is cached on its way, and no JSON leaves them: a refusal raised anywhere on the path
is rendered here, by the route class (``router.PlainTextRoute``), never by the app's JSON
handlers.
"""

from __future__ import annotations

from typing import Any, Final

from fastapi import status
from fastapi.responses import PlainTextResponse

from src.core.config import settings
from src.core.exceptions import BaseAPIException
from src.core.exceptions_domains import UsageLimitExceededError
from src.core.i18n_external_access import external_access_sentence, has_sentence
from src.domains.external_access import errors
from src.domains.external_access.views import TurnStatus, TurnView

HEADER_STATUS: Final = "X-LIA-Status"
HEADER_REQUEST: Final = "X-LIA-Request"
HEADER_ERROR: Final = "X-LIA-Error"
#: The status a refusal before the turn carries.
STATUS_ERROR: Final = "error"
#: When a device asks again about a request that still runs.
RUNNING_RETRY_AFTER_SECONDS: Final = 5
#: The operator's switch, as the route guard names it, and as this door names it.
_CAPABILITY_DISABLED: Final = "capability_disabled"
_CAPABILITY_CLOSED_CODE: Final = errors.CAPABILITY_CLOSED

_HTTP: Final[dict[TurnStatus, int]] = {
    TurnStatus.ANSWERED: status.HTTP_200_OK,
    TurnStatus.QUESTION: status.HTTP_200_OK,
    TurnStatus.FAILED: status.HTTP_200_OK,
    TurnStatus.UNKNOWN: status.HTTP_200_OK,
    TurnStatus.RUNNING: status.HTTP_202_ACCEPTED,
    TurnStatus.BUSY: status.HTTP_409_CONFLICT,
    TurnStatus.QUESTION_PENDING: status.HTTP_409_CONFLICT,
    TurnStatus.REFUSED: status.HTTP_429_TOO_MANY_REQUESTS,
}


def _base_headers() -> dict[str, str]:
    return {"Cache-Control": "no-store"}


def request_location(request: str) -> str:
    """Where a device asks again about a request.

    Args:
        request: The sealed handle.

    Returns:
        The path of the request's observation route.
    """
    return f"{settings.api_prefix}/assistant/requests/{request}"


def render_view(view: TurnView) -> PlainTextResponse:
    """A request's view, as the device reads it.

    Args:
        view: Where the request stands.

    Returns:
        The plain-text response.
    """
    headers = {**_base_headers(), HEADER_STATUS: view.status.value}
    if view.request is not None:
        headers[HEADER_REQUEST] = view.request
    if view.error_code is not None:
        headers[HEADER_ERROR] = view.error_code
    if view.retry_after_seconds is not None:
        headers["Retry-After"] = str(view.retry_after_seconds)
    if view.status is TurnStatus.RUNNING and view.request is not None:
        headers["Location"] = request_location(view.request)
        headers["Retry-After"] = str(RUNNING_RETRY_AFTER_SECONDS)
    return PlainTextResponse(view.text, status_code=_HTTP[view.status], headers=headers)


def _detail(error: BaseAPIException) -> dict[str, Any]:
    return error.detail if isinstance(error.detail, dict) else {}


def _code_of(error: BaseAPIException) -> str:
    detail = _detail(error)
    code = detail.get("code") or detail.get("error_code")
    if isinstance(code, str) and code:
        return _CAPABILITY_CLOSED_CODE if code.lower() == _CAPABILITY_DISABLED else code
    return STATUS_ERROR


def _params(code: str, error: BaseAPIException) -> dict[str, Any]:
    detail = _detail(error)
    retry = (error.headers or {}).get("Retry-After")
    if code == errors.DISCUSSION_AMBIGUOUS:
        candidates = detail.get("candidates") or []
        names = " ; ".join(f"« {item['title']} » ({item['id']})" for item in candidates)
        return {"names": names}
    if code == errors.UNKNOWN_PARAMETER:
        return {"name": str(detail.get("name") or "")}
    return {"seconds": retry or ""}


def render_refusal(error: BaseAPIException, *, language: str | None) -> PlainTextResponse:
    """A refusal raised before or around the turn, as the device reads it.

    Args:
        error: The refusal, as the path raised it.
        language: The person's language once the key is known; the declared one before.

    Returns:
        The plain-text response, with the refusal's status and headers.
    """
    ceiling = error if isinstance(error, UsageLimitExceededError) else None
    code = errors.ceiling_code(ceiling.error_code) if ceiling is not None else _code_of(error)
    if ceiling is not None:
        text = external_access_sentence("refused", language)
    elif has_sentence(code):
        text = external_access_sentence(code, language, **_params(code, error))
    else:
        text = external_access_sentence(STATUS_ERROR, language)
    headers = {
        **dict(error.headers or {}),
        **_base_headers(),
        HEADER_STATUS: TurnStatus.REFUSED.value if ceiling is not None else STATUS_ERROR,
        HEADER_ERROR: code,
    }
    return PlainTextResponse(text, status_code=error.status_code, headers=headers)
